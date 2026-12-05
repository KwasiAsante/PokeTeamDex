import 'package:drift/drift.dart';

/// Max tag name length; matches the backend's `tags.name` column (#462).
const kTagNameMaxLength = 50;

/// User-defined labels for teams and folders (#433). Teams and folders hold
/// their tags as a JSON list of local tag ids (`tag_ids`).
class Tags extends Table {
  IntColumn get id => integer().autoIncrement()();
  TextColumn get name => text()(); // unique per user, ignoring case
  TextColumn get remoteId => text().nullable()();
  IntColumn get color => integer().nullable()(); // ARGB; null = theme default
  IntColumn get sortOrder =>
      integer().withDefault(const Constant(0))(); // order in the tag manager
  DateTimeColumn get createdAt =>
      dateTime().withDefault(currentDateAndTime)();
  DateTimeColumn get updatedAt =>
      dateTime().withDefault(currentDateAndTime)();
}
