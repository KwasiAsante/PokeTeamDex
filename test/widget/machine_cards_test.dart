// TM/HM/TR cards on the item and move detail screens (#525): online they come
// from the backend catalog (one row per game, newest first, with that game's
// disc and no /machine calls); without catalog machines (offline) the
// PokéAPI machine refs as before.

import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mocktail/mocktail.dart';
import 'package:poke_team_dex/features/items/presentation/item_detail_screen.dart';
import 'package:poke_team_dex/features/items/providers/items_provider.dart';
import 'package:poke_team_dex/features/moves/presentation/move_detail_screen.dart';
import 'package:poke_team_dex/features/moves/providers/moves_provider.dart';
import 'package:poke_team_dex/features/pokedex/providers/pokemon_detail_provider.dart'
    show moveProvider;
import 'package:poke_team_dex/services/catalog/catalog_models.dart';
import 'package:poke_team_dex/services/pokeapi/models/item_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/move_entry.dart';
import 'package:poke_team_dex/services/pokeapi/poke_api_providers.dart';
import 'package:poke_team_dex/services/pokeapi/poke_api_repository.dart';
import 'package:poke_team_dex/shared/widgets/machine_disc.dart';
import 'package:poke_team_dex/shared/widgets/type_badge.dart';

import '../helpers/test_app.dart';
import '../helpers/test_database.dart';

class _MockRepo extends Mock implements PokeApiRepository {}

const _disc = 'https://sprites.example.test/files/pokesprite/r/items/tm';

const _tm02 = BackendItemEntry(
  name: 'tm02',
  displayName: 'TM02',
  gen: 1,
  sprite: '$_disc/dragon.png',
  machineKind: 'tm',
  machines: [
    BackendItemMachine(
      versionGroup: 'gold-silver',
      gen: 2,
      label: 'TM02',
      move: 'curse',
      type: 'unknown',
    ),
    BackendItemMachine(
      versionGroup: 'scarlet-violet',
      gen: 9,
      label: 'TM02',
      move: 'charm',
      type: 'fairy',
      sprite: '$_disc/fairy.png',
    ),
    BackendItemMachine(
      versionGroup: 'legends-za',
      gen: 9,
      label: 'TM02',
      move: 'dragon-claw',
      type: 'dragon',
      sprite: '$_disc/dragon.png',
    ),
  ],
);

const _hm01 = BackendItemEntry(
  name: 'hm01',
  displayName: 'HM01',
  gen: 1,
  machineKind: 'hm',
  machines: [
    BackendItemMachine(
      versionGroup: 'omega-ruby-alpha-sapphire',
      gen: 6,
      label: 'HM01',
      move: 'cut',
      type: 'normal',
      sprite: '$_disc/../hm/normal.png',
    ),
  ],
);

const _tr01 = BackendItemEntry(
  name: 'tr01',
  displayName: 'TR01',
  gen: 8,
  machineKind: 'tr',
  machines: [
    BackendItemMachine(
      versionGroup: 'sword-shield',
      gen: 8,
      label: 'TR01',
      move: 'body-slam',
      type: 'normal',
      sprite: '$_disc/../tr/normal.png',
    ),
  ],
);

ItemEntry _pokeApiItem(String name) => ItemEntry(
  name: name,
  category: 'all-machines',
  machines: const [
    ItemMachineRef(
      machineUrl: 'https://pokeapi.co/api/v2/machine/1/',
      versionGroupName: 'red-blue',
    ),
  ],
);

Future<_MockRepo> _pumpItem(
  WidgetTester tester,
  String name,
  Future<BackendItemEntry> Function() catalog,
) async {
  final repo = _MockRepo();
  when(
    () => repo.fetchMachineMove(any()),
  ).thenAnswer((_) async => 'mega-punch');
  await pumpTestApp(
    tester,
    ItemDetailScreen(itemName: name),
    db: openTestDatabase(),
    extraOverrides: [
      pokeApiRepositoryProvider.overrideWithValue(repo),
      catalogItemProvider(name).overrideWith((ref) => catalog()),
      itemProvider(name).overrideWith((ref) async => _pokeApiItem(name)),
    ],
  );
  await tester.pump();
  await tester.pump();
  return repo;
}

List<String> _rowKeys(WidgetTester tester, String prefix) => tester
    .widgetList<Padding>(
      find.byWidgetPredicate(
        (w) =>
            w is Padding &&
            w.key is ValueKey<String> &&
            (w.key! as ValueKey<String>).value.startsWith(prefix),
      ),
    )
    .map((w) => (w.key! as ValueKey<String>).value.substring(prefix.length))
    .toList();

String? _discUrl(WidgetTester tester, String rowKey) => tester
    .widget<MachineDisc>(
      find.descendant(
        of: find.byKey(ValueKey(rowKey)),
        matching: find.byType(MachineDisc),
      ),
    )
    .url;

