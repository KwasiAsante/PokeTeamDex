import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/database/database_providers.dart';

/// All tags in tag-manager order (#433).
final tagsProvider = StreamProvider<List<Tag>>((ref) {
  return ref.watch(tagRepositoryProvider).watchAll();
});

// ── Actions ───────────────────────────────────────────────────────────────────
// Thin wrappers over TagRepository, which writes the DB and queues sync ops.

/// Creates a tag, or returns the id of the existing tag with that name
/// (ignoring case). Throws [ArgumentError] for an empty or too-long name.
Future<int> createTag(WidgetRef ref, String name, {int? color}) =>
    ref.read(tagRepositoryProvider).create(name, color: color);

/// Returns false if another tag already has [name] (ignoring case).
Future<bool> renameTag(WidgetRef ref, int id, String name) =>
    ref.read(tagRepositoryProvider).rename(id, name);

Future<void> setTagColor(WidgetRef ref, int id, int? color) =>
    ref.read(tagRepositoryProvider).setColor(id, color);

Future<void> reorderTags(WidgetRef ref, List<int> orderedIds) =>
    ref.read(tagRepositoryProvider).reorder(orderedIds);

/// Deletes the tag and removes it from every team and folder.
Future<void> deleteTag(WidgetRef ref, int id) =>
    ref.read(tagRepositoryProvider).delete(id);

Future<void> setTeamTags(WidgetRef ref, int teamId, List<int> tagIds) =>
    ref.read(tagRepositoryProvider).setTeamTags(teamId, tagIds);

Future<void> setFolderTags(WidgetRef ref, int folderId, List<int> tagIds) =>
    ref.read(tagRepositoryProvider).setFolderTags(folderId, tagIds);
