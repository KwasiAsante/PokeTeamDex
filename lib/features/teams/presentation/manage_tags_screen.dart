import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/database/tables/tags_table.dart';
import 'package:poke_team_dex/features/teams/presentation/tag_widgets.dart';
import 'package:poke_team_dex/features/teams/providers/tags_provider.dart';
import 'package:poke_team_dex/features/teams/providers/teams_provider.dart';
import 'package:poke_team_dex/shared/utils/snack_bar.dart';
import 'package:poke_team_dex/shared/widgets/async_value_states.dart';

/// Create, rename, recolour, reorder and delete tags (#464).
class ManageTagsScreen extends ConsumerWidget {
  const ManageTagsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final tagsAsync = ref.watch(tagsProvider);
    final teams = ref.watch(allTeamsProvider).asData?.value ?? const <Team>[];
    final folders =
        ref.watch(foldersProvider).asData?.value ?? const <TeamFolder>[];

    return Scaffold(
      appBar: AppBar(title: const Text('Manage tags')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => _create(context, ref),
        icon: const Icon(Icons.add),
        label: const Text('New tag'),
      ),
      body: tagsAsync.when(
        loading: () => const LoadingState(),
        error: (e, _) => ErrorState(error: e),
        data: (tags) {
          if (tags.isEmpty) {
            return const EmptyState(
              icon: Icons.sell_outlined,
              title: 'No tags yet',
              subtitle:
                  'Tags label teams and folders, and the team list can filter '
                  'and group by them.',
            );
          }
          return ReorderableListView.builder(
            padding: const EdgeInsets.only(bottom: 88),
            buildDefaultDragHandles: false,
            itemCount: tags.length,
            onReorderItem: (from, to) {
              final ids = [for (final t in tags) t.id];
              ids.insert(to, ids.removeAt(from));
              reorderTags(ref, ids);
            },
            itemBuilder: (context, i) {
              final tag = tags[i];
              final usage = _usage(tag.id, teams, folders);
              return ListTile(
                key: ValueKey(tag.id),
                leading: TagDot(color: tag.color, size: 16),
                title: Text(tag.name),
                subtitle: Text(usage.label),
                trailing: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    PopupMenuButton<String>(
                      onSelected: (v) => switch (v) {
                        'rename' => _rename(context, ref, tag),
                        'color' => _recolor(context, ref, tag),
                        'delete' => _delete(context, ref, tag, usage),
                        _ => null,
                      },
                      itemBuilder: (_) => const [
                        PopupMenuItem(value: 'rename', child: Text('Rename')),
                        PopupMenuItem(value: 'color', child: Text('Colour')),
                        PopupMenuDivider(),
                        PopupMenuItem(value: 'delete', child: Text('Delete')),
                      ],
                    ),
                    ReorderableDragStartListener(
                      index: i,
                      child: const Padding(
                        padding: EdgeInsets.symmetric(horizontal: 4),
                        child: Icon(Icons.drag_handle),
                      ),
                    ),
                  ],
                ),
                onTap: () => _rename(context, ref, tag),
              );
            },
          );
        },
      ),
    );
  }

  static _TagUsage _usage(int id, List<Team> teams, List<TeamFolder> folders) =>
      _TagUsage(
        teams: teams.where((t) => t.tagIds.contains(id)).length,
        folders: folders.where((f) => f.tagIds.contains(id)).length,
      );

  Future<void> _create(BuildContext context, WidgetRef ref) async {
    final name = await _nameDialog(context, title: 'New tag', action: 'Create');
    if (name == null) return;
    await createTag(ref, name);
  }

  Future<void> _rename(BuildContext context, WidgetRef ref, Tag tag) async {
    final name = await _nameDialog(context,
        title: 'Rename tag', action: 'Save', initial: tag.name);
    if (name == null || name == tag.name) return;
    final ok = await renameTag(ref, tag.id, name);
    if (!ok && context.mounted) {
      showAppSnackBar(context, 'A tag named "$name" already exists.',
          isError: true);
    }
  }

  Future<void> _recolor(BuildContext context, WidgetRef ref, Tag tag) async {
    final picked = await showDialog<({int? color})>(
      context: context,
      builder: (_) => TagColorPicker(current: tag.color),
    );
    if (picked == null || picked.color == tag.color) return;
    await setTagColor(ref, tag.id, picked.color);
  }

  Future<void> _delete(
      BuildContext context, WidgetRef ref, Tag tag, _TagUsage usage) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete tag'),
        content: Text(usage.isUnused
            ? 'Delete "${tag.name}"?'
            : 'Delete "${tag.name}"? It will be removed from '
                '${usage.label.toLowerCase()}.'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (confirmed == true) await deleteTag(ref, tag.id);
  }

  /// A name prompt; returns the trimmed name, or null if cancelled or empty.
  static Future<String?> _nameDialog(
    BuildContext context, {
    required String title,
    required String action,
    String initial = '',
  }) async {
    final controller = TextEditingController(text: initial);
    final name = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(title),
        content: TextField(
          controller: controller,
          autofocus: true,
          maxLength: kTagNameMaxLength,
          textCapitalization: TextCapitalization.words,
          decoration: const InputDecoration(hintText: 'Tag name'),
          onSubmitted: (v) => Navigator.pop(ctx, v),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, controller.text),
            child: Text(action),
          ),
        ],
      ),
    );
    final trimmed = name?.trim();
    return trimmed == null || trimmed.isEmpty ? null : trimmed;
  }
}

class _TagUsage {
  final int teams;
  final int folders;
  const _TagUsage({required this.teams, required this.folders});

  bool get isUnused => teams == 0 && folders == 0;

  String get label {
    if (isUnused) return 'Not used';
    String n(int count, String noun) => '$count $noun${count == 1 ? '' : 's'}';
    return [
      if (teams > 0) n(teams, 'team'),
      if (folders > 0) n(folders, 'folder'),
    ].join(' and ');
  }
}
