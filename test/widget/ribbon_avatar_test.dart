// Ribbon images from the backend's /misc/ribbon (#425) and the ribbon
// catalog from shared/ribbons.json (#490). A ribbon's id is its misc name; the
// image is the sprite service's choice.

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:poke_team_dex/features/teams/data/ribbon_catalog.dart';
import 'package:poke_team_dex/features/teams/presentation/ribbon_avatar.dart';
import 'package:poke_team_dex/services/catalog/catalog_models.dart';
import 'package:poke_team_dex/services/catalog/misc_providers.dart';

import '../helpers/test_app.dart';
import '../helpers/test_database.dart';

/// The real /misc/ribbon response (2026-12-04 index), host rewritten.
BackendMiscCategory _fixture() => BackendMiscCategory.fromJson(
    jsonDecode(File('test/fixtures/misc_ribbon.json').readAsStringSync())
        as Map<String, dynamic>);

/// The ribbons the sprite service adds to misc.json (#490): no art yet.
Map<String, String> _extraNames() {
  final raw = jsonDecode(
          File('sprites/app/index/misc_extra.json').readAsStringSync())
      as Map<String, dynamic>;
  return {
    for (final e in (raw['ribbon'] as List).cast<Map<String, dynamic>>())
      'ribbon/${e['key']}': (e['name'] as Map<String, dynamic>)['eng'] as String,
  };
}

// Every ribbon ID the app stored before #490 (the hand-written catalog).
final _oldIds = {
  'champion', 'sinnoh-champ', 'kalos-champ', 'alola-champ', 'galar-champ',
  'regional-champ', 'national-champ', 'world-champ', 'battle-champ',
  'bt-normal', 'bt-great', 'bt-ultra', 'bt-master', 'bf-ability',
  'bf-great-ability', 'bf-double', 'bf-multi', 'bf-pair', 'bf-world',
  'btree-normal', 'btree-super', 'btree-master', 'legend',
  for (final c in ['cool', 'beautiful', 'cute', 'clever', 'tough'])
    for (final t in ['normal', 'great', 'ultra', 'master']) '$c-$t',
  'contest-memory', 'effort', 'best-friend', 'footprint', 'alert', 'shock',
  'downcast', 'careless', 'relax', 'snooze', 'smile', 'royal', 'gorgeous',
  'gorgeous-royal', 'classic', 'premier', 'birthday', 'special', 'souvenir',
  'wishing', 'country', 'national', 'earth', 'world', 'event', 'festival',
  'twinkling-star', 'master-rank', 'once-in-day',
  for (final n in [50, 100, 1000, 2000, 5000, 10000, 25000, 50000, 75000,
      100000])
    'count-$n',
};

Future<void> _pump(
  WidgetTester tester,
  RibbonInfo? ribbon,
  Future<BackendMiscCategory> Function() ribbons,
) async {
  await pumpTestApp(
    tester,
    Scaffold(body: RibbonAvatar(ribbon: ribbon, size: 20, iconSize: 16)),
    db: openTestDatabase(),
    extraOverrides: [
      miscCategoryProvider('ribbon').overrideWith((ref) => ribbons()),
    ],
  );
  await tester.pump();
  await tester.pump();
}

String? _imageUrl(WidgetTester tester) {
  final finder = find.byType(CachedNetworkImage);
  if (finder.evaluate().isEmpty) return null;
  return tester.widget<CachedNetworkImage>(finder).imageUrl;
}

