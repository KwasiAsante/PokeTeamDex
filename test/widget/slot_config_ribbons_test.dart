// The slot config screen's ribbons with the shared/ribbons.json catalog
// (#490): IDs stored before #490 show as their ribbon and are saved under the
// new ID; a retired ID is kept, listed apart, and can be removed.

import 'dart:convert';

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
import 'package:poke_team_dex/services/format/format_providers.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_species_entry.dart';
import 'package:poke_team_dex/services/pokeapi/poke_api_providers.dart';
import 'package:poke_team_dex/services/pokeapi/poke_api_repository.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart'
    show AbilityInfo, PokemonResolvedBackendResponse;
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_backend_repository.dart';
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_resolved_providers.dart'
    show pokemonBackendRepositoryProvider;
import 'package:poke_team_dex/services/util/backend_provider_utils.dart';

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
    await PokemonDataRegistry.initialize(); // loads the ribbon catalog too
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

  Future<(int, int)> seed(AppDatabase db, List<String> ribbons) async {
    final now = DateTime.now();
    final teamId = await db.into(db.teams).insert(TeamsCompanion(
        name: const Value('Ribbons'), createdAt: Value(now), updatedAt: Value(now)));
    final slotId = await db.into(db.teamSlots).insert(TeamSlotsCompanion(
      teamId: Value(teamId),
      slot: const Value(1),
      pokemonId: const Value(6),
      level: const Value(50),
      ribbons: Value(jsonEncode(ribbons)),
      createdAt: Value(now),
      updatedAt: Value(now),
    ));
    return (teamId, slotId);
  }

  Future<void> pump(WidgetTester tester, AppDatabase db, int teamId) async {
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
        // No ribbon images: every chip shows the fallback icon.
        miscCategoryProvider('ribbon')
            .overrideWith((ref) async => throw Exception('offline')),
      ],
    );
    await tester.pumpAndSettle();
  }

  FilterChip chip(WidgetTester tester, String label) => tester.widget<FilterChip>(
      find.widgetWithText(FilterChip, label, skipOffstage: false).first);

  testWidgets('old IDs show as their ribbon; a retired one is listed apart',
      (tester) async {
    final db = openTestDatabase();
    final (teamId, _) = await seed(db, ['champion', 'cool-great', 'bt-normal']);
    await pump(tester, db, teamId);

    expect(chip(tester, 'Champion Ribbon').selected, isTrue);
    expect(chip(tester, 'Cool Ribbon Super').selected, isTrue);
    expect(chip(tester, 'Cool Ribbon Great').selected, isFalse); // the Sinnoh one
    expect(find.text('No longer in the ribbon list', skipOffstage: false),
        findsOneWidget);
    expect(find.byKey(const ValueKey('unlisted-ribbon-bt-normal'), skipOffstage: false),
        findsOneWidget);
    expect(find.text('Battle Tower (Normal)', skipOffstage: false), findsOneWidget);

    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(milliseconds: 1));
  });

  testWidgets('saving writes the new IDs and keeps a retired one',
      (tester) async {
    final db = openTestDatabase();
    final (teamId, slotId) = await seed(db, ['effort', 'bt-normal']);
    await pump(tester, db, teamId);

    await tester.tap(find.widgetWithText(TextButton, 'Save'));
    await tester.pumpAndSettle();

    final slot = await (db.select(db.teamSlots)..where((s) => s.id.equals(slotId)))
        .getSingle();
    expect((jsonDecode(slot.ribbons!) as List).toSet(), {'effort-ribbon', 'bt-normal'});

    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(milliseconds: 1));
  });

  testWidgets('a retired ID can be removed', (tester) async {
    final db = openTestDatabase();
    final (teamId, slotId) = await seed(db, ['effort', 'count-50']);
    await pump(tester, db, teamId);

    final unlisted = find.byKey(const ValueKey('unlisted-ribbon-count-50'));
    await tester.ensureVisible(unlisted);
    await tester.pumpAndSettle();
    expect(find.text('Count 50 Ribbon'), findsOneWidget);
    await tester.tap(find.descendant(
        of: unlisted, matching: find.byTooltip('Remove')));
    await tester.pumpAndSettle();
    expect(unlisted, findsNothing);

    await tester.tap(find.widgetWithText(TextButton, 'Save'));
    await tester.pumpAndSettle();
    final slot = await (db.select(db.teamSlots)..where((s) => s.id.equals(slotId)))
        .getSingle();
    expect(jsonDecode(slot.ribbons!), ['effort-ribbon']);

    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(milliseconds: 1));
  });
}
