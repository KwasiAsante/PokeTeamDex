// The ribbon picker's catalog (#490), from the bundled `shared/ribbons.json`.
// A ribbon's id is its name in the sprite service's `ribbon` misc category, so
// its image is the backend's /misc/ribbon entry `ribbon/<id>` (#425). Names
// come from PokeSprite's misc.json (plus the sprite service's misc_extra.json
// for the newer ribbons), checked against PKHeX's ribbon tables. Edit the
// JSON, not this file, to change the list.

import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:poke_team_dex/database/ribbon_id_migration.dart';

class RibbonInfo {
  final String id;
  final String name;
  // Earliest generation this ribbon could be obtained.
  final int minGen;

  const RibbonInfo(this.id, this.name, this.minGen);

  /// The `/misc/ribbon` entry key, e.g. `ribbon/champion-ribbon`.
  String get miscKey => 'ribbon/$id';
}

class RibbonCategory {
  final String name;
  final List<RibbonInfo> ribbons;
  const RibbonCategory({required this.name, required this.ribbons});
}

class RibbonCatalog {
  static const asset = 'shared/ribbons.json';

  static RibbonCatalog? _instance;
  static RibbonCatalog get instance => _instance!;

  final List<RibbonCategory> categories;

  /// id → ribbon.
  final Map<String, RibbonInfo> byId;

  /// IDs stored before #490 → today's (`cool-great` → `cool-ribbon-super-hoenn`).
  final Map<String, String> legacyIds;

  /// Stored IDs of ribbons that don't exist (`bt-normal`), with the name they
  /// were shown under. Dropped wherever a ribbon list is read (#491).
  final Map<String, String> retiredIds;

  RibbonCatalog._(this.categories, this.legacyIds, this.retiredIds)
      : byId = {
          for (final c in categories)
            for (final r in c.ribbons) r.id: r,
        };

  factory RibbonCatalog.fromJson(Map<String, dynamic> j) => RibbonCatalog._(
        [
          for (final c in (j['categories'] as List).cast<Map<String, dynamic>>())
            RibbonCategory(name: c['name'] as String, ribbons: [
              for (final r in (c['ribbons'] as List).cast<Map<String, dynamic>>())
                RibbonInfo(r['id'] as String, r['name'] as String, r['gen'] as int),
            ]),
        ],
        (j['legacyIds'] as Map<String, dynamic>).cast<String, String>(),
        (j['retiredIds'] as Map<String, dynamic>).cast<String, String>(),
      );

  /// Loads [asset]. Called by `PokemonDataRegistry.initialize()`.
  static Future<void> initialize() async {
    final raw = await rootBundle.loadString(asset);
    _instance = RibbonCatalog.fromJson(jsonDecode(raw) as Map<String, dynamic>);
  }

  /// Today's id for a stored one: a legacy id is mapped, anything else
  /// (a current id, a retired or unknown one) is returned as it is.
  String canonicalId(String id) => legacyIds[id] ?? id;

  /// A stored ribbon list with today's IDs: legacy IDs mapped, retired ones
  /// and duplicates dropped, other IDs kept (#491).
  List<String> normalize(Iterable<String> ids) =>
      normalizeRibbonIds(ids, legacy: legacyIds, retired: retiredIds.keys.toSet());

  /// [normalize] for a stored JSON list, as sync pulls it. Unchanged when the
  /// catalog isn't loaded (some tests) or the text isn't a list of IDs.
  static String? normalizeStored(String? json) {
    final c = _instance;
    if (c == null) return json;
    return normalizeRibbonJson(json,
        legacy: c.legacyIds, retired: c.retiredIds.keys.toSet());
  }

  /// The ribbon a stored id names, legacy ids included; null for a retired
  /// or unknown one.
  RibbonInfo? lookup(String id) => byId[canonicalId(id)];

  /// The name to show for a stored id: the ribbon's, a retired ribbon's old
  /// name, else the id itself.
  String displayName(String id) => lookup(id)?.name ?? retiredIds[id] ?? id;
}
