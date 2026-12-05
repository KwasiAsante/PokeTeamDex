import 'package:drift/drift.dart';
import 'package:poke_team_dex/database/tables/int_list_converter.dart';

class TeamFolders extends Table {
  IntColumn get id => integer().autoIncrement()();
  TextColumn get name => text()();
  TextColumn get remoteId => text().nullable()();
  IntColumn get sortOrder =>
      integer().withDefault(const Constant(0))(); // display order among folders
  /// Local tag ids (#433), JSON list. Translated to/from remote ids by sync.
  TextColumn get tagIds => text()
      .withDefault(const Constant('[]'))
      .map(const IntListConverter())();
  BoolColumn get isDeleted =>
      boolean().withDefault(const Constant(false))();
  TextColumn get syncStatus =>
      text().withDefault(const Constant('synced'))(); // 'synced'|'pending'|'error'
  DateTimeColumn get createdAt =>
      dateTime().withDefault(currentDateAndTime)();
  DateTimeColumn get updatedAt =>
      dateTime().withDefault(currentDateAndTime)();
}
