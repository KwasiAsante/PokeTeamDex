// Slot config's G-Max header art and toggle (#515).

import 'package:drift/drift.dart' show Value;
import 'package:flutter_test/flutter_test.dart';
import 'package:hive_flutter/hive_flutter.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mocktail/mocktail.dart';
import 'package:poke_team_dex/data/pokemon_data_registry.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/features/teams/presentation/slot_config_screen.dart';
import 'package:poke_team_dex/services/catalog/catalog_models.dart';
import 'package:poke_team_dex/services/catalog/misc_providers.dart';
import 'package:poke_team_dex/features/pokedex/providers/pokemon_detail_provider.dart';
import 'package:poke_team_dex/shared/widgets/pokemon_sprite.dart';
import 'package:poke_team_dex/services/format/format_providers.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_species_entry.dart';
import 'package:poke_team_dex/services/pokeapi/poke_api_providers.dart';
import 'package:poke_team_dex/services/pokeapi/poke_api_repository.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart'
    show AbilityInfo, PokemonResolvedBackendResponse;
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_backend_repository.dart';
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_resolved_providers.dart'
    show pokemonBackendRepositoryProvider, pokemonVarietiesProvider;
import 'package:poke_team_dex/services/util/backend_provider_utils.dart';

import '../helpers/gmax_fixtures.dart';
import '../helpers/test_app.dart';
import '../helpers/test_database.dart';

class _MockPokeApi extends Mock implements PokeApiRepository {}

class _MockBackend extends Mock implements PokemonBackendRepository {}

class _MockBox extends Mock implements Box {}

PokemonEntry _entry() => PokemonEntry(
      id: 6,
      name: 'charizard',
      height: 17,
      weight: 905,
      types: ['fire', 'flying'],
      stats: {
        'hp': 78, 'attack': 84, 'defense': 78,
        'special-attack': 109, 'special-defense': 85, 'speed': 100,
      },
      abilities: [const AbilityInfo(name: 'blaze', isHidden: false, slot: 1)],
    );

const _species = PokemonSpeciesEntry(
  id: 6,
  name: 'charizard',
  eggGroups: ['monster', 'dragon'],
  flavorTextEntries: [],
  varieties: [],
);

Map<String, dynamic> _resolvedJson() => {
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
      'sprite_urls': {'official_artwork': null, 'official_artwork_shiny': null,
                      'home': null, 'home_shiny': null, 'home_female': null,
                      'home_female_shiny': null, 'game_front': null,
                      'game_front_shiny': null, 'game_front_female': null,
                      'game_front_female_shiny': null},
      'resolved_at': '2026-06-18T12:00:00Z',
      'genus': 'Flame Pokémon', 'generation_name': 'generation-i',
      'gender_rate': 1, 'capture_rate': 45, 'base_happiness': 70,
      'hatch_counter': 20, 'growth_rate': 'medium-slow',
      'egg_groups': ['monster', 'dragon'], 'flavor_text_entries': [],
      'flavor_text_url': null, 'is_baby': false,
      'is_legendary': false, 'is_mythical': false, 'evolution_chain_id': 2,
    };

