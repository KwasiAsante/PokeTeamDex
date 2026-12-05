// Tags (#463): TagRepository with a real in-memory database, and SyncService
// push/pull of tags and team/folder tag_ids with only the network API mocked.

import 'dart:convert';

import 'package:drift/drift.dart' show Value;
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/database/repositories/meta_repository.dart';
import 'package:poke_team_dex/database/repositories/pokemon_instance_repository.dart';
import 'package:poke_team_dex/database/repositories/sync_queue_repository.dart';
import 'package:poke_team_dex/database/repositories/tag_repository.dart';
import 'package:poke_team_dex/database/repositories/team_folder_repository.dart';
import 'package:poke_team_dex/database/repositories/team_repository.dart';
import 'package:poke_team_dex/database/repositories/team_slot_repository.dart';
import 'package:poke_team_dex/services/api/team_sync_api.dart';
import 'package:poke_team_dex/services/sync/sync_providers.dart';
import 'package:poke_team_dex/services/sync/sync_service.dart';
import '../helpers/test_database.dart';

class MockTeamSyncApi extends Mock implements TeamSyncApi {}

class _FakeNotifier implements SyncNotifier {
  @override
  void setSyncing() {}
  @override
  void setSuccess() {}
  @override
  void setError(String m) {}
}

String _iso(DateTime dt) => dt.toUtc().toIso8601String();

Map<String, dynamic> _pull({
  List<Map<String, dynamic>> tags = const [],
  List<Map<String, dynamic>> folders = const [],
  List<Map<String, dynamic>> teams = const [],
}) =>
    {
      'tags': tags,
      'folders': folders,
      'teams': teams,
      'slots': <dynamic>[],
      'instances': <dynamic>[],
    };

Map<String, dynamic> _remoteTag(int id, String name,
        {int? color, int sortOrder = 0, bool deleted = false, DateTime? at}) =>
    {
      'id': id,
      'name': name,
      'color': color,
      'sort_order': sortOrder,
      'is_deleted': deleted,
      'updated_at': _iso(at ?? DateTime.utc(2030)),
    };

