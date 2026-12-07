String _titleCase(String slug) => slug
    .split('-')
    .map((p) => p.isEmpty ? '' : '${p[0].toUpperCase()}${p.substring(1)}')
    .join(' ');

class BackendMoveEntry {
  final int? pokeApiId;
  final String name;
  final String displayName;
  final int gen;
  final String type;
  final String damageClass;
  final int? power;
  final int? accuracy;
  final int? pp;
  final int priority;
  final bool isZMove;
  final bool isMaxMove;
  final String? zMoveBase;
  final Map<String, int> flags;
  final Map<String, dynamic>? secondary;
  final String? contestType;
  final String? target;
  final String? effectShort;
  final String? effect;

  /// The TM/HM/TR that teaches it, per game, in release order (#522).
  final List<BackendMoveMachine> machines;

  const BackendMoveEntry({
    this.pokeApiId,
    required this.name,
    required this.displayName,
    required this.gen,
    required this.type,
    required this.damageClass,
    this.power,
    this.accuracy,
    this.pp,
    this.priority = 0,
    this.isZMove = false,
    this.isMaxMove = false,
    this.zMoveBase,
    this.flags = const {},
    this.secondary,
    this.contestType,
    this.target,
    this.effectShort,
    this.effect,
    this.machines = const [],
  });

  factory BackendMoveEntry.fromJson(Map<String, dynamic> json) {
    final secondaryData = json['secondary'];
    return BackendMoveEntry(
      pokeApiId: (json['id'] as num?)?.toInt(),
      name: json['name'] as String,
      displayName: json['display_name'] as String? ?? _titleCase(json['name'] as String),
      gen: (json['gen'] as num?)?.toInt() ?? 0,
      type: (json['type'] as String? ?? '').toLowerCase(),
      damageClass: (json['damage_class'] as String? ?? '').toLowerCase(),
      power: (json['power'] as num?)?.toInt(),
      accuracy: (json['accuracy'] as num?)?.toInt(),
      pp: (json['pp'] as num?)?.toInt(),
      priority: (json['priority'] as num?)?.toInt() ?? 0,
      isZMove: json['is_z_move'] as bool? ?? false,
      isMaxMove: json['is_max_move'] as bool? ?? false,
      zMoveBase: json['z_move_base'] as String?,
      flags: (json['flags'] != null
              ? Map<String, dynamic>.from(json['flags'] as Map)
              : {})
          .map((k, v) => MapEntry(k, (v as num).toInt())),
      secondary: secondaryData != null
          ? Map<String, dynamic>.from(secondaryData as Map)
          : null,
      contestType: json['contest_type'] as String?,
      target: json['target'] as String?,
      effectShort: json['effect_short'] as String?,
      effect: json['effect'] as String?,
      machines: _list(json['machines'], BackendMoveMachine.fromJson),
    );
  }

  Map<String, dynamic> toJson() => {
        'id': pokeApiId,
        'name': name,
        'display_name': displayName,
        'gen': gen,
        'type': type,
        'damage_class': damageClass,
        'power': power,
        'accuracy': accuracy,
        'pp': pp,
        'priority': priority,
        'is_z_move': isZMove,
        'is_max_move': isMaxMove,
        'z_move_base': zMoveBase,
        'flags': flags,
        'secondary': secondary,
        'contest_type': contestType,
        'target': target,
        'effect_short': effectShort,
        'effect': effect,
        'machines': machines.map((m) => m.toJson()).toList(),
      };
}

List<T> _list<T>(Object? raw, T Function(Map<String, dynamic>) parse) =>
    raw is List
        ? raw.map((e) => parse(Map<String, dynamic>.from(e as Map))).toList()
        : const [];

/// One game's machine that teaches a move (`MoveEntry.machines`, #522).
class BackendMoveMachine {
  final String versionGroup;
  final int? gen;

  /// The item, e.g. `tm02`.
  final String item;

  /// Its label, e.g. `TM02`.
  final String label;

  const BackendMoveMachine({
    required this.versionGroup,
    this.gen,
    required this.item,
    required this.label,
  });

  factory BackendMoveMachine.fromJson(Map<String, dynamic> json) =>
      BackendMoveMachine(
        versionGroup: json['version_group'] as String,
        gen: (json['gen'] as num?)?.toInt(),
        item: json['item'] as String,
        label: json['label'] as String? ?? (json['item'] as String).toUpperCase(),
      );

  Map<String, dynamic> toJson() => {
        'version_group': versionGroup,
        'gen': gen,
        'item': item,
        'label': label,
      };
}