void main() {
  setUpAll(() async {
    TestWidgetsFlutterBinding.ensureInitialized();
    await RibbonCatalog.initialize();
  });

  group('ribbon catalog', () {
    late RibbonCatalog catalog;
    late List<RibbonInfo> all;
    setUp(() {
      catalog = RibbonCatalog.instance;
      all = catalog.categories.expand((c) => c.ribbons).toList();
    });

    test('every ribbon is in /misc/ribbon or misc_extra.json, by its name', () {
      final names = {
        for (final e in _fixture().entries) e.key: e.name,
        ..._extraNames(),
      };
      expect([for (final r in all) if (names[r.miscKey] != r.name) r.id],
          isEmpty);
    });

    test('only the misc_extra.json ribbons lack art', () {
      final sprites = _fixture().spritesByKey;
      expect({for (final r in all) if (!sprites.containsKey(r.miscKey)) r.miscKey},
          _extraNames().keys.toSet());
    });

    test('106 unique ribbons in 7 categories, gens 3-9', () {
      expect(all.length, 106);
      expect(catalog.byId.length, all.length);
      expect(catalog.categories.map((c) => c.name), [
        'Champion', 'Battle', 'Contest (Hoenn)', 'Contest (Sinnoh)', 'Contest',
        'Memorial', 'Event',
      ]);
      expect(all.every((r) => r.minGen >= 3 && r.minGen <= 9), isTrue);
    });

    test('never-distributed ribbons and the gold looks are not listed', () {
      for (final n in ['marine', 'land', 'sky', 'red', 'green', 'blue',
          'festival', 'carnival', 'history']) {
        expect(catalog.byId, isNot(contains('$n-ribbon')));
      }
      expect(catalog.byId, isNot(contains('battle-memory-ribbon-gold')));
    });

    test('event ribbons use PKHeX\'s gen, not misc.json\'s', () {
      expect(catalog.byId['battle-champion-ribbon']!.minGen, 3);
      expect(catalog.byId['wishing-ribbon']!.minGen, 4);
      expect(catalog.byId['twinkling-star-ribbon']!.minGen, 8);
    });

    test('every old ID maps to a ribbon or is retired, never both', () {
      expect({...catalog.legacyIds.keys, ...catalog.retiredIds.keys}, _oldIds);
      expect(catalog.legacyIds.keys.toSet().intersection(catalog.retiredIds.keys.toSet()),
          isEmpty);
      expect([for (final v in catalog.legacyIds.values) if (!catalog.byId.containsKey(v)) v],
          isEmpty);
      expect(catalog.byId.keys.toSet().intersection(_oldIds), isEmpty);
    });

    test('old IDs resolve; contest ones to the Hoenn ribbons', () {
      expect(catalog.lookup('cool-great')!.id, 'cool-ribbon-super-hoenn');
      expect(catalog.lookup('clever-normal')!.id, 'smart-ribbon-hoenn');
      expect(catalog.lookup('btree-normal')!.id, 'battle-tree-great-ribbon');
      expect(catalog.lookup('twinkling-star')!.id, 'twinkling-star-ribbon');
      expect(catalog.lookup('champion-ribbon')!.name, 'Champion Ribbon');
      expect(catalog.canonicalId('bt-normal'), 'bt-normal');
      expect(catalog.lookup('bt-normal'), isNull);
      expect(catalog.displayName('bt-normal'), 'Battle Tower (Normal)');
      expect(catalog.displayName('made-up'), 'made-up');
    });
  });

  test('the misc category round-trips through the Hive cache JSON', () {
    final fixture = _fixture();
    final copy = BackendMiscCategory.fromJson(
        jsonDecode(jsonEncode(fixture.toJson())) as Map<String, dynamic>);
    expect(copy.spritesByKey, fixture.spritesByKey);
    expect(copy.entries.first.variants, fixture.entries.first.variants);
  });

  group('RibbonAvatar', () {
    testWidgets('shows the /misc/ribbon image for the ribbon', (tester) async {
      await _pump(tester, RibbonCatalog.instance.byId['champion-ribbon']!, () async => _fixture());
      expect(_imageUrl(tester),
          _fixture().spritesByKey['ribbon/champion-ribbon']);
      expect(_imageUrl(tester), startsWith('https://sprites.example.test/files/'));
    });

    testWidgets('a ribbon without art shows the fallback icon', (tester) async {
      await _pump(tester, RibbonCatalog.instance.byId['twinkling-star-ribbon']!,
          () async => _fixture());
      expect(_imageUrl(tester), isNull);
      expect(find.byIcon(Icons.workspace_premium_rounded), findsOneWidget);
    });

    testWidgets('a retired ribbon (null) shows the fallback icon',
        (tester) async {
      await _pump(tester, null, () async => _fixture());
      expect(_imageUrl(tester), isNull);
      expect(find.byIcon(Icons.workspace_premium_rounded), findsOneWidget);
    });

    testWidgets('the fallback icon while loading, then the image',
        (tester) async {
      final loading = Completer<BackendMiscCategory>();
      await _pump(tester, RibbonCatalog.instance.byId['effort-ribbon']!, () => loading.future);
      expect(_imageUrl(tester), isNull);
      expect(find.byIcon(Icons.workspace_premium_rounded), findsOneWidget);
      loading.complete(_fixture());
      await tester.pump();
      await tester.pump();
      expect(_imageUrl(tester), _fixture().spritesByKey['ribbon/effort-ribbon']);
    });

    testWidgets('the fallback icon when /misc/ribbon fails', (tester) async {
      await _pump(tester, RibbonCatalog.instance.byId['champion-ribbon']!,
          () async => throw Exception('offline'));
      expect(_imageUrl(tester), isNull);
      expect(find.byIcon(Icons.workspace_premium_rounded), findsOneWidget);
    });
  });
}