void main() {
  setUpAll(() async {
    TestWidgetsFlutterBinding.ensureInitialized();
    await PokemonDataRegistry.initialize();
    registerFallbackValue(const Duration());
  });

  late _MockPokeApi api;
  late _MockBackend backend;
  late _MockBox box;

  setUp(() {
    api = _MockPokeApi();
    when(() => api.fetchPokemon(any())).thenAnswer((_) async => _entry());
    when(() => api.fetchPokemonSpecies(any())).thenAnswer((_) async => _species);
    when(() => api.fetchPokemonByName(any())).thenAnswer((_) async => _entry());
    when(() => api.fetchPokemonEncounters(any())).thenAnswer((_) async => []);
    when(() => api.fetchItemList()).thenAnswer((_) async => []);
    when(() => api.fetchAbilityList()).thenAnswer((_) async => []);
    when(() => api.fetchPriorEvoEntries(any())).thenAnswer((_) async => []);

    backend = _MockBackend();
    when(() => backend.fetchResolved(any(), gen: any(named: 'gen'))).thenAnswer(
        (_) async => PokemonResolvedBackendResponse.fromJson(_resolvedJson()));
    when(() => backend.fetchCatalogAbility(any())).thenAnswer((_) async =>
        const BackendAbilityEntry(name: 'blaze', displayName: 'Blaze', gen: 3));
    when(() => backend.fetchCatalogItem(any())).thenAnswer((_) async =>
        const BackendItemEntry(name: 'leftovers', displayName: 'Leftovers', gen: 2));
    when(() => backend.fetchCatalogMove(any())).thenAnswer((_) async =>
        const BackendMoveEntry(name: 'tackle', displayName: 'Tackle', gen: 1,
            type: 'normal', damageClass: 'physical'));

    box = _MockBox();
    when(() => box.get(any())).thenReturn(null);
    when(() => box.put(any(), any())).thenAnswer((_) async {});
  });

  Future<int> seed(AppDatabase db, {required bool enabled, bool shiny = false}) async {
    final now = DateTime.now();
    final teamId = await db.into(db.teams).insert(TeamsCompanion(
        name: const Value('G-Max'), createdAt: Value(now), updatedAt: Value(now)));
    await db.into(db.teamSlots).insert(TeamSlotsCompanion(
      teamId: Value(teamId),
      slot: const Value(1),
      pokemonId: const Value(6),
      level: const Value(50),
      isShiny: Value(shiny),
      hasGigantamax: const Value(true),
      gigantamaxEnabled: Value(enabled),
      createdAt: Value(now),
      updatedAt: Value(now),
    ));
    return teamId;
  }

  /// Pumps slot config for the seeded slot; returns the names looked up on
  /// PokéAPI with pokemonByNameProvider.
  Future<List<String>> pump(WidgetTester tester, AppDatabase db, int teamId) async {
    final byName = <String>[];
    await pumpTestApp(
      tester,
      SlotConfigScreen(teamId: teamId, slotNumber: 1),
      db: db,
      extraOverrides: [
        pokeApiRepositoryProvider.overrideWithValue(api),
        pokemonBackendRepositoryProvider.overrideWithValue(backend),
        backendFallbackBoxProvider.overrideWithValue(box),
        backendFallbackIsOnlineProvider.overrideWithValue(() async => true),
        allFormatsProvider.overrideWith((_) async => []),
        generalFormatsProvider.overrideWith((_) async => []),
        gameFormatsProvider.overrideWith((_) async => []),
        miscCategoryProvider('ribbon')
            .overrideWith((ref) async => throw Exception('offline')),
        pokemonVarietiesProvider
            .overrideWith((ref, key) async => kGmaxTestVarieties[key.id] ?? const []),
        pokemonByNameProvider.overrideWith((ref, name) async {
          byName.add(name);
          return _entry();
        }),
      ],
    );
    await tester.pumpAndSettle();
    return byName;
  }

  String? headerArt(WidgetTester tester) => tester
      .widget<PokemonSprite>(find.byType(PokemonSprite, skipOffstage: false).first)
      .defaultUrl;

  Future<void> cleanUp(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(milliseconds: 1));
  }

  // #515: the header's G-Max art came from PokéAPI with a client-built GitHub
  // HOME URL; it now comes from the backend's `-gmax` variety, like Mega.
  testWidgets('G-Max on: the header shows the -gmax variety, without PokéAPI',
      (tester) async {
    final db = openTestDatabase();
    final byName = await pump(tester, db, await seed(db, enabled: true));

    expect(headerArt(tester), 'https://s/charizard-gmax.png');
    expect(byName, isEmpty);
    await cleanUp(tester);
  });

  testWidgets('shiny G-Max: the -gmax variety\'s shiny art', (tester) async {
    final db = openTestDatabase();
    await pump(tester, db, await seed(db, enabled: true, shiny: true));

    expect(headerArt(tester), 'https://s/charizard-gmax-shiny.png');
    await cleanUp(tester);
  });

  testWidgets('G-Max factor but G-Max off: no G-Max art, and the toggle works',
      (tester) async {
    final db = openTestDatabase();
    final byName = await pump(tester, db, await seed(db, enabled: false));

    expect(headerArt(tester), isNot(contains('gmax')));
    expect(byName, isEmpty);
    // Varieties have loaded, so the switch shows (not "Loading form…").
    expect(find.text('Show G-Max sprite and G-Max Moves', skipOffstage: false),
        findsOneWidget);
    await cleanUp(tester);
  });
}
