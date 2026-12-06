import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:poke_team_dex/features/teams/data/ribbon_catalog.dart';
import 'package:poke_team_dex/services/catalog/misc_providers.dart';
import 'package:poke_team_dex/shared/widgets/sprite_cache_manager.dart';

/// A ribbon chip's image (#425): the backend's `/misc/ribbon` image for the
/// ribbon's misc key. The fallback icon for a retired or unknown ribbon
/// (null), one with no art yet, while `/misc/ribbon` loads, when it can't be
/// fetched, or when the image fails.
class RibbonAvatar extends ConsumerWidget {
  const RibbonAvatar(
      {super.key, required this.ribbon, required this.size, required this.iconSize});

  final RibbonInfo? ribbon;
  final double size;
  final double iconSize; // the fallback icon's

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final key = ribbon?.miscKey;
    final url = key == null ? null : ref.watch(ribbonSpritesProvider)[key];
    final fallback = Icon(Icons.workspace_premium_rounded, size: iconSize);
    if (url == null) return fallback;
    return CachedNetworkImage(
      imageUrl: url,
      cacheManager: SpriteCacheManager.instance,
      width: size,
      height: size,
      fit: BoxFit.contain,
      errorWidget: (_, _, _) => fallback,
    );
  }
}
