// Ribbon images from the backend's /misc/ribbon (#425). The app holds each
// ribbon's misc key; the image is the sprite service's choice. Ribbon IDs
// (stored in team_slots.ribbons) don't change.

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

// Ribbons with no art from any source (and, for the Battle Tower and
// Battle Tree (Super) entries, no real ribbon of that name).
const _withoutArt = {
  'bt-normal', 'bt-great', 'bt-ultra', 'bt-master', 'btree-super',
  'twinkling-star', 'once-in-day', 'count-50', 'count-100', 'count-1000',
  'count-2000', 'count-5000', 'count-10000', 'count-25000', 'count-50000',
  'count-75000', 'count-100000',
};

Future<void> _pump(
  WidgetTester tester,
  RibbonInfo ribbon,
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
  group('ribbon catalog', () {
    final all = kRibbonCatalog.expand((c) => c.ribbons).toList();

    test('every misc key exists in /misc/ribbon with an image', () {
      final sprites = _fixture().spritesByKey;
      final missing = [
        for (final r in all)
          if (r.miscKey != null && !sprites.containsKey(r.miscKey)) r.miscKey,
      ];
      expect(missing, isEmpty);
    });

    test('exactly the ribbons without art have no misc key', () {
      expect({for (final r in all) if (r.miscKey == null) r.id}, _withoutArt);
    });

    test('ribbon IDs are unique and unchanged in number', () {
      expect(all.length, 82);
      expect(kRibbonById.length, all.length);
    });

    test('the contest ribbons are the Hoenn ones', () {
      expect(kRibbonById['cool-great']!.miscKey, 'ribbon/cool-ribbon-super-hoenn');
      expect(kRibbonById['beautiful-master']!.miscKey,
          'ribbon/beauty-ribbon-master-hoenn');
      expect(kRibbonById['clever-normal']!.miscKey, 'ribbon/smart-ribbon-hoenn');
      expect(kRibbonById['btree-normal']!.miscKey, 'ribbon/battle-tree-great-ribbon');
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
      await _pump(tester, kRibbonById['champion']!, () async => _fixture());
      expect(_imageUrl(tester),
          _fixture().spritesByKey['ribbon/champion-ribbon']);
      expect(_imageUrl(tester), startsWith('https://sprites.example.test/files/'));
    });

    testWidgets('a ribbon without art shows the fallback icon', (tester) async {
      await _pump(tester, kRibbonById['count-50']!, () async => _fixture());
      expect(_imageUrl(tester), isNull);
      expect(find.byIcon(Icons.workspace_premium_rounded), findsOneWidget);
    });

    testWidgets('the fallback icon while loading, then the image',
        (tester) async {
      final loading = Completer<BackendMiscCategory>();
      await _pump(tester, kRibbonById['effort']!, () => loading.future);
      expect(_imageUrl(tester), isNull);
      expect(find.byIcon(Icons.workspace_premium_rounded), findsOneWidget);
      loading.complete(_fixture());
      await tester.pump();
      await tester.pump();
      expect(_imageUrl(tester), _fixture().spritesByKey['ribbon/effort-ribbon']);
    });

    testWidgets('the fallback icon when /misc/ribbon fails', (tester) async {
      await _pump(tester, kRibbonById['champion']!,
          () async => throw Exception('offline'));
      expect(_imageUrl(tester), isNull);
      expect(find.byIcon(Icons.workspace_premium_rounded), findsOneWidget);
    });
  });
}