void main() {
  group('item detail', () {
    testWidgets('a TM: every game, newest first, with its move, type and disc', (
      tester,
    ) async {
      final repo = await _pumpItem(tester, 'tm02', () async => _tm02);
      await tester.scrollUntilVisible(find.byType(ItemMachinesCard), 200);
      expect(_rowKeys(tester, 'item-machine-'), [
        'legends-za',
        'scarlet-violet',
        'gold-silver',
      ]);
      expect(find.text('Legends: Z-A'), findsOneWidget);
      expect(find.text('Charm'), findsOneWidget);
      expect(find.text('Dragon Claw'), findsOneWidget);
      expect(
        _discUrl(tester, 'item-machine-scarlet-violet'),
        '$_disc/fairy.png',
      );
      // Curse's ??? TM in Gold/Silver: no disc (the placeholder), a ??? badge.
      expect(_discUrl(tester, 'item-machine-gold-silver'), isNull);
      expect(
        tester
            .widgetList<TypeBadge>(
              find.descendant(
                of: find.byKey(const ValueKey('item-machine-gold-silver')),
                matching: find.byType(TypeBadge),
              ),
            )
            .single
            .type,
        '???',
      );
      verifyNever(() => repo.fetchMachineMove(any()));
    });

    testWidgets('an HM', (tester) async {
      await _pumpItem(tester, 'hm01', () async => _hm01);
      await tester.scrollUntilVisible(find.byType(ItemMachinesCard), 200);
      expect(_rowKeys(tester, 'item-machine-'), ['omega-ruby-alpha-sapphire']);
      expect(find.text('OR/AS'), findsOneWidget);
      expect(find.text('Cut'), findsOneWidget);
    });

    testWidgets('a TR', (tester) async {
      await _pumpItem(tester, 'tr01', () async => _tr01);
      await tester.scrollUntilVisible(find.byType(ItemMachinesCard), 200);
      expect(_rowKeys(tester, 'item-machine-'), ['sword-shield']);
      expect(find.text('Body Slam'), findsOneWidget);
    });

    testWidgets('a disc loads through the sprite cache', (tester) async {
      await _pumpItem(tester, 'tm02', () async => _tm02);
      await tester.scrollUntilVisible(find.byType(ItemMachinesCard), 200);
      final images = tester
          .widgetList<CachedNetworkImage>(
            find.descendant(
              of: find.byType(ItemMachinesCard),
              matching: find.byType(CachedNetworkImage),
            ),
          )
          .map((i) => i.imageUrl);
      expect(images, ['$_disc/dragon.png', '$_disc/fairy.png']);
    });

    testWidgets('offline (no catalog machines): PokéAPI\'s machine refs', (
      tester,
    ) async {
      final repo = await _pumpItem(
        tester,
        'tm01',
        () async => throw Exception('offline'),
      );
      await tester.pump();
      expect(find.byType(ItemMachinesCard), findsNothing);
      await tester.scrollUntilVisible(find.text('Mega Punch'), 200);
      expect(find.text('Red/Blue'), findsOneWidget);
      verify(
        () => repo.fetchMachineMove('https://pokeapi.co/api/v2/machine/1/'),
      ).called(1);
    });
  });

  group('move detail', () {
    const charm = BackendMoveEntry(
      name: 'charm',
      displayName: 'Charm',
      gen: 2,
      type: 'fairy',
      damageClass: 'status',
      machines: [
        BackendMoveMachine(
          versionGroup: 'x-y',
          gen: 6,
          item: 'tm99',
          label: 'TM99',
        ),
        BackendMoveMachine(
          versionGroup: 'scarlet-violet',
          gen: 9,
          item: 'tm02',
          label: 'TM02',
        ),
      ],
    );
    const pokeApiCharm = MoveEntry(
      id: 204,
      name: 'charm',
      machines: [
        MoveMachineRef(
          machineUrl: 'https://pokeapi.co/api/v2/machine/9/',
          versionGroupName: 'x-y',
        ),
      ],
    );

    Future<_MockRepo> pumpMove(
      WidgetTester tester,
      Future<BackendMoveEntry> Function() catalog,
    ) async {
      final repo = _MockRepo();
      when(() => repo.fetchMachineByUrl(any())).thenAnswer(
        (_) async => {
          'name': 'tm99',
          'url': 'https://pokeapi.co/api/v2/item/tm99/',
        },
      );
      await pumpTestApp(
        tester,
        const MoveDetailScreen(moveName: 'charm'),
        db: openTestDatabase(),
        extraOverrides: [
          pokeApiRepositoryProvider.overrideWithValue(repo),
          catalogMoveProvider('charm').overrideWith((ref) => catalog()),
          moveProvider('charm').overrideWith((ref) async => pokeApiCharm),
          moveProvider('204').overrideWith((ref) async => pokeApiCharm),
          catalogItemProvider('tm02').overrideWith((ref) async => _tm02),
          catalogItemProvider(
            'tm99',
          ).overrideWith((ref) async => throw Exception('offline')),
        ],
      );
      await tester.pump();
      await tester.pump();
      return repo;
    }

    testWidgets('each game\'s machine with its disc, newest first', (
      tester,
    ) async {
      final repo = await pumpMove(tester, () async => charm);
      await tester.scrollUntilVisible(find.byType(MoveMachinesCard), 200);
      await tester.pump();
      expect(_rowKeys(tester, 'move-machine-'), ['scarlet-violet', 'x-y']);
      expect(find.text('TM02'), findsOneWidget);
      expect(find.text('TM99'), findsOneWidget);
      // The disc is the item's for that game; none while its entry fails.
      expect(
        _discUrl(tester, 'move-machine-scarlet-violet'),
        '$_disc/fairy.png',
      );
      expect(_discUrl(tester, 'move-machine-x-y'), isNull);
      verifyNever(() => repo.fetchMachineByUrl(any()));
    });

    testWidgets('offline (no catalog machines): PokéAPI\'s machine refs', (
      tester,
    ) async {
      final repo = await pumpMove(
        tester,
        () async => throw Exception('offline'),
      );
      await tester.pump();
      expect(find.byType(MoveMachinesCard), findsNothing);
      await tester.scrollUntilVisible(find.text('TM99'), 200);
      verify(
        () => repo.fetchMachineByUrl('https://pokeapi.co/api/v2/machine/9/'),
      ).called(1);
    });
  });
}
