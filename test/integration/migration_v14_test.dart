// Schema v14 (#491): the upgrade from v13 rewrites stored ribbon IDs — the
// IDs stored before #490 become today's, retired ones are dropped — in
// team_slots.ribbons and pokemon_instances.inherited_ribbons. A fresh
// database has nothing to migrate. The frozen maps match shared/ribbons.json.

import 'dart:convert';
import 'dart:io';

import 'package:drift/drift.dart' show OrderingTerm, Value;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/database/ribbon_id_migration.dart';

void main() {
  late Directory dir;
  late File file;

  setUp(() {
    dir = Directory.systemTemp.createTempSync('ptd_migration_');
    file = File('${dir.path}/app.sqlite');
  });

  tearDown(() => dir.deleteSync(recursive: true));

  /// A v13 database with slots and instances holding the given ribbon text.
  Future<void> makeV13(List<String?> slotRibbons, List<String?> inherited) async {
    final db = AppDatabase(NativeDatabase(file));
    final now = DateTime.now();
    final team = await db.into(db.teams).insert(TeamsCompanion(
        name: const Value('T'), createdAt: Value(now), updatedAt: Value(now)));
    for (final (i, r) in slotRibbons.indexed) {
      await db.into(db.teamSlots).insert(TeamSlotsCompanion(
          teamId: Value(team), slot: Value(i + 1), pokemonId: const Value(6),
          ribbons: Value(r), createdAt: Value(now), updatedAt: Value(now)));
    }
    for (final r in inherited) {
      await db.into(db.pokemonInstances).insert(PokemonInstancesCompanion.insert(
          pokemonId: 6, inheritedRibbons: Value(r)));
    }
    await db.customStatement('PRAGMA user_version = 13');
    await db.close();
  }

  test('v13 → v14 rewrites slot and instance ribbon IDs', () async {
    await makeV13([
      '["champion","cool-great","bt-normal"]',
      '["champion-ribbon","effort-ribbon"]', // already today's: untouched
      '["count-50"]',
      null,
      'not json',
    ], [
      '["effort","btree-normal","btree-super","effort-ribbon"]',
      null,
    ]);
    final db = AppDatabase(NativeDatabase(file));
    addTearDown(db.close);

    final slots = await (db.select(db.teamSlots)..orderBy([(s) => OrderingTerm(expression: s.slot)])).get();
    expect(slots.map((s) => s.ribbons), [
      '["champion-ribbon","cool-ribbon-super-hoenn"]',
      '["champion-ribbon","effort-ribbon"]',
      '[]',
      null,
      'not json',
    ]);
    final instances = await db.select(db.pokemonInstances).get();
    expect(instances.map((i) => i.inheritedRibbons), [
      '["effort-ribbon","battle-tree-great-ribbon"]',
      null,
    ]);
  });

  test('a fresh v14 database stores ribbons as given', () async {
    final db = AppDatabase(NativeDatabase(file));
    addTearDown(db.close);
    final inst = await db.into(db.pokemonInstances).insert(
        PokemonInstancesCompanion.insert(
            pokemonId: 6, inheritedRibbons: const Value('["effort-ribbon"]')));
    final row = await (db.select(db.pokemonInstances)..where((i) => i.id.equals(inst))).getSingle();
    expect(row.inheritedRibbons, '["effort-ribbon"]');
    expect(db.schemaVersion, 14);
  });

  test('the frozen maps match shared/ribbons.json', () {
    final j = jsonDecode(File('shared/ribbons.json').readAsStringSync())
        as Map<String, dynamic>;
    expect(kLegacyRibbonIdsV14, (j['legacyIds'] as Map).cast<String, String>());
    expect(kRetiredRibbonIdsV14, (j['retiredIds'] as Map).keys.toSet());
  });

  test('normalizeRibbonJson keeps order and unknown IDs', () {
    String? fix(String? v) => normalizeRibbonJson(v,
        legacy: kLegacyRibbonIdsV14, retired: kRetiredRibbonIdsV14);
    expect(fix('["future-ribbon","legend"]'), '["future-ribbon","legend-ribbon"]');
    expect(fix('["legend","legend-ribbon"]'), '["legend-ribbon"]');
    expect(fix('[1]'), '[1]');
    expect(fix('{}'), '{}');
    expect(fix(null), isNull);
  });
}
