import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:poke_team_dex/services/catalog/catalog_models.dart';
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_resolved_providers.dart';
import 'package:poke_team_dex/services/util/backend_provider_utils.dart';

/// Every entry of a misc category (`ribbon`, `mark`, `type`…) from the
/// backend's `/misc/{category}` (#424): the sprite service's images, admin
/// pins included. Hive-cached like the catalog. There is no offline source
/// for misc art, so with no backend and no cached copy this fails and
/// callers show their fallback icon.
final miscCategoryProvider =
    FutureProvider.family<BackendMiscCategory, String>((ref, category) {
  ref.keepAlive();
  return withBackendFallback<BackendMiscCategory>(
    cacheKey: 'misc_$category',
    box: ref.read(backendFallbackBoxProvider),
    isOnline: ref.read(backendFallbackIsOnlineProvider),
    backendCall: () =>
        ref.read(pokemonBackendRepositoryProvider).fetchMiscCategory(category),
    offlineFallback: () async =>
        throw StateError('misc art has no offline source'),
    fromJson: BackendMiscCategory.fromJson,
    toJson: (c) => c.toJson(),
  );
});

/// Ribbon misc key (`ribbon/champion-ribbon`) → its image. Empty while
/// `/misc/ribbon` loads or when it can't be fetched: chips then show their
/// fallback icon.
final ribbonSpritesProvider = Provider<Map<String, String>>((ref) {
  return ref.watch(miscCategoryProvider('ribbon')).value?.spritesByKey ??
      const {};
});