/// One game's machine of a TM/HM/TR item (`ItemEntry.machines`, #522): the
/// move it teaches there, the move's type at the time, and that game's disc
/// from the sprite service (#524; null when it has none or is down).
class BackendItemMachine {
  final String versionGroup;
  final int? gen;
  final String label;
  final String move;
  final String type;
  final String? sprite;

  const BackendItemMachine({
    required this.versionGroup,
    this.gen,
    required this.label,
    required this.move,
    required this.type,
    this.sprite,
  });

  factory BackendItemMachine.fromJson(Map<String, dynamic> json) =>
      BackendItemMachine(
        versionGroup: json['version_group'] as String,
        gen: (json['gen'] as num?)?.toInt(),
        label: json['label'] as String? ?? '',
        move: json['move'] as String,
        type: (json['type'] as String? ?? 'unknown').toLowerCase(),
        sprite: json['sprite'] as String?,
      );

  Map<String, dynamic> toJson() => {
        'version_group': versionGroup,
        'gen': gen,
        'label': label,
        'move': move,
        'type': type,
        'sprite': sprite,
      };
}

class BackendItemEntry {
  final int? pokeApiId;
  final String name;
  final String displayName;
  final int gen;
  final String? category;
  final String? sprite;
  final int? flingPower;
  final bool isMegaStone;
  final Map<String, String>? megaSpecies;
  final bool isZCrystal;
  final bool isBerry;
  final bool isPlate;
  final bool isMemory;
  final bool isBattleRelevant;
  final String? effectShort;
  final String? effect;

  /// `tm`, `hm` or `tr` for a machine item, else null (#522).
  final String? machineKind;

  /// A machine item's move per game, in release order; [] otherwise.
  final List<BackendItemMachine> machines;

  /// The newest game's machine (the item's default, e.g. TM02 → Legends Z-A
  /// Dragon Claw); null for a non-machine item.
  BackendItemMachine? get defaultMachine =>
      machines.isEmpty ? null : machines.last;

  const BackendItemEntry({
    this.pokeApiId,
    required this.name,
    required this.displayName,
    required this.gen,
    this.category,
    this.sprite,
    this.flingPower,
    this.isMegaStone = false,
    this.megaSpecies,
    this.isZCrystal = false,
    this.isBerry = false,
    this.isPlate = false,
    this.isMemory = false,
    this.isBattleRelevant = false,
    this.effectShort,
    this.effect,
    this.machineKind,
    this.machines = const [],
  });

  factory BackendItemEntry.fromJson(Map<String, dynamic> json) =>
      BackendItemEntry(
        pokeApiId: (json['id'] as num?)?.toInt(),
        name: json['name'] as String,
        displayName: json['display_name'] as String? ?? _titleCase(json['name'] as String),
        gen: (json['gen'] as num?)?.toInt() ?? 0,
        category: json['category'] as String?,
        sprite: json['sprite'] as String?,
        flingPower: (json['fling_power'] as num?)?.toInt(),
        isMegaStone: json['is_mega_stone'] as bool? ?? false,
        megaSpecies: (json['mega_species'] as Map<String, dynamic>?)
            ?.map((k, v) => MapEntry(k, v as String)),
        isZCrystal: json['is_z_crystal'] as bool? ?? false,
        isBerry: json['is_berry'] as bool? ?? false,
        isPlate: json['is_plate'] as bool? ?? false,
        isMemory: json['is_memory'] as bool? ?? false,
        isBattleRelevant: json['is_battle_relevant'] as bool? ?? false,
        effectShort: json['effect_short'] as String?,
        effect: json['effect'] as String?,
        machineKind: json['machine_kind'] as String?,
        machines: _list(json['machines'], BackendItemMachine.fromJson),
      );

  Map<String, dynamic> toJson() => {
        'id': pokeApiId,
        'name': name,
        'display_name': displayName,
        'gen': gen,
        'category': category,
        'sprite': sprite,
        'fling_power': flingPower,
        'is_mega_stone': isMegaStone,
        'mega_species': megaSpecies,
        'is_z_crystal': isZCrystal,
        'is_berry': isBerry,
        'is_plate': isPlate,
        'is_memory': isMemory,
        'is_battle_relevant': isBattleRelevant,
        'effect_short': effectShort,
        'effect': effect,
        'machine_kind': machineKind,
        'machines': machines.map((m) => m.toJson()).toList(),
      };

  String get categoryLabel => category != null ? _titleCase(category!) : '';
}

class BackendAbilityEntry {
  final int? pokeApiId;
  final String name;
  final String displayName;
  final int gen;
  final String? effectShort;
  final String? effect;
  final int? slot;
  final bool isHidden;

