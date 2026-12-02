import 'package:flutter_test/flutter_test.dart';
import 'package:poke_team_dex/services/pokemon_resolved/sprite_url_builder.dart';

// Gen 6 battle sprite fallbacks: PokéAPI's ORAS folder (#375) and Showdown's
// missing gen6-shiny/ folder (#369). Mirrors backend/tests/test_pokemon_resolver.py.
const _oras = 'https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon'
    '/versions/generation-vi/omega-ruby-alpha-sapphire';
const _showdown = 'https://play.pokemonshowdown.com/sprites';

void main() {
  group('gen 6 PokéAPI sprites (#375)', () {
    test('built URLs use the renamed omega-ruby-alpha-sapphire folder', () {
      final urls = buildVarietySpriteUrls(sprites: {}, psName: 'venusaur', varietyId: 3, gen: 6);
      expect(urls.gameFront, '$_oras/3.png');
      expect(urls.gameFrontShiny, '$_oras/shiny/3.png');
      expect(urls.gameFrontFemale, '$_oras/female/3.png');
      expect(urls.gameFrontFemaleShiny, '$_oras/shiny/female/3.png');
    });

    test("reads the response's renamed generation-vi key", () {
      const listed = 'https://example.test/oras/3.png';
      final urls = buildVarietySpriteUrls(
        sprites: {
          'versions': {
            'generation-vi': {
              'omega-ruby-alpha-sapphire': {'front_default': listed},
            },
          },
        },
        psName: 'venusaur',
        varietyId: 3,
        gen: 6,
      );
      expect(urls.gameFront, listed);
    });

    test('cosmetic forms use the renamed folder too', () {
      final urls = buildFormSpriteUrls(
          formName: 'unown-b', baseId: 201, speciesName: 'unown', psName: 'unown-b', gen: 6);
      expect(urls.gameFront, '$_oras/201-b.png');
      expect(urls.gameFrontShiny, '$_oras/shiny/201-b.png');
    });
  });

  group('gen 6 Showdown sprites (#369)', () {
    test('regular sprites use gen6/', () {
      expect(buildShowdownSpriteUrl('charizard', 6), '$_showdown/gen6/charizard.png');
    });

    test('shinies use dex-shiny/: there is no gen6-shiny/', () {
      expect(buildShowdownSpriteUrl('charizard', 6, shiny: true), '$_showdown/dex-shiny/charizard.png');
    });

    test('gen 5 keeps its own shiny folder', () {
      expect(buildShowdownSpriteUrl('charizard', 5, shiny: true), '$_showdown/gen5-shiny/charizard.png');
    });
  });
}