void main() {
  late AppDatabase db;
  late SyncQueueRepository queue;
  late TagRepository tags;
  late TeamRepository teams;
  late TeamFolderRepository folders;
  late MockTeamSyncApi api;

  /// Every batch sent by [SyncService], in order.
  late List<List<Map<String, dynamic>>> pushed;

  /// What the server answers to each push: entity type → client id → remote id.
  late Map<String, Map<int, int>> serverIds;

  setUpAll(() => registerFallbackValue(<Map<String, dynamic>>[]));

  setUp(() {
    db = openTestDatabase();
    queue = SyncQueueRepository(db);
    tags = TagRepository(db, queue);
    teams = TeamRepository(db);
    folders = TeamFolderRepository(db);
    api = MockTeamSyncApi();
    pushed = [];
    serverIds = {};
    when(() => api.pullSince(any())).thenAnswer((_) async => _pull());
    when(() => api.pushBatch(any())).thenAnswer((inv) async {
      final ops = (inv.positionalArguments.first as List)
          .cast<Map<String, dynamic>>();
      pushed.add(ops);
      final created = <Map<String, dynamic>>[];
      for (final op in ops) {
        final type = (op['type'] as String).replaceAll('_create', '');
        if (!(op['type'] as String).endsWith('_create')) continue;
        final local = op['client_local_id'] as int;
        final remote = serverIds[type]?[local] ?? 1000 + created.length;
        created.add({
          'entity_type': type,
          'client_local_id': local,
          'remote_id': remote,
        });
      }
      return {'created': created};
    });
  });

  tearDown(() => db.close());

  SyncService service() => SyncService(
        syncQueue: queue,
        folderRepo: folders,
        teamRepo: teams,
        slotRepo: TeamSlotRepository(db, queue),
        instanceRepo: PokemonInstanceRepository(db, queue),
        tagRepo: tags,
        metaRepo: MetaRepository(db),
        api: api,
        db: db,
        notifier: _FakeNotifier(),
      );

  Future<void> sync() => service().run(token: 't');

  /// A team as createTeam() makes it: row plus a queued create op.
  Future<int> newTeam(String name, {int? folderId}) async {
    final id = await teams.insert(TeamsCompanion(
      name: Value(name),
      folderId: Value(folderId),
    ));
    await queue.enqueue(PendingSyncOpsCompanion(
      operation: const Value('create'),
      entityType: const Value('team'),
      entityId: Value(id),
      payload: Value(jsonEncode({'name': name, 'folder_local_id': folderId})),
    ));
    return id;
  }

  Future<int> syncedTeam(String name, String remoteId) => teams.insert(
      TeamsCompanion(name: Value(name), remoteId: Value(remoteId)));

  Future<int> syncedTag(String name, String remoteId) =>
      db.into(db.tags).insert(
          TagsCompanion(name: Value(name), remoteId: Value(remoteId)));

  Map<String, dynamic> op(String type, [int batch = 0]) =>
      pushed[batch].singleWhere((o) => o['type'] == type);

  // ── Repository ──────────────────────────────────────────────────────────────

  group('TagRepository', () {
    test('create trims, reuses a name ignoring case, appends sort order',
        () async {
      final a = await tags.create('  VGC ');
      final b = await tags.create('Ladder', color: 0xFFCC0000);
      expect(await tags.create('vgc'), a);

      final all = await tags.getAll();
      expect(all.map((t) => (t.name, t.sortOrder, t.color)),
          [('VGC', 0, null), ('Ladder', 1, 0xFFCC0000)]);
      expect(all.last.id, b);
      final ops = await queue.getPending();
      expect(ops.map((o) => '${o.entityType}:${o.operation}'),
          ['tag:create', 'tag:create']);
    });

    test('create rejects empty and too-long names', () async {
      expect(() => tags.create('   '), throwsArgumentError);
      expect(() => tags.create('x' * 51), throwsArgumentError);
      expect(await tags.create('x' * 50), isPositive);
    });

    test('rename refuses another tag\'s name but allows a case change',
        () async {
      final a = await tags.create('A');
      await tags.create('B');
      expect(await tags.rename(a, 'b'), isFalse);
      expect((await tags.getByIdOrNull(a))!.name, 'A');
      expect(await tags.rename(a, 'a'), isTrue);
      expect((await tags.getByIdOrNull(a))!.name, 'a');
    });

    test('reorder queues ops only for tags that moved', () async {
      final a = await tags.create('A');
      final b = await tags.create('B');
      final c = await tags.create('C');
      await queue.clearAll();

      await tags.reorder([b, a, c]);
      expect((await tags.getAll()).map((t) => t.id), [b, a, c]);
      final ops = await queue.getPending();
      expect(ops.map((o) => o.entityId), unorderedEquals([a, b]));
    });

    test('setTeamTags dedupes, stores local ids and queues a team update',
        () async {
      final team = await syncedTeam('T', '1');
      final a = await tags.create('A');
      final b = await tags.create('B');
      await tags.setTeamTags(team, [b, a, b]);

      expect((await teams.getById(team)).tagIds, [b, a]);
      final last = (await queue.getPending()).last;
      expect((last.entityType, last.operation, last.entityId),
          ('team', 'update', team));
    });

    test('delete strips the tag everywhere and cancels its pending ops',
        () async {
      final keep = await tags.create('Keep');
      final drop = await tags.create('Drop');
      final team = await syncedTeam('T', '1');
      final folder = await folders.insert(
          const TeamFoldersCompanion(name: Value('F'), remoteId: Value('2')));
      await tags.setTeamTags(team, [drop, keep]);
      await tags.setFolderTags(folder, [drop]);

      await tags.delete(drop);

      expect(await tags.getByIdOrNull(drop), isNull);
      expect((await teams.getById(team)).tagIds, [keep]);
      expect((await folders.getById(folder)).tagIds, isEmpty);
      final tagOps = (await queue.getPending())
          .where((o) => o.entityType == 'tag' && o.entityId == drop);
      expect(tagOps.map((o) => o.operation), ['delete']);
    });

    test('a folder rename keeps its tags', () async {
      final a = await tags.create('A');
      final folder = await folders.insert(
          const TeamFoldersCompanion(name: Value('F')));
      await tags.setFolderTags(folder, [a]);

      // Same write renameFolder() makes.
      await folders.update(TeamFoldersCompanion(
        id: Value(folder),
        name: const Value('F2'),
        updatedAt: Value(DateTime.now()),
      ));
      expect((await folders.getById(folder)).tagIds, [a]);
    });
  });

  // ── Push ────────────────────────────────────────────────────────────────────

  group('push', () {
    test('a tag created and assigned in the same batch uses client ids',
        () async {
      final tag = await tags.create('VGC', color: 0xFF00FF00);
      final team = await newTeam('Rain');
      await tags.setTeamTags(team, [tag]);
      final folder = await folders.insert(
          const TeamFoldersCompanion(name: Value('F'), remoteId: Value('7')));
      await tags.setFolderTags(folder, [tag]);

      await sync();

      expect(pushed, hasLength(1));
      expect(op('tag_create'), {
        'type': 'tag_create',
        'client_local_id': tag,
        'name': 'VGC',
        'color': 0xFF00FF00,
        'sort_order': 0,
      });
      expect(op('team_create')['tag_client_local_ids'], [tag]);
      expect(op('team_create')['tag_ids'], isEmpty);
      final folderUpdate = op('folder_update');
      expect(folderUpdate['update_tag_ids'], isTrue);
      expect(folderUpdate['tag_client_local_ids'], [tag]);
      // The team's own update waits for its create, as before tags.
      expect(pushed.single.where((o) => o['type'] == 'team_update'), isEmpty);

      final remoteTag = int.parse((await tags.getByIdOrNull(tag))!.remoteId!);
      await sync();
      expect(op('team_update', 1)['tag_ids'], [remoteTag]);
      expect(await queue.getPending(), isEmpty);
    });

    test('a synced tag goes by remote id; a plain rename sends no tags',
        () async {
      final tag = await syncedTag('VGC', '42');
      final team = await syncedTeam('T', '5');
      await tags.setTeamTags(team, [tag]);
      await queue.enqueue(PendingSyncOpsCompanion(
        operation: const Value('update'),
        entityType: const Value('team'),
        entityId: Value(team),
        payload: Value(jsonEncode({'name': 'T2'})),
      ));

      await sync();

      final updates =
          pushed.single.where((o) => o['type'] == 'team_update').toList();
      expect(updates[0]['tag_ids'], [42]);
      expect(updates[0]['tag_client_local_ids'], isEmpty);
      expect(updates[1].containsKey('update_tag_ids'), isFalse);
    });

    test('an unsynced tag with no create op is healed and its team waits',
        () async {
      final tag = await tags.create('VGC');
      await queue.clearAll(); // the create was dropped (e.g. max attempts)
      final team = await syncedTeam('T', '5');
      await tags.setTeamTags(team, [tag]);

      await sync();
      // The team update waits; the healed create goes out next time.
      expect(pushed, isEmpty);
      final pending = await queue.getPending();
      expect(pending.map((o) => '${o.entityType}:${o.operation}'),
          unorderedEquals(['team:update', 'tag:create']));

      await sync();
      expect(op('tag_create')['client_local_id'], tag);
      expect(op('team_update')['tag_client_local_ids'], [tag]);
    });

    test('a tag deleted after being assigned is dropped from the op',
        () async {
      final keep = await syncedTag('Keep', '1');
      final drop = await syncedTag('Drop', '2');
      final team = await syncedTeam('T', '5');
      await tags.setTeamTags(team, [keep, drop]);
      await tags.delete(drop);

      await sync();

      expect(op('team_update')['tag_ids'], [1]);
      expect(op('tag_delete'), {'type': 'tag_delete', 'remote_id': 2});
    });

    test('tag update sends colour and order only when they changed',
        () async {
      final tag = await syncedTag('A', '9');
      await tags.rename(tag, 'Alpha');
      await tags.setColor(tag, null);
      await tags.reorder([tag]); // already at 0: no op

      await sync();

      final updates = pushed.single;
      expect(updates, [
        {'type': 'tag_update', 'remote_id': 9, 'name': 'Alpha'},
        {
          'type': 'tag_update',
          'remote_id': 9,
          'name': 'Alpha',
          'update_color': true,
          'color': null,
        },
      ]);
    });

    test('deleting a tag that never synced sends nothing', () async {
      final tag = await tags.create('Local');
      await tags.delete(tag);

      await sync();

      expect(pushed, isEmpty);
      expect(await queue.getPending(), isEmpty);
    });

    test('a create the server maps onto an already-pulled tag is folded in',
        () async {
      final pulled = await syncedTag('VGC', '42');
      final local = await db.into(db.tags).insert(
          const TagsCompanion(name: Value('vgc'))); // made before that pull
      await queue.enqueue(PendingSyncOpsCompanion(
        operation: const Value('create'),
        entityType: const Value('tag'),
        entityId: Value(local),
        payload: Value(jsonEncode({'name': 'vgc'})),
      ));
      final team = await syncedTeam('T', '5');
      await (db.update(db.teams)..where((t) => t.id.equals(team)))
          .write(TeamsCompanion(tagIds: Value([local, pulled])));
      serverIds['tag'] = {local: 42};

      await sync();

      expect((await tags.getAll()).map((t) => t.id), [pulled]);
      expect((await teams.getById(team)).tagIds, [pulled]);
    });
  });

  // ── Pull ────────────────────────────────────────────────────────────────────

  group('pull', () {
    test('tags are merged first and tag_ids map to local ids', () async {
      when(() => api.pullSince(any())).thenAnswer((_) async => _pull(
            tags: [
              _remoteTag(10, 'VGC', color: 0xFFFF0000),
              _remoteTag(11, 'Ladder', sortOrder: 1),
            ],
            folders: [
              {
                'id': 3,
                'name': 'F',
                'sort_order': 0,
                'tag_ids': [11],
                'is_deleted': false,
                'updated_at': _iso(DateTime.utc(2030)),
              },
            ],
            teams: [
              {
                'id': 4,
                'name': 'T',
                'tag_ids': [11, 10, 999], // 999: unknown, dropped
                'is_deleted': false,
                'updated_at': _iso(DateTime.utc(2030)),
              },
            ],
          ));

      await sync();

      final byRemote = {for (final t in await tags.getAll()) t.remoteId: t};
      expect(byRemote['10']!.color, 0xFFFF0000);
      final team = await teams.getByRemoteId('4');
      expect(team!.tagIds, [byRemote['11']!.id, byRemote['10']!.id]);
      final folder = await folders.getByRemoteId('3');
      expect(folder!.tagIds, [byRemote['11']!.id]);
    });

    test('a newer remote tag overwrites; an older one is ignored', () async {
      final tag = await db.into(db.tags).insert(TagsCompanion(
            name: const Value('Old'),
            remoteId: const Value('10'),
            updatedAt: Value(DateTime.utc(2025)),
          ));
      when(() => api.pullSince(any())).thenAnswer((_) async => _pull(
          tags: [_remoteTag(10, 'New', color: 5, at: DateTime.utc(2026))]));
      await sync();
      expect((await tags.getByIdOrNull(tag))!.name, 'New');

      when(() => api.pullSince(any())).thenAnswer((_) async => _pull(
          tags: [_remoteTag(10, 'Stale', at: DateTime.utc(2024))]));
      await sync();
      expect((await tags.getByIdOrNull(tag))!.name, 'New');
    });

    test('a remote delete removes the tag and strips it locally', () async {
      final keep = await syncedTag('Keep', '10');
      final drop = await syncedTag('Drop', '11');
      final team = await syncedTeam('T', '5');
      await (db.update(db.teams)..where((t) => t.id.equals(team)))
          .write(TeamsCompanion(tagIds: Value([drop, keep])));
      when(() => api.pullSince(any())).thenAnswer(
          (_) async => _pull(tags: [_remoteTag(11, 'Drop', deleted: true)]));

      await sync();

      expect(await tags.getByIdOrNull(drop), isNull);
      expect((await teams.getById(team)).tagIds, [keep]);
    });

    test('a pulled tag adopts a pending local tag with the same name',
        () async {
      final local = await db.into(db.tags).insert(
          const TagsCompanion(name: Value('VGC'))); // create can't push yet
      when(() => api.pushBatch(any())).thenThrow(Exception('offline'));
      when(() => api.pullSince(any()))
          .thenAnswer((_) async => _pull(tags: [_remoteTag(42, 'vgc')]));

      await sync();

      final all = await tags.getAll();
      expect(all.map((t) => (t.id, t.remoteId)), [(local, '42')]);
    });

    test('a server without tags leaves local tag ids alone', () async {
      final tag = await syncedTag('VGC', '10');
      final team = await teams.insert(TeamsCompanion(
        name: const Value('T'),
        remoteId: const Value('5'),
        tagIds: Value([tag]),
        updatedAt: Value(DateTime.utc(2025)),
      ));
      when(() => api.pullSince(any())).thenAnswer((_) async => {
            'folders': <dynamic>[],
            'teams': [
              {
                'id': 5,
                'name': 'Renamed',
                'is_deleted': false,
                'updated_at': _iso(DateTime.utc(2030)),
              },
            ],
            'slots': <dynamic>[],
            'instances': <dynamic>[],
          });

      await sync();

      final t = await teams.getById(team);
      expect(t.name, 'Renamed');
      expect(t.tagIds, [tag]);
    });
  });
}
