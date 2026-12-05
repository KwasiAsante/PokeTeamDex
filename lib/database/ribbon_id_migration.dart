// Schema 14 (#491): ribbon IDs stored before #490 → today's, retired ones
// dropped, in team_slots.ribbons and pokemon_instances.inherited_ribbons.
// The maps are a frozen copy of shared/ribbons.json's legacyIds / retiredIds
// (test/unit/ribbon_id_migration_test.dart checks they match); the backend's
// Alembic 0012 does the same to its copy, so nothing needs to re-sync.

import 'dart:convert';

import 'package:drift/drift.dart';

const Map<String, String> kLegacyRibbonIdsV14 = {
  'champion': 'champion-ribbon',
  'sinnoh-champ': 'sinnoh-champion-ribbon',
  'kalos-champ': 'kalos-champion-ribbon',
  'alola-champ': 'alola-champion-ribbon',
  'galar-champ': 'galar-champion-ribbon',
  'regional-champ': 'regional-champion-ribbon',
  'national-champ': 'national-champion-ribbon',
  'world-champ': 'world-champion-ribbon',
  'battle-champ': 'battle-champion-ribbon',
  'bf-ability': 'ability-ribbon',
  'bf-great-ability': 'great-ability-ribbon',
  'bf-double': 'double-ability-ribbon',
  'bf-multi': 'multi-ability-ribbon',
  'bf-pair': 'pair-ability-ribbon',
  'bf-world': 'world-ability-ribbon',
  'btree-normal': 'battle-tree-great-ribbon',
  'btree-master': 'battle-tree-master-ribbon',
  'legend': 'legend-ribbon',
  'contest-memory': 'contest-memory-ribbon',
  'effort': 'effort-ribbon',
  'best-friend': 'best-friends-ribbon',
  'footprint': 'footprint-ribbon',
  'alert': 'alert-ribbon',
  'shock': 'shock-ribbon',
  'downcast': 'downcast-ribbon',
  'careless': 'careless-ribbon',
  'relax': 'relax-ribbon',
  'snooze': 'snooze-ribbon',
  'smile': 'smile-ribbon',
  'royal': 'royal-ribbon',
  'gorgeous': 'gorgeous-ribbon',
  'gorgeous-royal': 'gorgeous-royal-ribbon',
  'classic': 'classic-ribbon',
  'premier': 'premier-ribbon',
  'birthday': 'birthday-ribbon',
  'special': 'special-ribbon',
  'souvenir': 'souvenir-ribbon',
  'wishing': 'wishing-ribbon',
  'country': 'country-ribbon',
  'national': 'national-ribbon',
  'earth': 'earth-ribbon',
  'world': 'world-ribbon',
  'event': 'event-ribbon',
  'twinkling-star': 'twinkling-star-ribbon',
  'master-rank': 'master-rank-ribbon',
  'cool-normal': 'cool-ribbon-hoenn',
  'cool-great': 'cool-ribbon-super-hoenn',
  'cool-ultra': 'cool-ribbon-hyper-hoenn',
  'cool-master': 'cool-ribbon-master-hoenn',
  'beautiful-normal': 'beauty-ribbon-hoenn',
  'beautiful-great': 'beauty-ribbon-super-hoenn',
  'beautiful-ultra': 'beauty-ribbon-hyper-hoenn',
  'beautiful-master': 'beauty-ribbon-master-hoenn',
  'cute-normal': 'cute-ribbon-hoenn',
  'cute-great': 'cute-ribbon-super-hoenn',
  'cute-ultra': 'cute-ribbon-hyper-hoenn',
  'cute-master': 'cute-ribbon-master-hoenn',
  'clever-normal': 'smart-ribbon-hoenn',
  'clever-great': 'smart-ribbon-super-hoenn',
  'clever-ultra': 'smart-ribbon-hyper-hoenn',
  'clever-master': 'smart-ribbon-master-hoenn',
  'tough-normal': 'tough-ribbon-hoenn',
  'tough-great': 'tough-ribbon-super-hoenn',
  'tough-ultra': 'tough-ribbon-hyper-hoenn',
  'tough-master': 'tough-ribbon-master-hoenn',
};

const Set<String> kRetiredRibbonIdsV14 = {
  'bt-normal',
  'bt-great',
  'bt-ultra',
  'bt-master',
  'btree-super',
  'festival',
  'once-in-day',
  'count-50',
  'count-100',
  'count-1000',
  'count-2000',
  'count-5000',
  'count-10000',
  'count-25000',
  'count-50000',
  'count-75000',
  'count-100000',
};

/// Map legacy IDs, drop retired ones and duplicates; order kept. Other IDs
/// (today's, or unknown ones) are kept as they are.
List<String> normalizeRibbonIds(
  Iterable<String> ids, {
  required Map<String, String> legacy,
  required Set<String> retired,
}) {
  final out = <String>[];
  for (final id in ids) {
    if (retired.contains(id)) continue;
    final mapped = legacy[id] ?? id;
    if (!out.contains(mapped)) out.add(mapped);
  }
  return out;
}

/// A stored ribbon list (JSON text) with today's IDs. Null, text that isn't
/// a JSON list of strings, and a list that needs no change come back as
/// they are. An emptied list is `[]`.
String? normalizeRibbonJson(
  String? value, {
  required Map<String, String> legacy,
  required Set<String> retired,
}) {
  if (value == null) return null;
  final Object? decoded;
  try {
    decoded = jsonDecode(value);
  } on FormatException {
    return value;
  }
  if (decoded is! List || decoded.any((e) => e is! String)) return value;
  final ids = decoded.cast<String>();
  final fixed = normalizeRibbonIds(ids, legacy: legacy, retired: retired);
  if (fixed.length == ids.length &&
      Iterable<int>.generate(ids.length).every((i) => fixed[i] == ids[i])) {
    return value;
  }
  return jsonEncode(fixed);
}

/// The schema 14 step: rewrites every stored ribbon list that changes.
Future<void> migrateRibbonIdsV14(DatabaseConnectionUser db) async {
  for (final (table, column) in const [
    ('team_slots', 'ribbons'),
    ('pokemon_instances', 'inherited_ribbons'),
  ]) {
    final rows = await db
        .customSelect('SELECT id, $column AS v FROM $table WHERE $column IS NOT NULL')
        .get();
    for (final row in rows) {
      final value = row.read<String>('v');
      final fixed = normalizeRibbonJson(value,
          legacy: kLegacyRibbonIdsV14, retired: kRetiredRibbonIdsV14);
      if (fixed != value) {
        await db.customUpdate(
          'UPDATE $table SET $column = ? WHERE id = ?',
          variables: [Variable<String>(fixed), Variable<int>(row.read<int>('id'))],
        );
      }
    }
  }
}
