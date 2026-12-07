// Cache round-trip of ResolvedPokemon / PokemonEntry: the base official
// artwork URL must survive, or the detail screen header shows only the
// placeholder for every cached Pokémon (the shiny URL, kept in `sprites`,
// survived while the default one was dropped).

import 'package:flutter_test/flutter_test.dart';
import 'package:poke_team_dex/features/pokedex/models/resolved_pokemon.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_species_entry.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart';

const _art = 'https://sprites.example/official-artwork/1.png';
const _shiny = 'https://sprites.example/official-artwork/shiny/1.png';

PokemonEntry _detail() => PokemonEntry(
      id: 1,
      name: 'bulbasaur',
      speciesName: 'bulbasaur',
      height: 7,
      weight: 69,
      types: const ['grass', 'poison'],
      officialArtworkUrl: _art,
      sprites: const {
        'other': {
          'official-artwork': {'front_shiny': _shiny},
        },
      },
    );

ResolvedPokemon _resolved() => ResolvedPokemon(
      detail: _detail(),
      species: const PokemonSpeciesEntry(
        id: 1,
        name: 'bulbasaur',
        eggGroups: ['monster', 'plant'],
        flavorTextEntries: [],
      ),
      cosmeticForms: const [],
      spriteUrls: const SpriteUrlsFull(
        officialArtwork: _art,
        officialArtworkShiny: _shiny,
      ),
    );

void main() {
  test('PokemonEntry cache round-trip keeps both artwork URLs', () {
    final restored = PokemonEntry.fromCacheJson(_detail().toJson());
    expect(restored.officialArtworkUrl, _art);
    expect(restored.officialArtworkShinyUrl, _shiny);
  });

  test('ResolvedPokemon cache round-trip keeps the base artwork URL', () {
    final restored = ResolvedPokemon.fromJson(_resolved().toJson());
    expect(restored.officialArtworkUrl, _art);
    expect(restored.detail.officialArtworkShinyUrl, _shiny);
  });

  test('entries cached before the fix take the artwork from sprite_urls', () {
    final json = _resolved().toJson();
    (json['detail'] as Map<String, dynamic>).remove('official_artwork_url');

    final restored = ResolvedPokemon.fromJson(json);
    expect(restored.officialArtworkUrl, _art);
  });
}
