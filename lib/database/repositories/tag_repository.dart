import 'dart:convert';

import 'package:drift/drift.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/database/repositories/sync_queue_repository.dart';
import 'package:poke_team_dex/database/tables/tags_table.dart';

/// Tags (#433) and their assignment to teams and folders. Every user-driven
/// change writes the local DB and queues the matching sync op.
///
/// Teams and folders store **local** tag ids; `SyncService` translates them
/// to remote ids on push and back on pull.
class TagRepository {
  TagRepository(this._db, this._syncQueue);
  final AppDatabase _db;
  final SyncQueueRepository _syncQueue;

  // ── Reads ──────────────────────────────────────────────────────────────────

  SimpleSelectStatement<$TagsTable, Tag> _ordered() => _db.select(_db.tags)
    ..orderBy([
      (t) => OrderingTerm.asc(t.sortOrder),
      (t) => OrderingTerm.asc(t.id),
    ]);

  /// All tags in tag-manager order.
  Stream<List<Tag>> watchAll() => _ordered().watch();

  Future<List<Tag>> getAll() => _ordered().get();

  Future<Tag?> getByIdOrNull(int id) =>
      (_db.select(_db.tags)..where((t) => t.id.equals(id))).getSingleOrNull();

  Future<Tag?> getByRemoteId(String remoteId) =>
      (_db.select(_db.tags)..where((t) => t.remoteId.equals(remoteId)))
          .getSingleOrNull();

  /// Tags that haven't reached the server yet.
  Future<List<Tag>> getUnsynced() =>
      (_db.select(_db.tags)..where((t) => t.remoteId.isNull())).get();

  /// The tag named [name] ignoring case and surrounding spaces, if any.
  Future<Tag?> findByName(String name, {int? excludeId}) async {
    final key = name.trim().toLowerCase();
    for (final tag in await getAll()) {
      if (tag.id != excludeId && tag.name.toLowerCase() == key) return tag;
    }
    return null;
  }

  /// Trims [name] and checks its length; throws [ArgumentError] if it's
  /// empty or longer than [kTagNameMaxLength].
  static String validName(String name) {
    final trimmed = name.trim();
    if (trimmed.isEmpty || trimmed.length > kTagNameMaxLength) {
      throw ArgumentError.value(
        name,
        'name',
        'must be 1-$kTagNameMaxLength characters',
      );
    }
    return trimmed;
  }

  // ── Tag changes ────────────────────────────────────────────────────────────

  /// Creates a tag and returns its id. If a tag with the same name (ignoring
  /// case) exists, returns that tag's id instead, as the server does.
  Future<int> create(String name, {int? color}) async {
    final trimmed = validName(name);
    final existing = await findByName(trimmed);
    if (existing != null) return existing.id;

    final tags = await getAll();
    final sortOrder = tags.isEmpty
        ? 0
        : tags.map((t) => t.sortOrder).reduce((a, b) => a > b ? a : b) + 1;
    final now = DateTime.now();
    final id = await _db.into(_db.tags).insert(TagsCompanion(
          name: Value(trimmed),
          color: Value(color),
          sortOrder: Value(sortOrder),
          createdAt: Value(now),
          updatedAt: Value(now),
        ));
    await _enqueue('tag', 'create', id, {'name': trimmed, 'color': color});
    return id;
  }

  /// Renames tag [id]. Returns false (and changes nothing) if another tag
  /// already has the name, ignoring case.
  Future<bool> rename(int id, String name) async {
    final trimmed = validName(name);
    if (await findByName(trimmed, excludeId: id) != null) return false;
    await _write(id, TagsCompanion(name: Value(trimmed)));
    await _enqueue('tag', 'update', id, {'name': trimmed});
    return true;
  }

  /// Sets tag [id]'s ARGB colour; null means the theme default.
  Future<void> setColor(int id, int? color) async {
    await _write(id, TagsCompanion(color: Value(color)));
    await _enqueue('tag', 'update', id, {'color': color});
  }

  /// Gives the tags in [orderedIds] sort orders 0, 1, 2… and syncs the ones
  /// that moved.
  Future<void> reorder(List<int> orderedIds) async {
    final current = {for (final t in await getAll()) t.id: t.sortOrder};
    for (var i = 0; i < orderedIds.length; i++) {
      final id = orderedIds[i];
      if (!current.containsKey(id) || current[id] == i) continue;
      await _write(id, TagsCompanion(sortOrder: Value(i)));
      await _enqueue('tag', 'update', id, {'sort_order': i});
    }
  }

