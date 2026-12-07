import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hive_flutter/hive_flutter.dart';
import 'package:mocktail/mocktail.dart';
import 'package:poke_team_dex/data/pokemon_data_registry.dart';
import 'package:poke_team_dex/features/pokedex/presentation/pokemon_detail_screen.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_species_entry.dart';
import 'package:poke_team_dex/services/pokeapi/poke_api_providers.dart';
import 'package:poke_team_dex/services/pokeapi/poke_api_repository.dart';
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_backend_repository.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart';
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_resolved_providers.dart';
import 'package:poke_team_dex/services/ps_data/ps_data_providers.dart';
import 'package:poke_team_dex/services/ps_data/ps_data_service.dart';
import 'package:poke_team_dex/services/util/backend_provider_utils.dart';
import '../helpers/test_app.dart';
import '../helpers/test_database.dart';

class MockPokeApiRepository extends Mock implements PokeApiRepository {}
class _MockBackendRepo extends Mock implements PokemonBackendRepository {}
class _MockBox extends Mock implements Box {}

PokemonEntry _testEntry() => PokemonEntry(
      id: 25,
      name: 'pikachu',
      height: 4,
      weight: 60,
      types: ['electric'],
      stats: {
        'hp': 35,
        'attack': 55,
        'defense': 40,
        'special-attack': 50,
        'special-defense': 50,
        'speed': 90,
      },
    );

const _testSpecies = PokemonSpeciesEntry(
  id: 25,
  name: 'pikachu',
  genus: 'Mouse Pokémon',
  eggGroups: ['fairy', 'field'],
  flavorTextEntries: [],
  varieties: [],
);

