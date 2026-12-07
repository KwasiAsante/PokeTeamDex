// TM numbers in the team builder (#539): the slot's move rows and the move
// picker show each move's TM/HM/TR in the format's game (Scarlet/Violet for
// an S/V team), from the gen-scoped learnset's `machine` (#522). Moves with
// no machine row in that game, and teams without a format, show none.

import 'package:drift/drift.dart' show Value;
import 'package:flutter_test/flutter_test.dart';
import 'package:hive_flutter/hive_flutter.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mocktail/mocktail.dart';
import 'package:poke_team_dex/data/pokemon_data_registry.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/features/teams/presentation/slot_config_screen.dart';
import 'package:poke_team_dex/services/catalog/catalog_models.dart';
import 'package:poke_team_dex/services/format/format_models.dart';
import 'package:poke_team_dex/services/format/format_providers.dart';
import 'package:poke_team_dex/services/format/format_service.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_species_entry.dart';
import 'package:poke_team_dex/services/pokeapi/poke_api_providers.dart';
import 'package:poke_team_dex/services/pokeapi/poke_api_repository.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart';
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_backend_repository.dart';
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_resolved_providers.dart';
import 'package:poke_team_dex/services/util/backend_provider_utils.dart';

import '../helpers/test_app.dart';
import '../helpers/test_database.dart';

class _MockApi extends Mock implements PokeApiRepository {}

class _MockBackend extends Mock implements PokemonBackendRepository {}

class _MockBox extends Mock implements Box {}

class _MockFormats extends Mock implements FormatService {}

const _sv = GameFormat(id: 'sv', name: 'Scarlet/Violet', short: 'S/V', type: FormatType.game, gen: 9);
const _gen8 = GameFormat(id: 'gen8', name: 'Generation 8', short: 'Gen 8', type: FormatType.general, gen: 8);

MoveLearnDetail _tm(String vg, String? item) =>
    MoveLearnDetail(versionGroup: vg, method: 'machine', level: 0, machine: item);

final _gen9Moves = [
  MoveSummary(name: 'thunder-punch', learnDetails: [_tm('scarlet-violet', 'tm067')]),
  MoveSummary(name: 'flamethrower', learnDetails: [_tm('scarlet-violet', 'tm125')]),
  // A Showdown supplement row: no machine. And a level-up move.
  MoveSummary(name: 'dragon-dance', learnDetails: [_tm('scarlet-violet', null)]),
  const MoveSummary(name: 'ember', learnDetails: [
    MoveLearnDetail(versionGroup: 'scarlet-violet', method: 'level-up', level: 1),
  ]),
];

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

final _mainScrollable = find.byType(Scrollable).first;

