import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hive_flutter/hive_flutter.dart';
import 'package:mocktail/mocktail.dart';
import 'package:poke_team_dex/data/pokemon_data_registry.dart';
import 'package:poke_team_dex/features/pokedex/providers/resolved_pokemon_provider.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart';
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_backend_repository.dart';
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_resolved_providers.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_species_entry.dart';
import 'package:poke_team_dex/services/pokeapi/poke_api_providers.dart';
import 'package:poke_team_dex/services/pokeapi/poke_api_repository.dart';
import 'package:poke_team_dex/services/util/backend_provider_utils.dart';

class MockPokemonBackendRepository extends Mock
    implements PokemonBackendRepository {}

class MockPokeApiRepository extends Mock implements PokeApiRepository {}

class MockBox extends Mock implements Box {}

void main() {
  late MockPokemonBackendRepository mockRepo;
  late MockPokeApiRepository mockPokeApi;
  late MockBox mockBox;

  setUpAll(() async {
    TestWidgetsFlutterBinding.ensureInitialized();
    await PokemonDataRegistry.initialize();
  });

  setUp(() {
    resetBackendRevalidation();
    mockRepo = MockPokemonBackendRepository();
    mockPokeApi = MockPokeApiRepository();
    mockBox = MockBox();
    when(() => mockBox.get(any())).thenReturn(null);
    when(() => mockBox.put(any(), any())).thenAnswer((_) async {});
  });

  ProviderContainer makeContainer({bool online = true}) {
    return ProviderContainer(overrides: [
      pokemonBackendRepositoryProvider.overrideWithValue(mockRepo),
      pokeApiRepositoryProvider.overrideWithValue(mockPokeApi),
      backendFallbackBoxProvider.overrideWithValue(mockBox),
      backendFallbackIsOnlineProvider.overrideWithValue(() async => online),
    ]);
  }

  test('returns ResolvedPokemon from backend on success', () async {
    when(() => mockRepo.fetchResolved(6, gen: any(named: 'gen')))
        .thenAnswer((_) async => _makeBackendResponse());

    final container = makeContainer();
    final result =
        await container.read(resolvedPokemonProvider((id: 6, gen: null)).future);

    expect(result.id, 6);
    expect(result.detail.types, ['fire', 'flying']); // toPokemonEntry lowercases types
    expect(result.species.evolutionChainId, 2);
    expect(result.spriteUrls.officialArtwork, 'https://example.com/art/6.png');
    verify(() => mockBox.put('resolved_6', any())).called(1);
  });

  test('serves cached data (within 24h grace) when backend fails', () async {
    final cachedResponse = _makeBackendResponse();
    when(() => mockBox.get('resolved_6')).thenReturn({
      'payload': _resolvedPokemonJsonFrom(cachedResponse),
      'expiresAt': DateTime.now().millisecondsSinceEpoch - 1000, // just expired
    });
    when(() => mockRepo.fetchResolved(6, gen: any(named: 'gen')))
        .thenThrow(Exception('backend down'));

    final container = makeContainer();
    final result =
        await container.read(resolvedPokemonProvider((id: 6, gen: null)).future);

    expect(result.id, 6);
  });

  test('falls back to offline PokéAPI assembly when backend and cache both fail', () async {
    when(() => mockRepo.fetchResolved(6, gen: any(named: 'gen')))
        .thenThrow(Exception('backend down'));
    when(() => mockPokeApi.fetchPokemon(6)).thenAnswer((_) async => PokemonEntry(
          id: 6,
          name: 'charizard',
          speciesName: 'charizard',
          height: 17,
          weight: 905,
          types: ['fire', 'flying'],
          stats: {'hp': 78},
          formNames: ['charizard'],
        ));
    when(() => mockPokeApi.fetchPokemonSpecies(6)).thenAnswer((_) async => const PokemonSpeciesEntry(
          id: 6,
          name: 'charizard',
          eggGroups: [],
          flavorTextEntries: [],
          evolutionChainId: 2,
        ));
    when(() => mockPokeApi.fetchPokemonByName('charizard')).thenAnswer((_) async => PokemonEntry(
          id: 6,
          name: 'charizard',
          height: 17,
          weight: 905,
          types: ['fire', 'flying'],
          formNames: ['charizard'], // single form → cosmeticFormsProvider returns []
        ));

    final container = makeContainer();
    final result =
        await container.read(resolvedPokemonProvider((id: 6, gen: null)).future);

    expect(result.id, 6);
    expect(result.species.evolutionChainId, 2);
  });

  test('explicit gen uses gen-specific cache key resolved_{id}_g{gen}', () async {
    when(() => mockRepo.fetchResolved(6, gen: any(named: 'gen')))
        .thenAnswer((_) async => _makeBackendResponse());

    final container = makeContainer();
    await container.read(resolvedPokemonProvider((id: 6, gen: 5)).future);

    verify(() => mockBox.put('resolved_6_g5', any())).called(1);
  });

  // #360: a female chip's artwork is the base Pokémon's backend home_female
  // (the sprite service's choice), not a client-built home/female/{id}.png.
  test('female cosmetic entry carries the base home_female as its artwork', () async {
    const art = 'https://sprites.example.test/files/pokeapi/rev/sprites/pokemon/other/home';
    when(() => mockRepo.fetchResolved(521, gen: any(named: 'gen')))
        .thenAnswer((_) async => _makeBackendResponse({
              'pokemon_id': 521, 'name': 'unfezant', 'species_name': 'unfezant',
              'forms': [{'name': 'unfezant', 'form_id': 521, 'is_default': true,
                         'front_sprite_url': null, 'sprite_urls': null}],
              'sprite_urls': {
                'official_artwork': '$art/../official-artwork/521.png',
                'home': '$art/521.png',
                'home_female': '$art/female/521.png',
                'home_female_shiny': '$art/shiny/female/521.png',
              },
            }));

    final container = makeContainer();
    final result =
        await container.read(resolvedPokemonProvider((id: 521, gen: null)).future);

    final female = result.cosmeticForms.singleWhere((f) => f.formName == 'female');
    expect(female.name, 'unfezant-female');
    expect(female.officialArtworkUrl, '$art/female/521.png');
    expect(female.officialArtworkShinyUrl, '$art/shiny/female/521.png');
  });

  // #496: the second app start renders from the cache, then picks up a
  // backend change (e.g. a sprite admin pin) in the background.
  test('cached entry renders at once and is replaced when the backend changed',
      () async {
    final store = <dynamic, dynamic>{};
    when(() => mockBox.get(any()))
        .thenAnswer((i) => store[i.positionalArguments[0]]);
    when(() => mockBox.put(any(), any())).thenAnswer((i) async {
      store[i.positionalArguments[0]] = i.positionalArguments[1];
    });
    const newArt = 'https://example.com/art/6-pinned.png';

    // First start: nothing cached, so the backend answer is cached.
    when(() => mockRepo.fetchResolved(6, gen: any(named: 'gen')))
        .thenAnswer((_) async => _makeBackendResponse());
    final first = makeContainer();
    await first.read(resolvedPokemonProvider((id: 6, gen: null)).future);
    first.dispose();
    clearInteractions(mockRepo);

    // Second start (new session): the backend now has a different sprite.
    resetBackendRevalidation();
    // Held until the cached value has been read.
    final release = Completer<void>();
    when(() => mockRepo.fetchResolved(6, gen: any(named: 'gen')))
        .thenAnswer((_) async {
      await release.future;
      return _makeBackendResponse({
        'sprite_urls': {'official_artwork': newArt},
      });
    });
    final second = makeContainer();
    addTearDown(second.dispose);
    final provider = resolvedPokemonProvider((id: 6, gen: null));
    final sub = second.listen(provider, (_, _) {});
    addTearDown(sub.close);

    final cached = await second.read(provider.future);
    expect(cached.spriteUrls.officialArtwork, 'https://example.com/art/6.png');

    release.complete();
    await Future<void>.delayed(Duration.zero);
    final refreshed = await second.read(provider.future);
    expect(refreshed.spriteUrls.officialArtwork, newArt);
    // One background call; the rebuild after it is served from the cache.
    verify(() => mockRepo.fetchResolved(6, gen: any(named: 'gen'))).called(1);
  });
}

