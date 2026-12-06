import 'dart:io';

import 'package:flutter/foundation.dart' show kIsWeb, visibleForTesting;
import 'package:flutter_cache_manager/flutter_cache_manager.dart';
import 'package:path_provider/path_provider.dart';
import 'package:poke_team_dex/utils/app_logger.dart';

/// Empties the old default image cache (`libCachedImageData`), which nothing
/// reads since [SpriteCacheManager] (#505). Runs at every start (not on web,
/// whose default cache lives in memory); after the first run it finds nothing.
///
/// Two steps: [DefaultCacheManager.emptyCache] deletes the files its index
/// lists and clears the index (a JSON file on Windows/Linux, SQLite on
/// Android/iOS/macOS); then the whole `<temp>/libCachedImageData` folder is
/// deleted, which also catches files the index lost track of. Failures are
/// logged and never block startup.
Future<void> clearLegacyImageCache() async {
  if (kIsWeb) return;
  await clearLegacyImageCacheWith(
    emptyIndex: () => DefaultCacheManager().emptyCache(),
    tempDir: getTemporaryDirectory,
  );
}

/// [clearLegacyImageCache] with its dependencies passed in, for tests.
@visibleForTesting
Future<void> clearLegacyImageCacheWith({
  required Future<void> Function() emptyIndex,
  required Future<Directory> Function() tempDir,
}) async {
  try {
    await emptyIndex();
  } catch (e, st) {
    AppLogger().w('[SpriteCacheManager] emptying the old image cache failed',
        error: e, stackTrace: st);
  }
  try {
    final dir = Directory('${(await tempDir()).path}/${DefaultCacheManager.key}');
    if (await dir.exists()) await dir.delete(recursive: true);
  } catch (e, st) {
    AppLogger().w('[SpriteCacheManager] deleting the old image cache folder failed',
        error: e, stackTrace: st);
  }
}

/// Disk cache for every network image the app shows: Pokémon icons, sprites
/// and artwork, item sprites, ribbons (#505).
///
/// `flutter_cache_manager`'s default cache keeps at most 200 images and
/// evicts the least recently used. A team list alone loads ~300 icons, in the
/// same order every time, so with the default every start evicted the images
/// it was about to need and re-downloaded all of them.
///
/// Sprite service URLs carry their revision (`/files/<source>/<revision>/…`)
/// and are served `immutable`, so a URL never changes meaning: a large cache
/// with a long [stalePeriod] is safe. Box icons are ~1 KB; HOME artwork is
/// the largest at ~50–150 KB.
///
/// Pass [SpriteCacheManager.instance] as `cacheManager:` to every
/// `CachedNetworkImage` / `CachedNetworkImageProvider`.
class SpriteCacheManager extends CacheManager with ImageCacheManager {
  /// Cache name: the index file and the temp folder are named after it.
  static const key = 'poketeamdex_sprites';

  /// Room for the whole Pokédex's icons, list sprites and the artwork of
  /// everything browsed, with headroom.
  static const maxObjects = 5000;

  /// An image is dropped after this long without being shown.
  static const stalePeriod = Duration(days: 365);

  static final SpriteCacheManager instance = SpriteCacheManager._();

  SpriteCacheManager._()
      : super(Config(
          key,
          maxNrOfCacheObjects: maxObjects,
          stalePeriod: stalePeriod,
        ));
}
