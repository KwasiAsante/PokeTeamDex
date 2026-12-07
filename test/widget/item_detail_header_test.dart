// Item detail header (#421): the icon is the catalog's (the sprite service's
// choice, #420), the same as the item list's. PokéAPI's own URL only while
// the catalog entry is loading or can't be fetched.

import 'dart:async';

import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:poke_team_dex/features/items/presentation/item_detail_screen.dart';
import 'package:poke_team_dex/features/items/providers/items_provider.dart';
import 'package:poke_team_dex/services/catalog/catalog_models.dart';
import 'package:poke_team_dex/services/pokeapi/models/item_entry.dart';

import '../helpers/test_app.dart';
import '../helpers/test_database.dart';

const _catalogUrl =
    'https://sprites.example.test/files/pokesprite/r/items/hold-item/leftovers.png';
const _pokeApiUrl =
    'https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/items/leftovers.png';

const _pokeApiItem = ItemEntry(
  name: 'leftovers',
  category: 'held-items',
  spriteUrl: _pokeApiUrl,
);

String? _headerUrl(WidgetTester tester) {
  final finder = find.byKey(const ValueKey('item-header-sprite'));
  if (finder.evaluate().isEmpty) return null;
  return tester.widget<CachedNetworkImage>(finder).imageUrl;
}

Future<void> _pump(
  WidgetTester tester,
  Future<BackendItemEntry> Function() catalog,
) async {
  await pumpTestApp(
    tester,
    const ItemDetailScreen(itemName: 'leftovers'),
    db: openTestDatabase(),
    extraOverrides: [
      catalogItemProvider('leftovers').overrideWith((ref) => catalog()),
      itemProvider('leftovers').overrideWith((ref) async => _pokeApiItem),
    ],
  );
  await tester.pump();
  await tester.pump();
}

void main() {
  testWidgets('the header shows the catalog icon, not PokéAPI\'s', (
    tester,
  ) async {
    await _pump(
      tester,
      () async => const BackendItemEntry(
        name: 'leftovers',
        displayName: 'Leftovers',
        gen: 2,
        sprite: _catalogUrl,
      ),
    );
    expect(_headerUrl(tester), _catalogUrl);
  });

  testWidgets('while the catalog entry loads, PokéAPI\'s icon', (tester) async {
    final pending = Completer<BackendItemEntry>();
    await _pump(tester, () => pending.future);
    expect(_headerUrl(tester), _pokeApiUrl);
    pending.complete(
      const BackendItemEntry(
        name: 'leftovers',
        displayName: 'Leftovers',
        gen: 2,
        sprite: _catalogUrl,
      ),
    );
    await tester.pump();
    await tester.pump();
    expect(_headerUrl(tester), _catalogUrl);
  });

  testWidgets('when the catalog entry fails, PokéAPI\'s icon', (tester) async {
    await _pump(tester, () async => throw Exception('offline'));
    expect(_headerUrl(tester), _pokeApiUrl);
  });
  group('title', () {
    Future<void> pumpTm(WidgetTester tester, Future<BackendItemEntry> Function() catalog,
        {String? englishName}) async {
      await pumpTestApp(
        tester,
        const ItemDetailScreen(itemName: 'tm112'),
        db: openTestDatabase(),
        extraOverrides: [
          catalogItemProvider('tm112').overrideWith((ref) => catalog()),
          itemProvider('tm112').overrideWith(
              (ref) async => ItemEntry(name: 'tm112', englishName: englishName)),
        ],
      );
      await tester.pump();
      await tester.pump();
    }

    testWidgets("the catalog's name in the app bar and header, not the slug", (tester) async {
      await pumpTm(tester,
          () async => const BackendItemEntry(name: 'tm112', displayName: 'TM112', gen: 9));
      expect(find.text('TM112'), findsNWidgets(2));
      expect(find.text('Tm112'), findsNothing);
    });

    testWidgets("without the catalog, PokéAPI's English name", (tester) async {
      await pumpTm(tester, () async => throw Exception('offline'), englishName: 'TM112');
      expect(find.text('TM112'), findsNWidgets(2));
    });

    testWidgets('without either, the title-cased slug', (tester) async {
      await pumpTm(tester, () async => throw Exception('offline'));
      expect(find.text('Tm112'), findsNWidgets(2));
    });
  });
}
