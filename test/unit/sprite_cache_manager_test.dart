import 'dart:io';

import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter_cache_manager/flutter_cache_manager.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:poke_team_dex/shared/widgets/fallback_network_image.dart';
import 'package:poke_team_dex/shared/widgets/sprite_cache_manager.dart';

// #505: flutter_cache_manager's default cache keeps 200 images and evicts the
// least recently used. The team list loads ~300 icons in the same order every
// start, so every start evicted what it was about to need and re-downloaded
// everything. Every network image goes through SpriteCacheManager instead.
void main() {
  group('SpriteCacheManager config', () {
    test('holds far more than the default 200 images', () {
      expect(SpriteCacheManager.maxObjects, greaterThanOrEqualTo(2000));
    });

    test('keeps images for a year without use', () {
      expect(SpriteCacheManager.stalePeriod,
          greaterThanOrEqualTo(const Duration(days: 365)));
    });

    test('is its own cache, not the default one', () {
      expect(SpriteCacheManager.key, isNot(DefaultCacheManager.key));
    });
  });

  group('clearLegacyImageCache', () {
    late Directory temp;
    setUp(() => temp = Directory.systemTemp.createTempSync('legacy_cache_'));
    tearDown(() {
      if (temp.existsSync()) temp.deleteSync(recursive: true);
    });

    Directory legacyDir() => Directory('${temp.path}/${DefaultCacheManager.key}');

    test('empties the old index and deletes its temp folder, orphans included',
        () async {
      legacyDir().createSync();
      File('${legacyDir().path}/indexed.png').writeAsStringSync('x');
      File('${legacyDir().path}/orphan.gif').writeAsStringSync('x');
      final spriteDir = Directory('${temp.path}/${SpriteCacheManager.key}')
        ..createSync();
      var emptied = 0;

      await clearLegacyImageCacheWith(
        emptyIndex: () async => emptied++,
        tempDir: () async => temp,
      );

      expect(emptied, 1);
      expect(legacyDir().existsSync(), isFalse);
      // The new cache's folder is untouched.
      expect(spriteDir.existsSync(), isTrue);
    });

    test('does nothing when the old folder is already gone', () async {
      await clearLegacyImageCacheWith(
        emptyIndex: () async {},
        tempDir: () async => temp,
      );
      expect(legacyDir().existsSync(), isFalse);
    });

    test('a failing index still deletes the folder, and nothing throws',
        () async {
      legacyDir().createSync();
      await clearLegacyImageCacheWith(
        emptyIndex: () async => throw StateError('index unreadable'),
        tempDir: () async => temp,
      );
      expect(legacyDir().existsSync(), isFalse);

      await clearLegacyImageCacheWith(
        emptyIndex: () async {},
        tempDir: () async => throw StateError('no temp dir'),
      );
    });
  });

  testWidgets('FallbackNetworkImage loads through SpriteCacheManager',
      (tester) async {
    const url = 'https://example.com/icon.png';
    await tester.pumpWidget(
      MaterialApp(
        home: FallbackNetworkImage(
          urls: const [url],
          errorWidget: (_) => const SizedBox(),
        ),
      ),
    );
    final provider = tester
        .widgetList<Image>(find.byType(Image))
        .map((i) => i.image)
        .whereType<CachedNetworkImageProvider>()
        .single;
    expect(provider.url, url);
    expect(provider.cacheManager, same(SpriteCacheManager.instance));
  });

  // A new image widget that forgets `cacheManager:` silently falls back to
  // the 200-image default cache (or, for NetworkImage / Image.network, to no
  // disk cache at all).
  test('every network image in lib/ uses SpriteCacheManager', () {
    final offenders = <String>[];
    final files = Directory('lib')
        .listSync(recursive: true)
        .whereType<File>()
        .where((f) => f.path.endsWith('.dart') && !f.path.endsWith('.g.dart'));
    final call = RegExp(r'\b(CachedNetworkImage|CachedNetworkImageProvider)\(');
    final uncached = RegExp(r'(?<![A-Za-z])(NetworkImage\(|Image\.network\()');
    for (final file in files) {
      final lines = file.readAsLinesSync();
      for (var i = 0; i < lines.length; i++) {
        final line = lines[i];
        if (line.trimLeft().startsWith('//')) continue;
        if (uncached.hasMatch(line)) offenders.add('${file.path}:${i + 1} $line');
        if (call.hasMatch(line)) {
          // The argument list: up to the next few lines.
          final args = lines.skip(i).take(6).join('\n');
          if (!args.contains('cacheManager: SpriteCacheManager.instance')) {
            offenders.add('${file.path}:${i + 1} $line');
          }
        }
      }
    }
    expect(offenders, isEmpty);
  });
}
