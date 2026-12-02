// test/unit/pokemon_data_resolver_test.dart
import 'package:flutter_test/flutter_test.dart';
import 'package:poke_team_dex/data/pokemon_data_registry.dart';
import 'package:poke_team_dex/data/pokemon_data_resolver.dart';
import 'package:poke_team_dex/features/pokedex/models/pokedex_image_type.dart';
import 'package:poke_team_dex/services/format/format_models.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_form_entry.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart' show SpriteUrlsFull;

void main() {
  setUpAll(() async {
    TestWidgetsFlutterBinding.ensureInitialized();
    await PokemonDataRegistry.initialize();
  });

  // ── resolveVersionedSprite ────────────────────────────────────────────────
  //
  // resolveFormSprite was removed; sprite URLs now come from backend
  // SpriteUrlsFull data.  resolveVersionedSprite is the sole remaining
  // client-side URL constructor for gen 1-5 versioned sprites.

  group('resolveVersionedSprite — Gen 1 Yellow', () {
    const gen1 = GameFormat(
      id: 'yellow', name: 'Yellow', short: 'Yel',
      type: FormatType.game, gen: 1,
    );

    test('defaultUrl uses transparent/ subfolder and .png extension', () {
      final result = PokemonDataResolver.resolveVersionedSprite(
        pokemonId: 6, pokemonName: 'charizard', stem: '6', format: gen1,
      );
      expect(result.defaultUrl, contains('transparent/'));
      expect(result.defaultUrl, endsWith('.png'));
    });

    test('shinyUrl equals defaultUrl — no shinies in Gen 1', () {
      final result = PokemonDataResolver.resolveVersionedSprite(
        pokemonId: 6, pokemonName: 'charizard', stem: '6', format: gen1,
      );
      expect(result.shinyUrl, equals(result.defaultUrl));
    });

    test('femaleUrl is null — no gender sprites before Gen 4', () {
      final result = PokemonDataResolver.resolveVersionedSprite(
        pokemonId: 6, pokemonName: 'charizard', stem: '6', format: gen1,
      );
      expect(result.femaleUrl, isNull);
    });
  });

  group('resolveVersionedSprite — Gen 5 BW animated', () {
    const bw = GameFormat(
      id: 'bw', name: 'BW', short: 'BW',
      type: FormatType.game, gen: 5,
    );

    test('defaultUrl uses .gif extension and animated/ subfolder', () {
      final result = PokemonDataResolver.resolveVersionedSprite(
        pokemonId: 6, pokemonName: 'charizard', stem: '6', format: bw,
      );
      expect(result.defaultUrl, endsWith('.gif'));
      expect(result.defaultUrl, contains('animated/'));
    });

    test('stem appears in URL (cosmetic form suffix)', () {
      final result = PokemonDataResolver.resolveVersionedSprite(
        pokemonId: 412, pokemonName: 'burmy', stem: '412-sandy', format: bw,
      );
      expect(result.defaultUrl, contains('412-sandy'));
      expect(result.defaultUrl, endsWith('.gif'));
    });
  });

  group('resolveVersionedSprite — Gen 2 Crystal fallback chain', () {
    const crystal = GameFormat(
      id: 'crystal', name: 'Crystal', short: 'Crys',
      type: FormatType.game, gen: 2,
    );

    test('fallbackUrl points to gold, fallbackUrl2 to silver', () {
      final result = PokemonDataResolver.resolveVersionedSprite(
        pokemonId: 201, pokemonName: 'unown', stem: '201-a', format: crystal,
      );
      expect(result.fallbackUrl, contains('generation-ii/gold'));
      expect(result.fallbackUrl2, contains('generation-ii/silver'));
    });
  });

  group('resolveVersionedSprite — Gen 4 female URLs', () {
    const dp = GameFormat(
      id: 'dp', name: 'DP', short: 'DP',
      type: FormatType.game, gen: 4,
    );

    test('femaleUrl and femaleShinyUrl are non-null for Gen 4+', () {
      final result = PokemonDataResolver.resolveVersionedSprite(
        pokemonId: 521, pokemonName: 'unfezant', stem: '521', format: dp,
      );
      expect(result.femaleUrl, isNotNull);
      expect(result.femaleShinyUrl, isNotNull);
      expect(result.femaleUrl, contains('female/'));
    });
  });

  group('resolveVersionedSprite — unsupported gen falls back to plain sprite', () {
    const swsh = GameFormat(
      id: 'swsh', name: 'SwSh', short: 'SS',
      type: FormatType.game, gen: 8,
    );

    test('returns sprites/pokemon/{id}.png when no versioned path exists', () {
      final result = PokemonDataResolver.resolveVersionedSprite(
        pokemonId: 6, pokemonName: 'charizard', stem: '6', format: swsh,
      );
      expect(result.defaultUrl, contains('/sprites/pokemon/6.png'));
    });
  });

  // ── resolvePokedexImageUrl ─────────────────────────────────────────────────
  //
  // #360: every artwork URL comes from the backend's SpriteUrlsFull (the
  // sprite service's choice, including admin pins); the client no longer
  // overrides or builds HOME URLs. Covers a variety form (Mimikyu-Busted)
  // and a form-entry cosmetic (Shellos-East).

  const sprite = 'https://sprites.example.test/files/pokeapi/rev/sprites/pokemon';

  group('resolvePokedexImageUrl — no form selected', () {
    test('artwork mode: uses the backend official artwork (Unown: the pinned form A art)', () {
      final url = PokemonDataResolver.resolvePokedexImageUrl(
        pokemonId: 201,
        imageType: PokedexImageType.artwork,
        formEntry: null,
        cosmeticEntry: null,
        spriteUrls: const SpriteUrlsFull(officialArtwork: '$sprite/other/home/201-a.png'),
      );
      expect(url, '$sprite/other/home/201-a.png');
    });

    test('artwork mode: falls back to official-artwork while the backend data loads', () {
      final url = PokemonDataResolver.resolvePokedexImageUrl(
        pokemonId: 6,
        imageType: PokedexImageType.artwork,
        formEntry: null,
        cosmeticEntry: null,
      );
      expect(url, contains('other/official-artwork/6.png'));
    });

    test('sprite mode: uses game_front for the filter gen', () {
      final url = PokemonDataResolver.resolvePokedexImageUrl(
        pokemonId: 152,
        imageType: PokedexImageType.sprite,
        formEntry: null,
        cosmeticEntry: null,
        spriteUrls: const SpriteUrlsFull(gameFront: '$sprite/152.png'),
        genSpriteUrls: const SpriteUrlsFull(
            gameFront: '$sprite/versions/generation-ii/crystal/animated/152.gif'),
      );
      expect(url, '$sprite/versions/generation-ii/crystal/animated/152.gif');
    });

    test('sprite mode: no gen filter uses the plain game_front', () {
      final url = PokemonDataResolver.resolvePokedexImageUrl(
        pokemonId: 152,
        imageType: PokedexImageType.sprite,
        formEntry: null,
        cosmeticEntry: null,
        spriteUrls: const SpriteUrlsFull(gameFront: '$sprite/152.png'),
      );
      expect(url, '$sprite/152.png');
    });

    test('compact mode (null imageType): returns gen-8 icon URL', () {
      final url = PokemonDataResolver.resolvePokedexImageUrl(
        pokemonId: 6,
        imageType: null,
        formEntry: null,
        cosmeticEntry: null,
      );
      expect(url, contains('generation-viii/sword-shield/icons/6.png'));
    });
  });

  group('resolvePokedexImageUrl — form-entry cosmetic selected (Shellos-East)', () {
    test('artwork: uses the form\'s backend official artwork', () {
      final url = PokemonDataResolver.resolvePokedexImageUrl(
        pokemonId: 422,
        imageType: PokedexImageType.artwork,
        formEntry: null,
        cosmeticEntry: _makeCosmeticEntry(
          name: 'shellos-east',
          formName: 'east',
          spriteUrl: '$sprite/422-east.png',
        ),
        formSpriteUrls: const SpriteUrlsFull(
          officialArtwork: '$sprite/other/official-artwork/422-east.png',
          home: '$sprite/other/home/422-east.png',
        ),
      );
      expect(url, '$sprite/other/official-artwork/422-east.png');
    });

    test('artwork: without backend data shows the form sprite, never a guessed HOME URL', () {
      final url = PokemonDataResolver.resolvePokedexImageUrl(
        pokemonId: 422,
        imageType: PokedexImageType.artwork,
        formEntry: null,
        cosmeticEntry: _makeCosmeticEntry(
          name: 'shellos-east',
          formName: 'east',
          spriteUrl: 'https://example.com/shellos-east.png',
        ),
      );
      expect(url, 'https://example.com/shellos-east.png');
    });

    test('artwork: female form uses the artwork its entry carries (base home_female)', () {
      final url = PokemonDataResolver.resolvePokedexImageUrl(
        pokemonId: 521,
        imageType: PokedexImageType.artwork,
        formEntry: null,
        cosmeticEntry: _makeCosmeticEntry(
          name: 'unfezant-female',
          formName: 'female',
          spriteUrl: null,
          artworkUrl: '$sprite/other/home/female/521.png',
        ),
      );
      expect(url, '$sprite/other/home/female/521.png');
    });

    test('sprite mode: female cosmetic returns female/{id}.png sprite path', () {
      final url = PokemonDataResolver.resolvePokedexImageUrl(
        pokemonId: 592,
        imageType: PokedexImageType.sprite,
        formEntry: null,
        cosmeticEntry: _makeCosmeticEntry(
          name: 'frillish-female',
          formName: 'female',
          spriteUrl: null,
        ),
      );
      expect(url, contains('female/592.png'));
    });

    test('sprite mode: cosmetic entry returns spriteUrl when present', () {
      final url = PokemonDataResolver.resolvePokedexImageUrl(
        pokemonId: 422,
        imageType: PokedexImageType.sprite,
        formEntry: null,
        cosmeticEntry: _makeCosmeticEntry(
          name: 'shellos-east',
          formName: 'east',
          spriteUrl: 'https://example.com/shellos-east.png',
        ),
      );
      expect(url, 'https://example.com/shellos-east.png');
    });
  });

  group('resolvePokedexImageUrl — variety form selected (Mimikyu-Busted)', () {
    test('artwork: uses the variety\'s backend official artwork', () {
      final url = PokemonDataResolver.resolvePokedexImageUrl(
        pokemonId: 778,
        imageType: PokedexImageType.artwork,
        formEntry: _makePokemonEntry(id: 10143, artworkUrl: 'https://example.com/10143.png'),
        cosmeticEntry: null,
        varietySpriteUrls: const SpriteUrlsFull(
            officialArtwork: '$sprite/other/official-artwork/10143.png'),
      );
      expect(url, '$sprite/other/official-artwork/10143.png');
    });

    test('artwork: uses officialArtworkUrl from formEntry without backend data', () {
      final url = PokemonDataResolver.resolvePokedexImageUrl(
        pokemonId: 250,
        imageType: PokedexImageType.artwork,
        formEntry: _makePokemonEntry(id: 10001, artworkUrl: 'https://example.com/10001.png'),
        cosmeticEntry: null,
      );
      expect(url, 'https://example.com/10001.png');
    });

    test('sprite mode: uses front_default from formEntry sprites', () {
      final entry = _makePokemonEntry(
        id: 10001,
        artworkUrl: null,
        frontDefault: 'https://example.com/sprite.png',
      );
      final url = PokemonDataResolver.resolvePokedexImageUrl(
        pokemonId: 250,
        imageType: PokedexImageType.sprite,
        formEntry: entry,
        cosmeticEntry: null,
      );
      expect(url, 'https://example.com/sprite.png');
    });

    test('compact mode: uses gen-8 icon URL with formEntry.id', () {
      final entry = _makePokemonEntry(id: 10143, artworkUrl: null);
      final url = PokemonDataResolver.resolvePokedexImageUrl(
        pokemonId: 778,
        imageType: null,
        formEntry: entry,
        cosmeticEntry: null,
      );
      expect(url, contains('generation-viii/sword-shield/icons/10143.png'));
    });
  });

  // ── cosmeticFormArtworkUrl ────────────────────────────────────────────────
  //
  // Header / chip artwork for a form-entry cosmetic, shared by the detail
  // screen (both layouts) and the Pokédex cards.

  group('cosmeticFormArtworkUrl', () {
    final east = _makeCosmeticEntry(
        name: 'shellos-east', formName: 'east', spriteUrl: '$sprite/422-east.png');
    const eastUrls = SpriteUrlsFull(
      officialArtwork: '$sprite/other/official-artwork/422-east.png',
      officialArtworkShiny: '$sprite/other/official-artwork/shiny/422-east.png',
      home: '$sprite/other/home/422-east.png',
      homeShiny: '$sprite/other/home/shiny/422-east.png',
    );

    test('official artwork first, then HOME', () {
      expect(PokemonDataResolver.cosmeticFormArtworkUrl(east, formSpriteUrls: eastUrls),
          '$sprite/other/official-artwork/422-east.png');
      expect(
          PokemonDataResolver.cosmeticFormArtworkUrl(east,
              formSpriteUrls: SpriteUrlsFull(home: eastUrls.home)),
          '$sprite/other/home/422-east.png');
    });

    test('shiny uses the shiny fields', () {
      expect(PokemonDataResolver.cosmeticFormArtworkUrl(east, formSpriteUrls: eastUrls, shiny: true),
          '$sprite/other/official-artwork/shiny/422-east.png');
    });

    test('falls back to the artwork on the entry (variety-based and female forms)', () {
      final female = _makeCosmeticEntry(
        name: 'unfezant-female',
        formName: 'female',
        spriteUrl: null,
        artworkUrl: '$sprite/other/home/female/521.png',
        artworkShinyUrl: '$sprite/other/home/shiny/female/521.png',
      );
      expect(PokemonDataResolver.cosmeticFormArtworkUrl(female), '$sprite/other/home/female/521.png');
      expect(PokemonDataResolver.cosmeticFormArtworkUrl(female, shiny: true),
          '$sprite/other/home/shiny/female/521.png');
    });

    test('null without artwork: the caller shows the form sprite, no guessed HOME URL', () {
      expect(PokemonDataResolver.cosmeticFormArtworkUrl(east), isNull);
    });
  });
}

PokemonFormEntry _makeCosmeticEntry({
  required String name,
  required String formName,
  required String? spriteUrl,
  String? artworkUrl,
  String? artworkShinyUrl,
}) => PokemonFormEntry(
  id: 99999,
  name: name,
  formName: formName,
  isDefault: false,
  spriteUrl: spriteUrl,
  officialArtworkUrl: artworkUrl,
  officialArtworkShinyUrl: artworkShinyUrl,
);

PokemonEntry _makePokemonEntry({
  required int id,
  required String? artworkUrl,
  String? frontDefault,
}) => PokemonEntry(
  id: id,
  name: 'test-pokemon',
  height: 1,
  weight: 1,
  types: const [],
  officialArtworkUrl: artworkUrl,
  sprites: frontDefault != null ? {'front_default': frontDefault} : null,
);
