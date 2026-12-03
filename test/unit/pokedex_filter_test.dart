import 'package:flutter_test/flutter_test.dart';
import 'package:poke_team_dex/features/pokedex/models/pokedex_filter.dart';

// Every regional dex PokéAPI has: GET https://pokeapi.co/api/v2/pokedex?limit=200
// (35 on 2026-12-02). A game mapped to a name not listed here makes the
// Pokédex and slot picker game filters fail (#384: BDSP's "updated-sinnoh").
// If PokéAPI adds or renames a dex, update this list from that endpoint.
const _pokeApiDexes = {
  'national', 'kanto', 'original-johto', 'hoenn', 'original-sinnoh',
  'extended-sinnoh', 'updated-johto', 'original-unova', 'updated-unova',
  'conquest-gallery', 'kalos-central', 'kalos-coastal', 'kalos-mountain',
  'updated-hoenn', 'original-alola', 'original-melemele', 'original-akala',
  'original-ulaula', 'original-poni', 'updated-alola', 'updated-melemele',
  'updated-akala', 'updated-ulaula', 'updated-poni', 'letsgo-kanto', 'galar',
  'isle-of-armor', 'crown-tundra', 'hisui', 'paldea', 'kitakami', 'blueberry',
  'lumiose-city', 'hyperspace', 'champions',
};

void main() {
  group('kGameToPokedexNames', () {
    test('every game maps to dexes PokéAPI has', () {
      for (final MapEntry(key: game, value: dexes) in kGameToPokedexNames.entries) {
        expect(dexes, isNotEmpty, reason: game);
        for (final dex in dexes) {
          expect(_pokeApiDexes, contains(dex), reason: '$game → $dex');
        }
      }
    });

    test('BDSP uses the original Sinnoh dex (#384)', () {
      // PokéAPI's brilliant-diamond-shining-pearl version group lists only
      // original-sinnoh; there is no updated-sinnoh.
      expect(kGameToPokedexNames['bdsp'], ['original-sinnoh']);
    });
  });
}