void main() {
  late MockPokeApiRepository mockApi;
  late _MockBackendRepo mockBackend;
  late _MockBox mockBox;
  late PsDataService psData;

  setUpAll(() async {
    TestWidgetsFlutterBinding.ensureInitialized();
    await PokemonDataRegistry.initialize();
    registerFallbackValue('');
    registerFallbackValue(0);

    // Pre-initialize outside any testWidgets()/pumpAndSettle() cycle —
    // rootBundle.loadString() for shared/ps_data/ never resolves inside a
    // pumped widget-test frame in this environment (a flutter_test
    // asset-loading quirk, not a production issue: plain `test()` +
    // ProviderContainer suites load these same files fine). Doing the real
    // load here once and overriding psDataServiceProvider with the already-
    // initialized instance below means resolvedPokemonProvider's offline
    // path never has to await a real asset load mid-pump.
    psData = PsDataService();
    await psData.initialize();
  });

  setUp(() {
    mockApi = MockPokeApiRepository();
    mockBackend = _MockBackendRepo();
    mockBox = _MockBox();

    when(() => mockApi.fetchPokemon(any())).thenAnswer((_) async => _testEntry());
    when(() => mockApi.fetchPokemonSpecies(any())).thenAnswer((_) async => _testSpecies);
    when(() => mockApi.fetchPokemonByName(any())).thenAnswer((_) async => _testEntry());
    when(() => mockApi.fetchPokemonEncounters(any())).thenAnswer((_) async => []);

    // Cache always misses; backend always throws → provider falls back to PokéAPI path.
    when(() => mockBox.get(any())).thenReturn(null);
    when(() => mockBox.put(any(), any())).thenAnswer((_) async {});
    when(() => mockBackend.fetchResolved(any()))
        .thenThrow(Exception('test: backend disabled'));
    when(() => mockBackend.fetchCatalogAbility(any()))
        .thenThrow(Exception('test: backend disabled'));
  });

  List<dynamic> overrides() => [
        pokeApiRepositoryProvider.overrideWithValue(mockApi),
        pokemonBackendRepositoryProvider.overrideWithValue(mockBackend),
        backendFallbackBoxProvider.overrideWithValue(mockBox),
        backendFallbackIsOnlineProvider.overrideWithValue(() async => true),
        psDataServiceProvider.overrideWithValue(psData),
      ];

  group('PokemonDetailScreen', () {
    testWidgets('renders without crashing', (tester) async {
      final db = openTestDatabase();

      await pumpTestApp(
        tester,
        const PokemonDetailScreen(pokemonId: 25),
        db: db,
        extraOverrides: overrides(),
      );
      await tester.pumpAndSettle();

      // If it renders, we're good — no exceptions thrown
      expect(find.byType(PokemonDetailScreen), findsOneWidget);

      // Dispose widget tree inside test body so drift stream-cleanup timers
      // fire before the framework's _verifyInvariants() check.
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    });

    testWidgets('shows pokemon name after data loads', (tester) async {
      final db = openTestDatabase();

      await pumpTestApp(
        tester,
        const PokemonDetailScreen(pokemonId: 25),
        db: db,
        extraOverrides: overrides(),
      );
      await tester.pumpAndSettle();

      // Pokemon name should appear in the AppBar or the Overview tab
      expect(find.textContaining('Pikachu', findRichText: true), findsAny);

      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    });

    testWidgets('shows tab bar for navigation between sections', (tester) async {
      final db = openTestDatabase();

      await pumpTestApp(
        tester,
        const PokemonDetailScreen(pokemonId: 25),
        db: db,
        extraOverrides: overrides(),
      );
      await tester.pumpAndSettle();

      // Detail screen should show multiple tabs / sections
      // At minimum, Overview should be present
      expect(find.textContaining('Overview', findRichText: true), findsAny);

      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    });

    testWidgets('shows stats section in Overview tab', (tester) async {
      final db = openTestDatabase();

      await pumpTestApp(
        tester,
        const PokemonDetailScreen(pokemonId: 25),
        db: db,
        extraOverrides: overrides(),
      );
      await tester.pumpAndSettle();

      // The Stats tab or overview section should exist
      expect(find.textContaining('Stats', findRichText: true), findsAny);

      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    });
  });
  // ── Moves tab: TM numbers (#526) ───────────────────────────────────────────

  group('Moves tab TM numbers', () {
    MoveLearnDetail machine(String vg, String? item) =>
        MoveLearnDetail(versionGroup: vg, method: 'machine', level: 0, machine: item);

    final moves = [
      MoveSummary(name: 'thunderbolt', learnDetails: [
        machine('red-blue', 'tm24'),
        machine('brilliant-diamond-shining-pearl', 'tm24'),
        machine('scarlet-violet', 'tm126'),
      ]),
      MoveSummary(name: 'thunder-punch', learnDetails: [machine('scarlet-violet', 'tm067')]),
      // A Showdown supplement row: no machine.
      MoveSummary(name: 'volt-tackle', learnDetails: [machine('scarlet-violet', null)]),
      MoveSummary(name: 'flash', learnDetails: [machine('red-blue', 'hm05')]),
      MoveSummary(name: 'thunder-wave', learnDetails: [machine('yellow', null)]),
    ];

    Future<void> openMoves(WidgetTester tester) async {
      when(() => mockApi.fetchMove(any())).thenThrow(Exception('test: no move data'));
      when(() => mockApi.fetchPriorEvoEntries(any())).thenAnswer((_) async => []);
      await pumpTestApp(
        tester,
        const PokemonDetailScreen(pokemonId: 25),
        db: openTestDatabase(),
        extraOverrides: [
          ...overrides(),
          pokemonMovesProvider((id: 25, gen: null)).overrideWith((ref) async => moves),
        ],
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Moves').first);
      await tester.pumpAndSettle();
    }

    List<String> machineRows(WidgetTester tester) => tester
        .widgetList<Text>(find.byWidgetPredicate((w) =>
            w is Text && w.key is ValueKey<String> &&
            (w.key! as ValueKey<String>).value.startsWith('move-machine-label-')))
        .map((t) => '${(t.key! as ValueKey<String>).value.substring(19)} ${t.data}')
        .toList();

    Future<void> dispose(WidgetTester tester) async {
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    }

    testWidgets("the selected game's TM per move, by number; Showdown rows last", (tester) async {
      await openMoves(tester);
      // The newest game is selected first.
      expect(find.text('TM / HM / TR (3)'), findsOneWidget);
      expect(find.text('TM'), findsOneWidget); // the column header
      expect(machineRows(tester), ['thunder-punch TM067', 'thunderbolt TM126']);
      final volt = tester.getTopLeft(find.text('Volt Tackle')).dy;
      expect(volt, greaterThan(tester.getTopLeft(find.text('Thunderbolt')).dy));
      await dispose(tester);
    });

    testWidgets('another game: its own numbers, TMs before HMs', (tester) async {
      await openMoves(tester);
      await tester.tap(find.text('Red/Blue'));
      await tester.pumpAndSettle();
      expect(machineRows(tester), ['thunderbolt TM24', 'flash HM05']);
      expect(tester.getTopLeft(find.text('Flash')).dy,
          greaterThan(tester.getTopLeft(find.text('Thunderbolt')).dy));
      await dispose(tester);
    });

    testWidgets('a game with no machine numbers looks as before', (tester) async {
      await openMoves(tester);
      await tester.tap(find.text('Yellow'));
      await tester.pumpAndSettle();
      expect(find.text('Thunder Wave'), findsOneWidget);
      expect(find.text('TM'), findsNothing);
      expect(machineRows(tester), isEmpty);
      await dispose(tester);
    });

    testWidgets('game chips: release order, newest first, short labels', (tester) async {
      await openMoves(tester);
      final x = {
        for (final label in ['Scarlet/Violet', 'BD/SP', 'Yellow', 'Red/Blue'])
          label: tester.getTopLeft(find.text(label)).dx,
      };
      expect(x['Scarlet/Violet']!, lessThan(x['BD/SP']!));
      expect(x['BD/SP']!, lessThan(x['Yellow']!));
      expect(x['Yellow']!, lessThan(x['Red/Blue']!));
      await dispose(tester);
    });
  });
}