  const BackendAbilityEntry({
    this.pokeApiId,
    required this.name,
    required this.displayName,
    required this.gen,
    this.effectShort,
    this.effect,
    this.slot,
    this.isHidden = false,
  });

  factory BackendAbilityEntry.fromJson(Map<String, dynamic> json) =>
      BackendAbilityEntry(
        pokeApiId: (json['id'] as num?)?.toInt(),
        name: json['name'] as String,
        displayName: json['display_name'] as String? ?? _titleCase(json['name'] as String),
        gen: (json['gen'] as num?)?.toInt() ?? 0,
        effectShort: json['effect_short'] as String?,
        effect: json['effect'] as String?,
        slot: (json['slot'] as num?)?.toInt(),
        isHidden: json['is_hidden'] as bool? ?? false,
      );

  Map<String, dynamic> toJson() => {
        'id': pokeApiId,
        'name': name,
        'display_name': displayName,
        'gen': gen,
        'effect_short': effectShort,
        'effect': effect,
        'slot': slot,
        'is_hidden': isHidden,
      };

  static const _kGenLabels = <int, String>{
    1: 'Gen I', 2: 'Gen II', 3: 'Gen III', 4: 'Gen IV', 5: 'Gen V',
    6: 'Gen VI', 7: 'Gen VII', 8: 'Gen VIII', 9: 'Gen IX',
  };

  String get generationLabel => gen > 0 ? (_kGenLabels[gen] ?? '') : '';

  String? get shortEffect => effectShort;
  String? get longEffect => effect;
}

class PaginatedCatalogResponse<T> {
  final List<T> items;
  final int total;
  final int page;
  final int pageSize;
  final int totalPages;

  const PaginatedCatalogResponse({
    required this.items,
    required this.total,
    required this.page,
    required this.pageSize,
    required this.totalPages,
  });

  factory PaginatedCatalogResponse.fromJson(
    Map<String, dynamic> json,
    T Function(dynamic) fromItem,
  ) =>
      PaginatedCatalogResponse(
        items: (json['items'] as List<dynamic>).map(fromItem).toList(),
        total: (json['total'] as num).toInt(),
        page: (json['page'] as num).toInt(),
        pageSize: (json['page_size'] as num).toInt(),
        totalPages: (json['total_pages'] as num).toInt(),
      );
}

/// One entry of the backend's `/misc/{category}` (#424): a ribbon, mark, type
/// icon… with the sprite service's chosen image (`sprite`, admin pins
/// included) and every variant's image.
class BackendMiscEntry {
  /// `<category>/<name>`, e.g. `ribbon/champion-ribbon`.
  final String key;
  final String category;
  final String name;
  final String? description;
  final int? originGen;
  final String? sprite;
  final Map<String, String> variants;

  const BackendMiscEntry({
    required this.key,
    required this.category,
    required this.name,
    this.description,
    this.originGen,
    this.sprite,
    this.variants = const {},
  });

  factory BackendMiscEntry.fromJson(Map<String, dynamic> json) =>
      BackendMiscEntry(
        key: json['key'] as String,
        category: json['category'] as String,
        name: json['name'] as String,
        description: json['description'] as String?,
        originGen: (json['origin_gen'] as num?)?.toInt(),
        sprite: json['sprite'] as String?,
        variants: (json['variants'] as Map<String, dynamic>? ?? const {})
            .map((k, v) => MapEntry(k, v as String)),
      );

  Map<String, dynamic> toJson() => {
        'key': key,
        'category': category,
        'name': name,
        'description': description,
        'origin_gen': originGen,
        'sprite': sprite,
        'variants': variants,
      };
}

/// The backend's `/misc/{category}`: every entry of one category.
class BackendMiscCategory {
  final String category;
  final List<BackendMiscEntry> entries;

  const BackendMiscCategory({required this.category, required this.entries});

  /// Entry key → its chosen image, for the entries that have one.
  Map<String, String> get spritesByKey => {
        for (final e in entries)
          if (e.sprite != null) e.key: e.sprite!,
      };

  factory BackendMiscCategory.fromJson(Map<String, dynamic> json) =>
      BackendMiscCategory(
        category: json['category'] as String,
        entries: (json['entries'] as List<dynamic>)
            .map((e) => BackendMiscEntry.fromJson(
                Map<String, dynamic>.from(e as Map)))
            .toList(),
      );

  Map<String, dynamic> toJson() => {
        'category': category,
        'count': entries.length,
        'entries': entries.map((e) => e.toJson()).toList(),
      };
}
