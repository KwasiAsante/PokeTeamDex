// Schema v13 (#463): the upgrade from v12 adds the tags table and the
// tag_ids columns, keeps existing rows, and survives a dev build that already
// has them.

import 'dart:io';

import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:poke_team_dex/database/app_database.dart';

void main() {
  late Directory dir;
  late File file;

  setUp(() {
    dir = Directory.systemTemp.createTempSync('ptd_migration_');
    file = File('${dir.path}/app.sqlite');
  });

  tearDown(() => dir.deleteSync(recursive: true));

  /// Creates a v13 database with one team and folder, then rolls it back to
  /// v12's shape (unless [keepTagSchema], like a dev build ahead of v13).
  Future<void> makeV12({bool keepTagSchema = false}) async {
    final db = AppDatabase(NativeDatabase(file));
    final folder = await db
        .into(db.teamFolders)
        .insert(const TeamFoldersCompanion(name: Value('F')));
    await db.into(db.teams).insert(
        TeamsCompanion(name: const Value('T'), folderId: Value(folder)));
    if (!keepTagSchema) {
      await db.customStatement('DROP TABLE tags');
      await db.customStatement('ALTER TABLE teams DROP COLUMN tag_ids');
      await db.customStatement('ALTER TABLE team_folders DROP COLUMN tag_ids');
    }
    await db.customStatement('PRAGMA user_version = 12');
    await db.close();
  }

  Future<void> expectV13() async {
    final db = AppDatabase(NativeDatabase(file));
    addTearDown(db.close);
    final team = (await db.select(db.teams).get()).single;
    final folder = (await db.select(db.teamFolders).get()).single;
    expect(team.name, 'T');
    expect(team.tagIds, isEmpty);
    expect(folder.tagIds, isEmpty);

    final tag = await db.into(db.tags).insert(
        const TagsCompanion(name: Value('VGC'), color: Value(0xFFCC0000)));
    await (db.update(db.teams)..where((t) => t.id.equals(team.id)))
        .write(TeamsCompanion(tagIds: Value([tag])));
    expect((await db.select(db.teams).getSingle()).tagIds, [tag]);
    // ARGB colours above 2^31 round-trip.
    expect((await db.select(db.tags).getSingle()).color, 0xFFCC0000);
  }

  test('v12 → v13 adds tags and tag_ids, keeping rows', () async {
    await makeV12();
    await expectV13();
  });

  test('v12 → v13 tolerates a database that already has them', () async {
    await makeV12(keepTagSchema: true);
    await expectV13();
  });
}
