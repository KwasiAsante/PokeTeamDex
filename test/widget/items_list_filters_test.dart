// Items list filters (#540): the Gen chip, the machine type row under the
// Machines pocket (the newest game's move type) and search by move taught.

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:poke_team_dex/features/items/presentation/items_screen.dart';
import 'package:poke_team_dex/features/items/providers/items_provider.dart';
import 'package:poke_team_dex/services/catalog/catalog_models.dart';

import '../helpers/test_app.dart';
import '../helpers/test_database.dart';

BackendItemMachine _m(String vg, int gen, String label, String move, String type) =>
    BackendItemMachine(versionGroup: vg, gen: gen, label: label, move: move, type: type);

final _leftovers = const BackendItemEntry(
  name: 'leftovers',
  displayName: 'Leftovers',
  gen: 2,
  category: 'held-items',
);

// Release order, as the catalog gives it: the newest game is last.
final _tm02 = BackendItemEntry(
  name: 'tm02',
  displayName: 'TM02',
  gen: 1,
  category: 'all-machines',
  machineKind: 'tm',
  machines: [
    _m('gold-silver', 2, 'TM02', 'headbutt', 'normal'),
    _m('scarlet-violet', 9, 'TM02', 'charm', 'fairy'),
    _m('legends-za', 9, 'TM02', 'dragon-claw', 'dragon'),
  ],
);

final _tm24 = BackendItemEntry(
  name: 'tm24',
  displayName: 'TM24',
  gen: 1,
  category: 'all-machines',
  machineKind: 'tm',
  machines: [
    _m('red-blue', 1, 'TM24', 'thunderbolt', 'electric'),
    _m('scarlet-violet', 9, 'TM24', 'snarl', 'dark'),
  ],
);

final _hm01 = BackendItemEntry(
  name: 'hm01',
  displayName: 'HM01',
  gen: 1,
  category: 'all-machines',
  machineKind: 'hm',
  machines: [_m('omega-ruby-alpha-sapphire', 6, 'HM01', 'cut', 'normal')],
);

final _items = [_leftovers, _tm02, _tm24, _hm01];

ProviderContainer _container() => ProviderContainer(overrides: [
      itemsListProvider.overrideWith((ref) async => _items),
    ]);

Future<List<String>> _filtered(ProviderContainer c) async {
  await c.read(itemsListProvider.future);
  return c.read(filteredItemsProvider).requireValue.map((i) => i.name).toList();
}

Future<void> _pump(WidgetTester tester) async {
  await pumpTestApp(
    tester,
    const ItemsScreen(),
    db: openTestDatabase(),
    extraOverrides: [itemsListProvider.overrideWith((ref) async => _items)],
  );
  await tester.pump();
  await tester.pump();
}

void main() {
  group('filteredItemsProvider', () {
    test('gen filter: items introduced in that gen', () async {
      final c = _container();
      addTearDown(c.dispose);
      c.read(itemsGenFilterProvider.notifier).state = 2;
      expect(await _filtered(c), ['leftovers']);
    });

    test('machine type: the newest game\'s move type only', () async {
      final c = _container();
      addTearDown(c.dispose);
      c.read(itemsMachineTypeFilterProvider.notifier).state = 'dragon';
      expect(await _filtered(c), ['tm02']);
      // TM02 is Charm (Fairy) in S/V, but its newest game is Legends Z-A.
      c.read(itemsMachineTypeFilterProvider.notifier).state = 'fairy';
      expect(await _filtered(c), isEmpty);
      c.read(itemsMachineTypeFilterProvider.notifier).state = 'normal';
      expect(await _filtered(c), ['hm01']);
    });

    test('search finds the machines that teach a move, in any game', () async {
      final c = _container();
      addTearDown(c.dispose);
      c.read(itemsSearchProvider.notifier).state = 'thunderbolt';
      expect(await _filtered(c), ['tm24']);
      c.read(itemsSearchProvider.notifier).state = 'dragon claw';
      expect(await _filtered(c), ['tm02']);
      // Item names still match.
      c.read(itemsSearchProvider.notifier).state = 'left';
      expect(await _filtered(c), ['leftovers']);
    });

    test('shownMachine: the matched move, else the newest game\'s', () {
      expect(shownMachine(_tm02, '')!.move, 'dragon-claw');
      expect(shownMachine(_tm02, 'Charm')!.move, 'charm');
      expect(shownMachine(_tm02, 'tm02')!.move, 'dragon-claw');
      expect(shownMachine(_leftovers, ''), isNull);
    });
  });

  group('ItemsScreen', () {
    testWidgets('machine rows show the move and its type', (tester) async {
      await _pump(tester);
      expect(find.byKey(const ValueKey('item-row-machine-tm02')), findsOneWidget);
      expect(find.text('Dragon Claw'), findsOneWidget);
      expect(find.byKey(const ValueKey('item-row-machine-leftovers')), findsNothing);
    });

    testWidgets('Gen chip filters by generation', (tester) async {
      await _pump(tester);
      await tester.tap(find.byKey(const ValueKey('items-gen-chip')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('items-gen-2')));
      await tester.pumpAndSettle();
      expect(find.text('Gen 2'), findsOneWidget);
      expect(find.text('Leftovers'), findsOneWidget);
      expect(find.text('TM02'), findsNothing);
    });

    testWidgets('type row only under Machines; leaving the pocket clears it', (
      tester,
    ) async {
      await _pump(tester);
      expect(find.byKey(const ValueKey('items-machine-types')), findsNothing);
      final machines = find.widgetWithText(FilterChip, 'Machines');
      await tester.dragUntilVisible(
        machines,
        find.byKey(const ValueKey('items-filter-row')),
        const Offset(-150, 0),
      );
      await tester.tap(machines);
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('items-machine-types')), findsOneWidget);

      final dragon = find.byKey(const ValueKey('items-machine-type-dragon'));
      await tester.ensureVisible(dragon);
      await tester.tap(dragon);
      await tester.pumpAndSettle();
      expect(find.text('TM02'), findsOneWidget);
      expect(find.text('TM24'), findsNothing);

      await tester.tap(machines);
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('items-machine-types')), findsNothing);
      expect(find.text('TM24'), findsOneWidget);
    });

    testWidgets('a move search shows the matched game\'s move', (tester) async {
      await _pump(tester);
      await tester.enterText(find.byType(SearchBar), 'charm');
      await tester.pumpAndSettle();
      expect(find.text('TM02'), findsOneWidget);
      expect(find.text('Charm'), findsOneWidget);
      expect(find.text('Dragon Claw'), findsNothing);
    });
  });
}
