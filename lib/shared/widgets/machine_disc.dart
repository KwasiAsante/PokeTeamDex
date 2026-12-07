import 'package:cached_network_image/cached_network_image.dart';
import 'package:material_ui/material_ui.dart';
import 'package:poke_team_dex/shared/widgets/sprite_cache_manager.dart';

/// A TM/HM/TR disc for one game (#525), from the sprite service through the
/// backend catalog. A disc icon while there's no URL (service down, no file).
class MachineDisc extends StatelessWidget {
  final String? url;
  final double size;
  const MachineDisc({super.key, required this.url, this.size = 24});

  @override
  Widget build(BuildContext context) {
    final placeholder = Icon(
      Icons.album_outlined,
      size: size * 0.8,
      color: Theme.of(context).colorScheme.onSurfaceVariant,
    );
    return SizedBox.square(
      dimension: size,
      child: url == null
          ? Center(child: placeholder)
          : CachedNetworkImage(
              imageUrl: url!,
              cacheManager: SpriteCacheManager.instance,
              fit: BoxFit.contain,
              filterQuality: FilterQuality.none,
              errorWidget: (_, _, _) => Center(child: placeholder),
            ),
    );
  }
}
