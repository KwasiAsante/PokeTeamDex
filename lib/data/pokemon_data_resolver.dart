// lib/data/pokemon_data_resolver.dart
import 'package:poke_team_dex/data/pokemon_data_registry.dart';
import 'package:poke_team_dex/features/pokedex/models/pokedex_filter.dart';
import 'package:poke_team_dex/features/pokedex/models/pokedex_image_type.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_form_entry.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart' show SpriteUrlsFull;
import 'package:poke_team_dex/services/pokemon_resolved/sprite_url_builder.dart'
    show buildIconUrl;
import 'package:poke_team_dex/shared/widgets/pokemon_sprite.dart'
    show cosmeticFormHomeUrl, pokemonHomeFemaleUrl;

const _spritesBase =
    'https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/';

class PokemonDataResolver {
  PokemonDataResolver._();

  /// Icon fallback used when a resolved Pokémon has no backend-supplied icon
  /// URL (e.g. the "learned by" / "held by" / "has this ability"
  /// cross-reference lists on move/item/ability detail screens). Points at
  /// the first of the per-game icon folders; widgets walk the rest via
  /// `iconUrlCandidates` on 404.
  static String iconFallbackUrl(int pokemonId) => buildIconUrl(pokemonId, null);

  /// Version-group compact icon URL for list tile compact display mode.
  /// Replaces `_compactIconUrl()` from `pokemon_list_tile.dart`.
  static String compactIconUrl(int pokemonId, PokedexFilter filter) {
    final registry = PokemonDataRegistry.instance;
    String? vg;
    if (filter.game != null) {
      vg = registry.formatToVersionGroup[filter.game];
    } else if (filter.generation != null) {
      vg = registry.genToLastVg[filter.generation];
    }
    final subpath = vg != null ? registry.vgToSubpath[vg] : null;
    if (subpath == null) return '$_spritesBase$pokemonId.png';
    return '$_spritesBase$subpath/$pokemonId.png';
  }

  /// Single URL for Pokédex grid/list display.
  /// Replaces `_buildImageUrl()` from both `PokemonGridCard` and `PokemonListTile`.
  ///
  /// [imageType] is nullable: null means compact list mode (gen-8 icon).
  /// [filter] must be non-null when [imageType] is [PokedexImageType.sprite].
  static String resolvePokedexImageUrl({
    required int pokemonId,
    required String baseSpecies,
    required String? selectedFormName,
    required PokedexImageType? imageType,
    required PokemonEntry? formEntry,
    required PokemonFormEntry? cosmeticEntry,
    required PokedexFilter? filter,
    SpriteUrlsFull? spriteUrls,
    SpriteUrlsFull? formSpriteUrls,
    SpriteUrlsFull? varietySpriteUrls,
  }) {
    final registry = PokemonDataRegistry.instance;

    if (selectedFormName != null) {
      if (cosmeticEntry != null) {
        final isFemaleForm = cosmeticEntry.formName == 'female';
        if (imageType == PokedexImageType.artwork) {
          final override =
              registry.cosmeticFormHomeUrlOverrides[cosmeticEntry.name];
          if (override != null) return override;
          // Female: prefer official_artwork_female (future-proof) then home_female.
          if (isFemaleForm) {
            return spriteUrls?.officialArtworkFemale ??
                spriteUrls?.homeFemale ??
                formSpriteUrls?.home ??
                pokemonHomeFemaleUrl(pokemonId);
          }
          final formHome = formSpriteUrls?.home;
          if (formHome != null) return formHome;
          if (cosmeticEntry.name.startsWith('$baseSpecies-')) {
            final suffix =
                cosmeticEntry.name.substring(baseSpecies.length + 1);
            return cosmeticFormHomeUrl(pokemonId, suffix);
          }
        }
        if (imageType == null) {
          // Compact mode: female form uses the dedicated female icon path.
          if (isFemaleForm) {
            return spriteUrls?.iconFemale ??
                formSpriteUrls?.icon ??
                '${_spritesBase}female/$pokemonId.png';
          }
          final formIcon = formSpriteUrls?.icon;
          if (formIcon != null) return formIcon;
        }
        if (isFemaleForm) {
          return '${_spritesBase}female/$pokemonId.png';
        }
        return cosmeticEntry.spriteUrl ?? '$_spritesBase$pokemonId.png';
      }

      if (formEntry != null) {
        if (imageType == PokedexImageType.artwork) {
          final homeOverride =
              registry.cosmeticFormHomeUrlOverrides[selectedFormName];
          return homeOverride ??
              formEntry.officialArtworkUrl ??
              '${_spritesBase}other/official-artwork/$pokemonId.png';
        }
        if (imageType == PokedexImageType.sprite) {
          return (formEntry.sprites?['front_default'] as String?) ??
              '$_spritesBase$pokemonId.png';
        }
        // compact (null imageType): prefer backend-resolved icon (handles
        // female varieties like Indeedee-female whose variety ID has no icon).
        return varietySpriteUrls?.icon ??
            iconFallbackUrl(formEntry.id);
      }
    }

    assert(
      imageType != PokedexImageType.sprite || filter != null,
      'filter must be non-null when imageType is PokedexImageType.sprite',
    );
    final baseHomeOverride = PokemonDataRegistry.instance
        .baseFormCosmeticHomeUrls[baseSpecies];
    return switch (imageType) {
      PokedexImageType.artwork =>
        baseHomeOverride?.homeUrl ??
        '${_spritesBase}other/official-artwork/$pokemonId.png',
      // sprite: filter-aware versioned game sprite.
      // compactIconUrl returns the versioned path for known gens (1–7, 9)
      // and falls back to the plain front sprite for unmapped gens (8).
      // Never use the icon-sized sprite here — it's 40x30 and looks wrong
      // at the 64x64 sprite view size.
      PokedexImageType.sprite => compactIconUrl(pokemonId, filter!),
      null => spriteUrls?.icon ??
          iconFallbackUrl(pokemonId),
    };
  }

  /// Fallback URL used when the primary image URL fails to load.
  static String resolvePokedexFallbackUrl({
    required int pokemonId,
    required PokedexImageType? imageType,
    required String? selectedFormName,
    required PokemonEntry? formEntry,
    required PokemonFormEntry? cosmeticEntry,
  }) {
    if (selectedFormName != null) {
      final formSprite = cosmeticEntry?.spriteUrl ??
          (formEntry?.sprites?['front_default'] as String?);
      if (formSprite != null) return formSprite;
    }
    return '$_spritesBase$pokemonId.png';
  }
}