  /// Deletes tag [id] and removes it from every team and folder.
  ///
  /// No team/folder ops are queued for the removal: the server strips the tag
  /// from its rows itself when it gets the delete (#462), and a tag that never
  /// reached the server is on no server row.
  Future<void> delete(int id) async {
    final tag = await getByIdOrNull(id);
    if (tag == null) return;

    // Cancel this tag's pending create/update ops so a retry can't recreate
    // or rename it on the server after the delete.
    for (final op in await _syncQueue.getPending()) {
      if (op.entityType == 'tag' && op.entityId == id) {
        await _syncQueue.delete(op.id);
      }
    }

    await _db.transaction(() async {
      await _replaceTagId(id, null);
      await (_db.delete(_db.tags)..where((t) => t.id.equals(id))).go();
    });
    await _enqueue('tag', 'delete', id, {'remote_id': tag.remoteId});
  }

  // ── Assignment ─────────────────────────────────────────────────────────────

  /// Replaces team [teamId]'s tags with [tagIds] (local ids, in order).
  Future<void> setTeamTags(int teamId, List<int> tagIds) async {
    final ids = _dedupe(tagIds);
    await (_db.update(_db.teams)..where((t) => t.id.equals(teamId)))
        .write(TeamsCompanion(
      tagIds: Value(ids),
      updatedAt: Value(DateTime.now()),
    ));
    await _enqueue('team', 'update', teamId, {'tag_ids': ids});
  }

  /// Replaces folder [folderId]'s tags with [tagIds] (local ids, in order).
  Future<void> setFolderTags(int folderId, List<int> tagIds) async {
    final ids = _dedupe(tagIds);
    await (_db.update(_db.teamFolders)..where((f) => f.id.equals(folderId)))
        .write(TeamFoldersCompanion(
      tagIds: Value(ids),
      updatedAt: Value(DateTime.now()),
    ));
    await _enqueue('team_folder', 'update', folderId, {'tag_ids': ids});
  }

  // ── Sync helpers (no ops queued) ───────────────────────────────────────────

  /// Swaps tag id [from] for [to] in every team's and folder's tags, or
  /// removes it when [to] is null. Doesn't touch `updatedAt`. Used by local
  /// delete and by sync when a remote delete or a duplicate tag is merged.
  Future<void> replaceTagIdEverywhere(int from, int? to) =>
      _db.transaction(() => _replaceTagId(from, to));

  Future<void> _replaceTagId(int from, int? to) async {
    List<int> swap(List<int> ids) =>
        _dedupe([for (final id in ids) if (id == from) ?to else id]);

    for (final team in await _db.select(_db.teams).get()) {
      if (!team.tagIds.contains(from)) continue;
      await (_db.update(_db.teams)..where((t) => t.id.equals(team.id)))
          .write(TeamsCompanion(tagIds: Value(swap(team.tagIds))));
    }
    for (final folder in await _db.select(_db.teamFolders).get()) {
      if (!folder.tagIds.contains(from)) continue;
      await (_db.update(_db.teamFolders)..where((f) => f.id.equals(folder.id)))
          .write(TeamFoldersCompanion(tagIds: Value(swap(folder.tagIds))));
    }
  }

  // ── Internals ──────────────────────────────────────────────────────────────

  static List<int> _dedupe(List<int> ids) {
    final seen = <int>{};
    return [for (final id in ids) if (seen.add(id)) id];
  }

  Future<void> _write(int id, TagsCompanion changes) =>
      (_db.update(_db.tags)..where((t) => t.id.equals(id)))
          .write(changes.copyWith(updatedAt: Value(DateTime.now())));

  Future<void> _enqueue(
    String entityType,
    String operation,
    int entityId,
    Map<String, dynamic> payload,
  ) =>
      _syncQueue.enqueue(PendingSyncOpsCompanion(
        operation: Value(operation),
        entityType: Value(entityType),
        entityId: Value(entityId),
        payload: Value(jsonEncode(payload)),
        createdAt: Value(DateTime.now()),
      ));
}