PokemonResolvedBackendResponse _makeBackendResponse([Map<String, dynamic> overrides = const {}]) =>
    PokemonResolvedBackendResponse.fromJson({
      'pokemon_id': 6, 'gen': 9, 'name': 'charizard',
      'types': ['Fire', 'Flying'],
      'base_stats': {'hp': 78, 'attack': 84, 'defense': 78,
                     'special-attack': 109, 'special-defense': 85, 'speed': 100},
      'abilities': [{'name': 'blaze', 'is_hidden': false, 'slot': 1}],
      'height': 17, 'weight': 905, 'base_experience': 240,
      'species_name': 'charizard', 'moves': [], 'moves_url': null,
      'supplement_moves': [], 'smogon_analyses': null,
      'varieties': [], 'varieties_url': null,
      'forms': [{'name': 'charizard', 'form_id': 6, 'is_default': true,
                 'front_sprite_url': null, 'sprite_urls': null}],
      'forms_url': null,
      'sprite_urls': {
        'official_artwork': 'https://example.com/art/6.png',
        'official_artwork_shiny': null, 'home': null, 'home_shiny': null,
        'home_female': null, 'home_female_shiny': null, 'game_front': null,
        'game_front_shiny': null, 'game_front_female': null,
        'game_front_female_shiny': null,
      },
      'resolved_at': '2026-06-18T12:00:00Z',
      'genus': 'Flame Pokémon', 'generation_name': 'generation-i',
      'gender_rate': 1, 'capture_rate': 45, 'base_happiness': 70,
      'hatch_counter': 20, 'growth_rate': 'medium-slow',
      'egg_groups': ['monster', 'dragon'], 'flavor_text_entries': [],
      'flavor_text_url': null, 'is_baby': false,
      'is_legendary': false, 'is_mythical': false, 'evolution_chain_id': 2,
      ...overrides,
    });

/// Mirrors what [resolvedPokemonProvider]'s `_fromBackendResponse` +
/// `ResolvedPokemon.toJson` produce, for pre-seeding the mock cache.
Map<String, dynamic> _resolvedPokemonJsonFrom(PokemonResolvedBackendResponse r) {
  final detail = r.toPokemonEntry();
  final species = r.toPokemonSpeciesEntry();
  return {
    'detail': detail.toJson(),
    'species': species.toCacheJson(),
    'cosmetic_forms': [],
    'sprite_urls': r.spriteUrls.toJson(),
    'supplement_moves': [],
    'smogon_analyses': null,
  };
}
