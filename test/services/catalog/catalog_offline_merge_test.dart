// Regression tests for the offline catalog builders' non-mainline exclusion.
//
// Found by audit: PokéAPI's raw /ability and /item lists include entries that
// aren't part of the mainline games — Pokémon Conquest warlord "abilities"
// (e.g. "Aqua Boost") and Conquest "Data Card" items — and neither the
// backend nor the offline fallback filtered them out. Both leak into the
// live catalog. Verified against the real PokéAPI: Aqua Boost reports
// is_main_series=false but a *valid* mainline generation (generation-v), so
// a gen-based filter can't catch it; Data Card items likewise carry valid
// mainline game_indices. is_main_series (abilities) and category=="data-cards"
// (items) are the only reliable signals.

import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:poke_team_dex/services/catalog/catalog_offline_merge.dart';
import 'package:poke_team_dex/services/pokeapi/models/ability_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/item_entry.dart';
import 'package:poke_team_dex/services/pokeapi/poke_api_repository.dart';
import 'package:poke_team_dex/services/ps_data/ps_data_service.dart';

class _MockRepo extends Mock implements PokeApiRepository {}

class _MockPsData extends Mock implements PsDataService {}

void main() {
  late _MockRepo repo;
  late _MockPsData psData;

  setUp(() {
    repo = _MockRepo();
    psData = _MockPsData();
    when(() => psData.initialize()).thenAnswer((_) async {});
    when(() => psData.abilities).thenReturn(<String, dynamic>{});
    when(() => psData.items).thenReturn(<String, dynamic>{});
    when(() => psData.moves).thenReturn(<String, dynamic>{});
    when(() => psData.machineItem(any())).thenReturn(null);
    when(() => psData.machinesForMove(any())).thenReturn(const []);
    when(() => psData.versionGroupGen(any())).thenReturn(null);
  });

  group('buildOfflineAbilityCatalog excludes non-mainline abilities', () {
    setUp(() {
      when(() => repo.fetchAbilityList())
          .thenAnswer((_) async => ['aqua-boost', 'intimidate']);
      when(() => repo.fetchAbility('aqua-boost')).thenAnswer((_) async =>
          const AbilityEntry(id: 302, name: 'aqua-boost', isMainSeries: false));
      when(() => repo.fetchAbility('intimidate')).thenAnswer((_) async =>
          const AbilityEntry(id: 22, name: 'intimidate', isMainSeries: true));
    });

    test('catalog list omits the Conquest ability but keeps the real one',
        () async {
      final result = await buildOfflineAbilityCatalog(repo, psData);
      final names = result.map((a) => a.name).toSet();
      expect(names, contains('intimidate'));
      expect(names, isNot(contains('aqua-boost')));
    });

    test('single-entry lookup throws for the Conquest ability', () async {
      expect(
        () => buildOfflineAbilityEntry(repo, psData, 'aqua-boost'),
        throwsException,
      );
    });

    test('single-entry lookup still resolves a real ability', () async {
      final result = await buildOfflineAbilityEntry(repo, psData, 'intimidate');
      expect(result.name, 'intimidate');
    });
  });

  group('buildOfflineItemCatalog excludes Conquest data cards', () {
    setUp(() {
      when(() => repo.fetchItemList())
          .thenAnswer((_) async => ['data-card-01', 'master-ball']);
      when(() => repo.fetchItem('data-card-01')).thenAnswer((_) async =>
          const ItemEntry(id: 663, name: 'data-card-01', category: 'data-cards'));
      when(() => repo.fetchItem('master-ball')).thenAnswer((_) async =>
          const ItemEntry(id: 3, name: 'master-ball', category: 'standard-balls'));
    });

    test('catalog list omits the data card but keeps the real item', () async {
      final result = await buildOfflineItemCatalog(repo, psData);
      final names = result.map((i) => i.name).toSet();
      expect(names, contains('master-ball'));
      expect(names, isNot(contains('data-card-01')));
    });

    test('single-entry lookup throws for the data card', () async {
      expect(
        () => buildOfflineItemEntry(repo, psData, 'data-card-01'),
        throwsException,
      );
    });

    test('single-entry lookup still resolves a real item', () async {
      final result = await buildOfflineItemEntry(repo, psData, 'master-ball');
      expect(result.name, 'master-ball');
    });
  });

  group('offline item gen and name (#522)', () {
    test('Showdown item keeps Showdown name and gen', () async {
      when(() => psData.items).thenReturn(<String, dynamic>{
        'leftovers': {'name': 'Leftovers', 'gen': 2},
      });
      when(() => repo.fetchItem('leftovers')).thenAnswer(
        (_) async => const ItemEntry(
          id: 211,
          name: 'leftovers',
          englishName: 'Leftovers',
          introducedGen: 2,
        ),
      );
      final result = await buildOfflineItemEntry(repo, psData, 'leftovers');
      expect(result.displayName, 'Leftovers');
      expect(result.gen, 2);
    });

    test(
      'PokéAPI-only item takes the English name and game_indices gen',
      () async {
        when(() => repo.fetchItem('tm02')).thenAnswer(
          (_) async => const ItemEntry(
            id: 306,
            name: 'tm02',
            englishName: 'TM02',
            introducedGen: 1,
          ),
        );
        when(() => repo.fetchItem('ability-patch')).thenAnswer(
          (_) async => const ItemEntry(
            id: 1606,
            name: 'ability-patch',
            englishName: 'Ability Patch',
            introducedGen: 8,
          ),
        );
        final tm = await buildOfflineItemEntry(repo, psData, 'tm02');
        expect(tm.displayName, 'TM02');
        expect(tm.gen, 1);
        final patch = await buildOfflineItemEntry(
          repo,
          psData,
          'ability-patch',
        );
        expect(patch.gen, 8);
      },
    );

    test('without names or game_indices: title-cased slug and gen 1', () async {
      when(
        () => repo.fetchItem('odd-thing'),
      ).thenAnswer((_) async => const ItemEntry(id: 9999, name: 'odd-thing'));
      final result = await buildOfflineItemEntry(repo, psData, 'odd-thing');
      expect(result.displayName, 'Odd Thing');
      expect(result.gen, 1);
    });
  });

  group('offline machines from the bundled machines.json (#538)', () {
    setUp(() {
      when(() => psData.machineItem('tm51')).thenReturn({
        'label': 'TM51',
        'kind': 'tm',
        'first_gen': 4,
        'default': 'diamond-pearl',
        'machines': [
          {'version_group': 'diamond-pearl', 'move': 'roost', 'type': 'flying'},
        ],
      });
      when(() => psData.machineItem('tm02')).thenReturn({
        'label': 'TM02',
        'kind': 'tm',
        'first_gen': 1,
        'default': 'legends-za',
        'machines': [
          {'version_group': 'scarlet-violet', 'move': 'charm', 'type': 'fairy'},
          {'version_group': 'legends-za', 'move': 'dragon-claw', 'type': 'dragon'},
        ],
      });
      when(() => psData.versionGroupGen('diamond-pearl')).thenReturn(4);
      when(() => psData.versionGroupGen('scarlet-violet')).thenReturn(9);
      when(() => psData.versionGroupGen('legends-za')).thenReturn(9);
      when(() => psData.machinesForMove('charm')).thenReturn(
          const [(versionGroup: 'scarlet-violet', item: 'tm02')]);
    });

    test('a TM gets its kind and every game\'s move and type, no disc', () async {
      when(() => repo.fetchItem('tm02')).thenAnswer((_) async =>
          const ItemEntry(id: 306, name: 'tm02', englishName: 'TM02', introducedGen: 1));
      final tm = await buildOfflineItemEntry(repo, psData, 'tm02');
      expect(tm.machineKind, 'tm');
      expect(tm.machines.map((m) => (m.versionGroup, m.gen, m.label, m.move, m.type, m.sprite)), [
        ('scarlet-violet', 9, 'TM02', 'charm', 'fairy', null),
        ('legends-za', 9, 'TM02', 'dragon-claw', 'dragon', null),
      ]);
    });

    test('the machine\'s first gen beats glitch game_indices (TM51)', () async {
      when(() => repo.fetchItem('tm51')).thenAnswer((_) async =>
          const ItemEntry(id: 355, name: 'tm51', englishName: 'TM51', introducedGen: 1));
      expect((await buildOfflineItemEntry(repo, psData, 'tm51')).gen, 4);
    });

    test('other items have no machines', () async {
      when(() => repo.fetchItem('master-ball')).thenAnswer((_) async =>
          const ItemEntry(id: 1, name: 'master-ball', introducedGen: 1));
      final item = await buildOfflineItemEntry(repo, psData, 'master-ball');
      expect(item.machineKind, isNull);
      expect(item.machines, isEmpty);
    });

    test('a move gets the machines that teach it', () async {
      when(() => repo.fetchMove('charm')).thenThrow(Exception('offline'));
      when(() => psData.moves).thenReturn(<String, dynamic>{
        'charm': {'name': 'Charm', 'gen': 2, 'type': 'Fairy', 'category': 'Status'},
      });
      final move = await buildOfflineMoveEntry(repo, psData, 'charm');
      expect(move.machines.map((m) => (m.versionGroup, m.gen, m.item, m.label)), [
        ('scarlet-violet', 9, 'tm02', 'TM02'),
      ]);
    });
  });

  group('ItemEntry.fromJson (#522)', () {
    test('reads the English name and lowest game_indices generation', () {
      final entry = ItemEntry.fromJson({
        'id': 1606,
        'name': 'ability-patch',
        'names': [
          {
            'name': 'Patch Talent',
            'language': {'name': 'fr'},
          },
          {
            'name': 'Ability Patch',
            'language': {'name': 'en'},
          },
        ],
        'game_indices': [
          {
            'game_index': 1,
            'generation': {'name': 'generation-ix'},
          },
          {
            'game_index': 2,
            'generation': {'name': 'generation-viii'},
          },
        ],
      });
      expect(entry.englishName, 'Ability Patch');
      expect(entry.introducedGen, 8);
    });

    test('missing names and game_indices stay null', () {
      final entry = ItemEntry.fromJson({'id': 1, 'name': 'x'});
      expect(entry.englishName, isNull);
      expect(entry.introducedGen, isNull);
    });
  });
}