void main() {
  setUpAll(() async {
    TestWidgetsFlutterBinding.ensureInitialized();
    await PokemonDataRegistry.initialize();
  });

  group('machineVersionGroupFor / machineItemsFor', () {
    test('a game format uses its game, a general one its gen\'s battle game', () {
      expect(machineVersionGroupFor(_sv), 'scarlet-violet');
      expect(machineVersionGroupFor(_gen8), 'sword-shield');
      expect(
          machineVersionGroupFor(const GameFormat(
              id: 'usum', name: 'US/UM', short: 'US/UM', type: FormatType.game, gen: 7)),
          'ultra-sun-ultra-moon');
      // PokéAPI's name, not "brilliant-diamond-and-shining-pearl".
      expect(
          machineVersionGroupFor(const GameFormat(
              id: 'bdsp', name: 'BD/SP', short: 'BD/SP', type: FormatType.game, gen: 8)),
          'brilliant-diamond-shining-pearl');
    });

    test('only machine rows in that game, with a machine', () {
      expect(machineItemsFor(_gen9Moves, 'scarlet-violet'),
          {'thunder-punch': 'tm067', 'flamethrower': 'tm125'});
      expect(machineItemsFor(_gen9Moves, 'sword-shield'), isEmpty);
    });
  });

  group('slot config', () {
    late _MockApi api;
    late _MockBackend backend;
    late _MockBox box;
    late _MockFormats formats;

    setUp(() {
      api = _MockApi();
      when(() => api.fetchPokemon(any())).thenAnswer((_) async => PokemonEntry(
            id: 6, name: 'charizard', height: 17, weight: 905, types: ['fire', 'flying'],
            stats: const {'hp': 78, 'attack': 84, 'defense': 78,
                'special-attack': 109, 'special-defense': 85, 'speed': 100},
            abilities: const [AbilityInfo(name: 'blaze', isHidden: false, slot: 1)],
          ));
      when(() => api.fetchPokemonSpecies(any())).thenAnswer((_) async => const PokemonSpeciesEntry(
          id: 6, name: 'charizard', eggGroups: ['monster', 'dragon'], flavorTextEntries: [], varieties: []));
      when(() => api.fetchPokemonEncounters(any())).thenAnswer((_) async => []);
      when(() => api.fetchItemList()).thenAnswer((_) async => []);
      when(() => api.fetchAbilityList()).thenAnswer((_) async => []);
      when(() => api.fetchPriorEvoEntries(any())).thenAnswer((_) async => []);

      backend = _MockBackend();
      when(() => backend.fetchResolved(any(), gen: any(named: 'gen')))
          .thenAnswer((_) async => PokemonResolvedBackendResponse.fromJson(_resolvedJson()));
      when(() => backend.fetchMoves(any(), gen: any(named: 'gen'))).thenAnswer((_) async => _gen9Moves);
      when(() => backend.fetchCatalogAbility(any())).thenAnswer(
          (_) async => const BackendAbilityEntry(name: 'blaze', displayName: 'Blaze', gen: 3));
      when(() => backend.fetchCatalogItem(any())).thenAnswer(
          (_) async => const BackendItemEntry(name: 'leftovers', displayName: 'Leftovers', gen: 2));
      when(() => backend.fetchCatalogMove(any())).thenAnswer((inv) async {
        final name = inv.positionalArguments.first as String;
        return BackendMoveEntry(
            name: name,
            displayName: name.split('-').map((w) => '${w[0].toUpperCase()}${w.substring(1)}').join(' '),
            gen: 1,
            type: 'normal',
            damageClass: 'physical');
      });

      box = _MockBox();
      when(() => box.get(any())).thenReturn(null);
      when(() => box.put(any(), any())).thenAnswer((_) async {});

      formats = _MockFormats();
      when(() => formats.formatById('sv')).thenReturn(_sv);
      when(() => formats.formatById(any(that: isNot('sv')))).thenReturn(null);
      when(() => formats.isInitialized).thenReturn(true);
      when(() => formats.initialize()).thenAnswer((_) async {});
    });

    Future<int> seed(AppDatabase db, {String? format}) async {
      final now = DateTime.now();
      final teamId = await db.into(db.teams).insert(TeamsCompanion(
            name: const Value('TM Team'),
            formatLabel: Value(format),
            createdAt: Value(now),
            updatedAt: Value(now),
          ));
      await db.into(db.teamSlots).insert(TeamSlotsCompanion(
            teamId: Value(teamId),
            slot: const Value(1),
            pokemonId: const Value(6),
            level: const Value(50),
            move1: const Value('thunder-punch'),
            move2: const Value('dragon-dance'),
            createdAt: Value(now),
            updatedAt: Value(now),
          ));
      return teamId;
    }

    Future<void> pump(WidgetTester tester, {String? format}) async {
      final db = openTestDatabase();
      final teamId = await seed(db, format: format);
      await pumpTestApp(
        tester,
        SlotConfigScreen(teamId: teamId, slotNumber: 1),
        db: db,
        extraOverrides: [
          pokeApiRepositoryProvider.overrideWithValue(api),
          pokemonBackendRepositoryProvider.overrideWithValue(backend),
          backendFallbackBoxProvider.overrideWithValue(box),
          backendFallbackIsOnlineProvider.overrideWithValue(() async => true),
          formatServiceProvider.overrideWithValue(formats),
          allFormatsProvider.overrideWith((_) async => [_sv]),
          generalFormatsProvider.overrideWith((_) async => []),
          gameFormatsProvider.overrideWith((_) async => [_sv]),
        ],
      );
      await tester.pumpAndSettle();
    }

    Future<void> dispose(WidgetTester tester) async {
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    }

    testWidgets('the slot shows its move\'s TM for the format\'s game', (tester) async {
      await pump(tester, format: 'sv');
      await tester.scrollUntilVisible(find.byKey(const ValueKey('machine-badge-tm067')), 200, scrollable: _mainScrollable);
      expect(find.text('TM067'), findsOneWidget);
      // Dragon Dance has no machine number in the data: no badge.
      expect(find.byKey(const ValueKey('machine-badge-tm125')), findsNothing);
      await dispose(tester);
    });

    testWidgets('the picker shows each move\'s TM', (tester) async {
      await pump(tester, format: 'sv');
      await tester.scrollUntilVisible(find.text('Dragon Dance'), 200, scrollable: _mainScrollable);
      await tester.tap(find.text('Dragon Dance'));
      await tester.pumpAndSettle();
      expect(find.text('Search moves…'), findsOneWidget);
      expect(find.byKey(const ValueKey('machine-badge-tm125')), findsOneWidget); // Flamethrower
      expect(find.text('TM067'), findsNWidgets(2)); // the slot row and the picker
      await dispose(tester);
    });

    testWidgets('a team without a format shows no TM numbers', (tester) async {
      await pump(tester);
      await tester.scrollUntilVisible(find.text('Thunder Punch'), 200, scrollable: _mainScrollable);
      expect(find.text('TM067'), findsNothing);
      await dispose(tester);
    });
  });
}
