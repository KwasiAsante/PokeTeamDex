import 'dart:convert';

import 'package:drift/drift.dart';

/// Stores a `List<int>` as a JSON array in a TEXT column (e.g. `tag_ids`).
/// Unreadable or non-integer content reads back as an empty list.
class IntListConverter extends TypeConverter<List<int>, String> {
  const IntListConverter();

  @override
  List<int> fromSql(String fromDb) {
    try {
      final decoded = jsonDecode(fromDb);
      if (decoded is! List) return const [];
      return [for (final v in decoded) if (v is int) v];
    } on FormatException {
      return const [];
    }
  }

  @override
  String toSql(List<int> value) => jsonEncode(value);
}
