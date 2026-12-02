// lib/data/pokemon_data_resolver.dart
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:poke_team_dex/data/pokemon_data_registry.dart';
import 'package:poke_team_dex/features/pokedex/models/pokedex_image_type.dart';
import 'package:poke_team_dex/services/format/format_models.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_form_entry.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart' show SpriteUrlsFull;
import 'package:poke_team_dex/services/pokemon_resolved/sprite_url_builder.dart'
    show buildIconUrl;

const _versionsBase =
    'https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/versions';
const _spritesBase =
    'https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/';

class PokemonDataResolver {
  PokemonDataResolver._();

  /// Resolves the versioned sprite URL set for a Pokémon in a gen 1–5 format.
  ///
  /// [stem] is the sprite filename stem: `'$pokemonId'` for base forms, or
  /// `'$pokemonId-$suffix'` for cosmetic forms (e.g. `'412-sandy'`).
  ///
  /// [fallbackUrl] and [fallbackUrl2] are only non-null for Crystal: they hold
  /// the Gold and Silver paths for the Crystal → Gold → Silver fallback chain.
  ///
  /// For gen 6+ or no-format teams, use backend `SpriteUrlsFull` fields
  /// (`.home`, `.homeShiny`, `.homeFemale`, `.homeFemaleShiny`) directly.
  static ({
    String? defaultUrl,
    String? shinyUrl,
    String? femaleUrl,
    String? femaleShinyUrl,
    String? fallbackUrl,
    String? fallbackUrl2,
  }) resolveVersionedSprite({
    required int pokemonId,
    required String pokemonName,
    required String stem,
    required GameFormat format,
  }) {
    final registry = PokemonDataRegistry.instance;
    final gameId = format.type == FormatType.game
        ? format.id
        : registry.genToDefaultGameId[format.gen];

    if (gameId == null) {
      return (
        defaultUrl: '$_spritesBase$stem.png',
        shinyUrl: '${_spritesBase}shiny/$stem.png',
        femaleUrl: null,
        femaleShinyUrl: null,
        fallbackUrl: null,
        fallbackUrl2: null,
      );
    }

    final versionPath = registry.gameIdToVersionPath[gameId];
    if (versionPath == null) {
      return (
        defaultUrl: '$_spritesBase$stem.png',
        shinyUrl: '${_spritesBase}shiny/$stem.png',
        femaleUrl: null,
        femaleShinyUrl: null,
        fallbackUrl: null,
        fallbackUrl2: null,
      );
    }

    final gen = format.gen;
    final isAnimated = gameId == 'bw' || gameId == 'b2w2';
    final ext = isAnimated ? '.gif' : '.png';
    final transparent = gen <= 2 ? 'transparent/' : '';
    final animSeg = isAnimated ? 'animated/' : '';

    final defaultUrl =
        _versionedDefaultUrl(versionPath, animSeg, transparent, stem, ext);
    final shinyUrl = _versionedShinyUrl(
        versionPath, gen, animSeg, transparent, stem, ext, pokemonName);
    final (femaleUrl, femaleShinyUrl) =
        _versionedFemaleUrls(versionPath, gen, animSeg, stem, ext);

    String? fallbackUrl;
    String? fallbackUrl2;
    if (gameId == 'crystal') {
      fallbackUrl = _versionedDefaultUrl(
          'generation-ii/gold', animSeg, transparent, stem, ext);
      fallbackUrl2 = _versionedDefaultUrl(
          'generation-ii/silver', animSeg, transparent, stem, ext);
    }

    return (
      defaultUrl: defaultUrl,
      shinyUrl: shinyUrl,
      femaleUrl: femaleUrl,
      femaleShinyUrl: femaleShinyUrl,
      fallbackUrl: fallbackUrl,
      fallbackUrl2: fallbackUrl2,
    );
  }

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

  // ── Private helpers ────────────────────────────────────────────────────────

  static String _versionedDefaultUrl(
    String versionPath,
    String animSeg,
    String transparent,
    String stem,
    String ext,
  ) =>
      '$_versionsBase/$versionPath/$animSeg$transparent$stem$ext';

  static String _versionedShinyUrl(
    String versionPath,
    int gen,
    String animSeg,
    String transparent,
    String stem,
    String ext,
    String pokemonName,
  ) {
    if (gen == 1) {
      return _versionedDefaultUrl(versionPath, animSeg, transparent, stem, ext);
    }
    if (animSeg.isNotEmpty) {
      return '$_versionsBase/$versionPath/${animSeg}shiny/$stem$ext';
    }
    if (transparent.isNotEmpty) {
      // No transparent/shiny subfolder in Gen 2. Use Pokémon Showdown on native;
      // fall back to non-transparent PokeAPI shiny on web (CORS restriction).
      return kIsWeb
          ? '$_versionsBase/$versionPath/shiny/$stem$ext'
          : 'https://play.pokemonshowdown.com/sprites/gen2-shiny/$pokemonName.png';
    }
    return '$_versionsBase/$versionPath/shiny/$stem$ext';
  }

  static (String? femaleUrl, String? femaleShinyUrl) _versionedFemaleUrls(
    String versionPath,
    int gen,
    String animSeg,
    String stem,
    String ext,
  ) {
    if (gen < 4) return (null, null);
    return (
      '$_versionsBase/$versionPath/${animSeg}female/$stem$ext',
      '$_versionsBase/$versionPath/${animSeg}shiny/female/$stem$ext',
    );
  }

}
