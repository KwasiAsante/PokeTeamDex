// lib/data/pokemon_data_resolver.dart
import 'package:poke_team_dex/features/pokedex/models/pokedex_image_type.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_form_entry.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart' show SpriteUrlsFull;
import 'package:poke_team_dex/services/pokemon_resolved/sprite_url_builder.dart'
    show buildIconUrl;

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

  /// Artwork for a form-entry cosmetic (Shellos-East, Burmy-Sandy, a female
  /// form): the form's backend [formSpriteUrls] (official artwork, then
  /// HOME), else the artwork its entry carries (variety-based forms; female
  /// forms get the base Pokémon's `home_female`). Null when there is none, so
  /// the caller shows the form's pixel sprite.
  ///
  /// Every URL comes from the backend (the sprite service's choice, admin
  /// pins included, #360): no client overrides, no guessed HOME paths.
  static String? cosmeticFormArtworkUrl(
    PokemonFormEntry form, {
    SpriteUrlsFull? formSpriteUrls,
    bool shiny = false,
  }) =>
      shiny
          ? formSpriteUrls?.officialArtworkShiny ??
              formSpriteUrls?.homeShiny ??
              form.officialArtworkShinyUrl
          : formSpriteUrls?.officialArtwork ??
              formSpriteUrls?.home ??
              form.officialArtworkUrl;

  /// Single URL for Pokédex grid/list display.
  ///
  /// [imageType] is nullable: null means compact list mode (box icon).
  /// [cosmeticEntry] is the selected form-entry cosmetic, [formEntry] the
  /// selected variety; both null means the base Pokémon. [spriteUrls] is the
  /// base Pokémon's backend set (no gen), [formSpriteUrls] / [varietySpriteUrls]
  /// the selected form's or variety's, and [genSpriteUrls] the base Pokémon's
  /// set for the Pokédex filter's gen (sprite mode).
  static String resolvePokedexImageUrl({
    required int pokemonId,
    required PokedexImageType? imageType,
    required PokemonEntry? formEntry,
    required PokemonFormEntry? cosmeticEntry,
    SpriteUrlsFull? spriteUrls,
    SpriteUrlsFull? formSpriteUrls,
    SpriteUrlsFull? varietySpriteUrls,
    SpriteUrlsFull? genSpriteUrls,
  }) {
    if (cosmeticEntry != null) {
      final isFemaleForm = cosmeticEntry.formName == 'female';
      if (imageType == PokedexImageType.artwork) {
        final artwork =
            cosmeticFormArtworkUrl(cosmeticEntry, formSpriteUrls: formSpriteUrls);
        if (artwork != null) return artwork;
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
        return cosmeticEntry.spriteUrl ?? '${_spritesBase}female/$pokemonId.png';
      }
      return cosmeticEntry.spriteUrl ?? '$_spritesBase$pokemonId.png';
    }

    if (formEntry != null) {
      return switch (imageType) {
        PokedexImageType.artwork => varietySpriteUrls?.officialArtwork ??
            formEntry.officialArtworkUrl ??
            '${_spritesBase}other/official-artwork/$pokemonId.png',
        PokedexImageType.sprite =>
          (formEntry.sprites?['front_default'] as String?) ??
              '$_spritesBase$pokemonId.png',
        // compact: prefer backend-resolved icon (handles female varieties
        // like Indeedee-female whose variety ID has no icon).
        null => varietySpriteUrls?.icon ?? iconFallbackUrl(formEntry.id),
      };
    }

    return switch (imageType) {
      PokedexImageType.artwork => spriteUrls?.officialArtwork ??
          '${_spritesBase}other/official-artwork/$pokemonId.png',
      // sprite: the backend's battle sprite for the filter's gen (one game
      // per gen, #244 §2.4); no gen → PokéAPI's plain front sprite. Never
      // the icon-sized sprite — it's 40x30 and looks wrong at 64x64.
      PokedexImageType.sprite => genSpriteUrls?.gameFront ??
          spriteUrls?.gameFront ??
          '$_spritesBase$pokemonId.png',
      null => spriteUrls?.icon ?? iconFallbackUrl(pokemonId),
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
