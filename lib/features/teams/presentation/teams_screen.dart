import 'dart:io';
import 'dart:ui' show ImageFilter;

import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/database/database_providers.dart';
import 'package:poke_team_dex/database/repositories/app_config_repository.dart';
import 'package:poke_team_dex/features/teams/data/dynamax_data.dart';
import 'package:poke_team_dex/features/teams/presentation/format_picker_sheet.dart';
import 'package:poke_team_dex/features/teams/presentation/ps_import_sheet.dart';
import 'package:poke_team_dex/features/teams/presentation/tag_widgets.dart';
import 'package:poke_team_dex/features/teams/providers/tags_provider.dart';
import 'package:poke_team_dex/features/teams/providers/team_list_view_provider.dart';
import 'package:poke_team_dex/features/teams/providers/teams_provider.dart';
import 'package:poke_team_dex/features/teams/services/ps_export_service.dart';
import 'package:poke_team_dex/services/format/format_models.dart';
import 'package:poke_team_dex/services/format/format_providers.dart';
import 'package:poke_team_dex/features/auth/providers/auth_provider.dart';
import 'package:poke_team_dex/services/connectivity/connectivity_provider.dart';
import 'package:poke_team_dex/services/sync/sync_providers.dart';
import 'package:poke_team_dex/services/sync/sync_status.dart';
import 'package:poke_team_dex/features/pokedex/providers/resolved_pokemon_provider.dart';
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_resolved_providers.dart'
    show pokemonVarietiesProvider, pokemonFormsProvider;
import 'package:poke_team_dex/features/teams/providers/team_detail_providers.dart'
    show teamSlotsProvider;
import 'package:poke_team_dex/shared/widgets/async_value_states.dart';
import 'package:poke_team_dex/shared/utils/snack_bar.dart';
import 'package:poke_team_dex/shared/widgets/connectivity_status_button.dart';
import 'package:poke_team_dex/shared/widgets/settings_button.dart';
import 'package:poke_team_dex/shared/widgets/fallback_network_image.dart';
import 'package:poke_team_dex/services/pokemon_resolved/sprite_url_builder.dart'
    show genderedIconUrlCandidates, iconUrlCandidates;

class TeamsScreen extends ConsumerWidget {
  const TeamsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final foldersAsync = ref.watch(foldersProvider);
    final allTeamsAsync = ref.watch(allTeamsProvider);
    final syncState = ref.watch(syncStateProvider);
    final pendingCount = ref.watch(pendingSyncCountProvider);
    final pending = pendingCount.when(data: (v) => v, loading: () => 0, error: (_, _) => 0);
    final isSyncing = syncState.status == SyncStatus.syncing;
    // final authToken = ref.watch(authTokenProvider);
    final isOnline = ref.watch(isOnlineProvider).when(
      data: (v) => v,
      loading: () => true,
      error: (_, _) => true,
    );

    return Scaffold(
      appBar: AppBar(
        title: const Text('My Teams'),
        actions: [
          IconButton(
            icon: const Icon(Icons.file_download_outlined),
            tooltip: 'Import from Showdown',
            onPressed: () => showModalBottomSheet<void>(
              context: context,
              isScrollControlled: true,
              builder: (_) => const PsImportSheet(),
            ),
          ),
          IconButton(
            icon: const Icon(Icons.create_new_folder_outlined),
            tooltip: 'New folder',
            onPressed: () => _showFolderDialog(context, ref),
          ),
          IconButton(
            icon: const Icon(Icons.sell_outlined),
            tooltip: 'Manage tags',
            onPressed: () => context.push('/teams/tags'),
          ),
          Stack(
            alignment: Alignment.center,
            children: [
              IconButton(
                icon: isSyncing
                    ? const SizedBox(
                        width: 20,
                        height: 20,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.sync),
                tooltip: 'Sync now',
                onPressed: isSyncing
                    ? null
                    : () {
                        final token = ref.read(authTokenProvider);
                        final loggedIn = token != null && token.isNotEmpty;
                        if (!loggedIn) {
                          final router = GoRouter.of(context);
                          showAppSnackBar(
                            context,
                            'Sign in to sync your teams.',
                            action: SnackBarAction(
                              label: 'Sign In',
                              onPressed: () => router.push('/login'),
                            ),
                          );
                          return;
                        }
                        ref.read(syncServiceProvider).run(token: token);
                      },
              ),
              if (pending > 0 && !isSyncing)
                Positioned(
                  top: 8,
                  right: 8,
                  child: Container(
                    width: 8,
                    height: 8,
                    decoration: const BoxDecoration(
                      color: Colors.orange,
                      shape: BoxShape.circle,
                    ),
                  ),
                ),
            ],
          ),
          const ConnectivityStatusButton(),
          const SettingsButton(),
        ],
      ),
      body: Column(
        children: [
          if (!isOnline)
            MaterialBanner(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              content: const Text(
                'You are offline — changes will sync when reconnected',
              ),
              leading: const Icon(Icons.cloud_off_outlined),
              backgroundColor: Theme.of(context).colorScheme.surfaceContainerHighest,
              dividerColor: Colors.transparent,
              actions: const [SizedBox.shrink()],
            ),
          Expanded(
            child: allTeamsAsync.when(
              loading: () => const LoadingState(),
              error: (e, _) => ErrorState(error: e),
              data: (_) => foldersAsync.when(
                loading: () => const LoadingState(),
                error: (e, _) => ErrorState(error: e),
                data: (folders) => _TeamsList(folders: folders),
              ),
            ),
          ),
        ],
      ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => _showTeamDialog(context, ref),
        icon: const Icon(Icons.add),
        label: const Text('New Team'),
      ),
    );
  }

  Future<void> _showFolderDialog(BuildContext context, WidgetRef ref) async {
    final name = await _nameDialog(context, title: 'New Folder', hint: 'Folder name');
    if (name != null && name.isNotEmpty) {
      await createFolder(ref, name);
    }
  }

  Future<void> _showTeamDialog(BuildContext context, WidgetRef ref,
      {int? folderId}) async {
    final result = await showDialog<({String name, String? formatId, bool isBox})>(
      context: context,
      builder: (ctx) => const _CreateTeamDialog(),
    );
    if (result != null && result.name.isNotEmpty) {
      await createTeam(ref, result.name,
          folderId: folderId,
          formatLabel: result.formatId,
          isBox: result.isBox);
    }
  }

  Future<String?> _nameDialog(BuildContext context,
      {required String title, required String hint}) {
    final controller = TextEditingController();
    return showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(title),
        content: TextField(
          controller: controller,
          autofocus: true,
          decoration: InputDecoration(hintText: hint),
          textCapitalization: TextCapitalization.words,
          onSubmitted: (v) => Navigator.pop(ctx, v),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, controller.text),
            child: const Text('Create'),
          ),
        ],
      ),
    );
  }
}

// ── Teams list ────────────────────────────────────────────────────────────────
//
// The default view (folder order, no search, no filter) is the reorderable
// folder list. Any other view renders the sections from
// [filteredTeamListProvider] with drag reordering turned off (#460).

class _TeamsList extends ConsumerWidget {
  final List<TeamFolder> folders;
  const _TeamsList({required this.folders});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final allTeamsAsync = ref.watch(allTeamsProvider);
    final view = ref.watch(teamListViewProvider);

    return allTeamsAsync.when(
      loading: () => const LoadingState(),
      error: (e, _) => ErrorState(error: e),
      data: (allTeams) {
        if (folders.isEmpty && allTeams.isEmpty) {
          return const EmptyState(
            icon: Icons.groups_outlined,
            title: 'No teams yet',
            subtitle:
                'Tap "New Team" to create your first team, or use the folder icon to organise them.',
          );
        }

        return Column(
          children: [
            const _TeamListSearchBar(),
            _TeamListControls(folders: folders, teams: allTeams),
            Expanded(
              child: view.isDefault
                  ? _DefaultTeamsList(folders: folders, allTeams: allTeams)
                  : _FilteredTeamsList(folders: folders),
            ),
          ],
        );
      },
    );
  }
}

/// Pull-to-refresh wrapper plus the desktop "Sync now" bar, shared by both
/// list modes.
class _RefreshableScrollView extends ConsumerWidget {
  final List<Widget> slivers;
  const _RefreshableScrollView({required this.slivers});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final authToken = ref.watch(authTokenProvider);
    return RefreshIndicator(
      onRefresh: () => ref.read(syncServiceProvider).run(token: authToken),
      child: CustomScrollView(
        // AlwaysScrollableScrollPhysics lets RefreshIndicator trigger
        // even when the content is short; on desktop (no touch) the sync
        // button in the AppBar is the primary refresh mechanism.
        physics: const AlwaysScrollableScrollPhysics(),
        slivers: [
          // Desktop refresh header — shown instead of pull gesture
          if (!_isTouchPlatform())
            SliverToBoxAdapter(
              child: _DesktopRefreshBar(
                onRefresh: () =>
                    ref.read(syncServiceProvider).run(token: authToken),
              ),
            ),
          ...slivers,
          const SliverToBoxAdapter(child: SizedBox(height: 88)),
        ],
      ),
    );
  }
}

// ── Default view (folder list is reorderable) ────────────────────────────────

/// The tile being dragged in a team [SliverReorderableList], lifted onto its
/// own [Material] (the drag overlay has none, and [ListTile] needs one). The
/// same lift [ReorderableListView] gives by default.
Widget _teamDragProxy(Widget child, int index, Animation<double> animation) =>
    AnimatedBuilder(
      animation: animation,
      builder: (context, child) => Material(
        elevation: Curves.easeInOut.transform(animation.value) * 6,
        child: child,
      ),
      child: child,
    );

class _DefaultTeamsList extends ConsumerWidget {
  final List<TeamFolder> folders;
  final List<Team> allTeams;
  const _DefaultTeamsList({required this.folders, required this.allTeams});

  Future<void> _moveFolderTo(WidgetRef ref, List<TeamFolder> folders, int from, int to) async {
    final reordered = [...folders];
    final moved = reordered.removeAt(from);
    reordered.insert(to, moved);
    for (int i = 0; i < reordered.length; i++) {
      if (reordered[i].sortOrder != i) {
        await updateFolderSortOrder(ref, reordered[i].id, i);
      }
    }
  }

  Future<void> _moveUngroupedTeamTo(WidgetRef ref, List<Team> teams, int from, int to) async {
    final reordered = [...teams];
    final moved = reordered.removeAt(from);
    reordered.insert(to, moved);
    for (int i = 0; i < reordered.length; i++) {
      if (reordered[i].sortOrder != i) {
        await updateTeamSortOrder(ref, reordered[i].id, i);
      }
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final ungrouped = allTeams.where((t) => t.folderId == null).toList();

    return _RefreshableScrollView(
      slivers: [
        // One sliver group per folder, so its teams build lazily (#497).
        // Folders are reordered by dropping one on another's header.
        for (var i = 0; i < folders.length; i++)
          _FolderSection(
            key: ValueKey(folders[i].id),
            folder: folders[i],
            index: i,
            folderCount: folders.length,
            onMove: (f, t) => _moveFolderTo(ref, folders, f, t),
            indexOf: (f) => folders.indexWhere((x) => x.id == f.id),
          ),
        // Ungrouped teams
        if (ungrouped.isNotEmpty || folders.isNotEmpty) ...[
          SliverToBoxAdapter(
            child: DragTarget<Team>(
              onWillAcceptWithDetails: (d) => d.data.folderId != null,
              onAcceptWithDetails: (d) =>
                  moveTeamToFolder(ref, d.data.id, null),
              builder: (context, candidates, _) {
                final highlight = candidates.isNotEmpty;
                return AnimatedContainer(
                  duration: const Duration(milliseconds: 150),
                  color: highlight
                      ? Theme.of(context)
                          .colorScheme
                          .surfaceContainerHighest
                          .withValues(alpha: 0.6)
                      : null,
                  padding: const EdgeInsets.fromLTRB(16, 16, 16, 4),
                  child: Row(
                    children: [
                      if (folders.isNotEmpty)
                        const _SectionHeaderText('Ungrouped'),
                      if (highlight) ...[
                        const SizedBox(width: 8),
                        Icon(
                          Icons.arrow_downward,
                          size: 14,
                          color: Theme.of(context).colorScheme.primary,
                        ),
                        const SizedBox(width: 4),
                        Text(
                          'Drop here to ungroup',
                          style: Theme.of(context)
                              .textTheme
                              .labelSmall
                              ?.copyWith(
                                color: Theme.of(context).colorScheme.primary,
                              ),
                        ),
                      ],
                    ],
                  ),
                );
              },
            ),
          ),
          if (ungrouped.isNotEmpty)
            SliverReorderableList(
              proxyDecorator: _teamDragProxy,
              itemCount: ungrouped.length,
              onReorderItem: (o, n) => _moveUngroupedTeamTo(ref, ungrouped, o, n),
              itemBuilder: (_, i) => _TeamTile(
                key: ValueKey(ungrouped[i].id),
                team: ungrouped[i],
                dragIndex: i,
                teamCount: ungrouped.length,
                onMove: (from, to) => _moveUngroupedTeamTo(ref, ungrouped, from, to),
              ),
            ),
        ],
      ],
    );
  }
}

// ── Filtered / sorted view (no reordering) ───────────────────────────────────

class _FilteredTeamsList extends ConsumerWidget {
  final List<TeamFolder> folders;
  const _FilteredTeamsList({required this.folders});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final sectionsAsync = ref.watch(filteredTeamListProvider);
    final view = ref.watch(teamListViewProvider);
    final folderNames = {for (final f in folders) f.id: f.name};

    return sectionsAsync.when(
      loading: () => const LoadingState(),
      error: (e, _) => ErrorState(error: e),
      data: (sections) {
        if (sections.isEmpty) {
          return EmptyState(
            icon: Icons.search_off,
            title: 'No teams match',
            subtitle: 'Try a different search or clear the filters.',
            action: FilledButton.tonalIcon(
              onPressed: () => ref.read(teamListViewProvider.notifier).reset(),
              icon: const Icon(Icons.filter_alt_off_outlined),
              label: const Text('Clear filters'),
            ),
          );
        }

        final hasFolderSections = sections.any((s) => s.folder != null);
        final showCaption = view.sort.isFlat;

        Widget tile(Team t) => _TeamTile(
              key: ValueKey(t.id),
              team: t,
              allowDrag: false,
              folderCaption: showCaption ? folderNames[t.folderId] : null,
            );

        return _RefreshableScrollView(
          slivers: [
            for (final section in sections)
              if (section.folder != null)
                _FolderSection.filtered(
                  key: ValueKey(section.folder!.id),
                  folder: section.folder!,
                  teams: section.teams,
                )
              else ...[
                if (section.title != null ||
                    (section.isUngrouped && hasFolderSections))
                  SliverToBoxAdapter(
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(16, 16, 16, 4),
                      child: Row(
                        children: [
                          if (section.tag != null) ...[
                            TagDot(color: section.tag!.color),
                            const SizedBox(width: 6),
                          ],
                          _SectionHeaderText(section.title ?? 'Ungrouped'),
                          const SizedBox(width: 6),
                          _SectionHeaderText('· ${section.teams.length}'),
                        ],
                      ),
                    ),
                  ),
                SliverList.builder(
                  itemCount: section.teams.length,
                  itemBuilder: (_, i) => tile(section.teams[i]),
                ),
              ],
          ],
        );
      },
    );
  }
}

class _SectionHeaderText extends StatelessWidget {
  final String text;
  const _SectionHeaderText(this.text);

  @override
  Widget build(BuildContext context) => Text(
        text,
        style: Theme.of(context).textTheme.labelMedium?.copyWith(
              color: Theme.of(context).colorScheme.onSurfaceVariant,
            ),
      );
}

// ── Search bar ────────────────────────────────────────────────────────────────

class _TeamListSearchBar extends ConsumerStatefulWidget {
  const _TeamListSearchBar();

  @override
  ConsumerState<_TeamListSearchBar> createState() => _TeamListSearchBarState();
}

class _TeamListSearchBarState extends ConsumerState<_TeamListSearchBar> {
  late final TextEditingController _controller =
      TextEditingController(text: ref.read(teamListViewProvider).query);

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    // Keep the field in step when the query is cleared elsewhere (the
    // "Clear" chip or the empty state's "Clear filters" button).
    ref.listen(teamListViewProvider.select((v) => v.query), (_, query) {
      if (_controller.text != query) _controller.text = query;
    });
    final hasQuery =
        ref.watch(teamListViewProvider.select((v) => v.query.isNotEmpty));

    return Padding(
      padding: const EdgeInsets.fromLTRB(12, 12, 12, 6),
      child: SearchBar(
        controller: _controller,
        hintText: 'Search teams and folders',
        leading: const Icon(Icons.search),
        onChanged: (v) =>
            ref.read(teamListViewProvider.notifier).setQuery(v),
        trailing: [
          if (hasQuery)
            IconButton(
              tooltip: 'Clear search',
              icon: const Icon(Icons.clear),
              onPressed: () {
                _controller.clear();
                ref.read(teamListViewProvider.notifier).setQuery('');
              },
            ),
        ],
      ),
    );
  }
}

// ── Filter / sort chips ───────────────────────────────────────────────────────

String _sortLabel(TeamListSort sort) => switch (sort) {
      TeamListSort.folder => 'Folder order',
      TeamListSort.folderName => 'Folder name',
      TeamListSort.name => 'Team name',
      TeamListSort.format => 'Format',
      TeamListSort.tags => 'Tags',
      TeamListSort.updated => 'Last updated',
    };

/// Labels for the (ascending, descending) directions of [sort].
(String, String) _directionLabels(TeamListSort sort) => switch (sort) {
      TeamListSort.folder => ('Manual', 'Reversed'),
      TeamListSort.updated => ('Oldest first', 'Newest first'),
      _ => ('A → Z', 'Z → A'),
    };

class _TeamListControls extends ConsumerWidget {
  final List<TeamFolder> folders;
  final List<Team> teams;
  const _TeamListControls({required this.folders, required this.teams});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final view = ref.watch(teamListViewProvider);
    final notifier = ref.read(teamListViewProvider.notifier);
    ref.watch(allFormatsProvider);
    final formats = ref.watch(formatServiceProvider);
    String formatName(String id) => formats.formatById(id)?.name ?? id;

    // ── Folder chip ──
    final folderOptions = <_Option<int?>>[
      const _Option(null, 'No folder', Icons.inbox_outlined),
      for (final f in folders) _Option(f.id, f.name, Icons.folder_outlined),
    ];
    final folderLabel = switch (view.folderIds.length) {
      0 => 'Folder',
      1 => folderOptions
              .where((o) => o.value == view.folderIds.first)
              .firstOrNull
              ?.label ??
          'Folder',
      final n => '$n folders',
    };

    // ── Format chip: only formats that some team uses ──
    final usedFormatIds = teams.map((t) => t.formatLabel).toSet();
    final formatOptions = <_Option<String?>>[
      ...(usedFormatIds.whereType<String>().toList()
            ..sort((a, b) => formatName(a)
                .toLowerCase()
                .compareTo(formatName(b).toLowerCase())))
          .map((id) => _Option<String?>(id, formatName(id), null)),
      if (usedFormatIds.contains(null))
        const _Option<String?>(null, kNoFormatLabel, null),
    ];
    final formatLabel = switch (view.formatIds.length) {
      0 => 'Format',
      1 => view.formatIds.first == null
          ? kNoFormatLabel
          : formatName(view.formatIds.first!),
      final n => '$n formats',
    };

    // ── Tags chip ──
    final tags = ref.watch(tagsProvider).asData?.value ?? const <Tag>[];
    final tagOptions = <_Option<int?>>[
      for (final t in tags)
        _Option(t.id, t.name, null, tagDot: true, color: t.color),
      const _Option(null, kUntaggedLabel, Icons.label_off_outlined),
    ];
    final tagLabel = switch (view.tagIds.length) {
      0 => 'Tags',
      1 => tagOptions
              .where((o) => o.value == view.tagIds.first)
              .firstOrNull
              ?.label ??
          'Tags',
      final n => '$n tags',
    };

    final kindLabel = switch (view.kind) {
      TeamKindFilter.all => 'Teams & boxes',
      TeamKindFilter.teams => 'Teams only',
      TeamKindFilter.boxes => 'Boxes only',
    };

    final (ascLabel, descLabel) = _directionLabels(view.sort);
    final colorScheme = Theme.of(context).colorScheme;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(
          height: 44,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
            children: [
              FilterChip(
                avatar: const Icon(Icons.sort, size: 16),
                label: Text(
                    '${_sortLabel(view.sort)} · ${view.ascending ? ascLabel : descLabel}'),
                selected: view.sort != TeamListSort.folder || !view.ascending,
                onSelected: (_) => _showSortSheet(context),
              ),
              if (folders.isNotEmpty) ...[
                const SizedBox(width: 6),
                FilterChip(
                  avatar: const Icon(Icons.folder_outlined, size: 16),
                  label: Text(folderLabel),
                  selected: view.folderIds.isNotEmpty,
                  onSelected: (_) => _showMultiSelect<int?>(
                    context,
                    title: 'Filter by folder',
                    options: folderOptions,
                    selected: view.folderIds,
                    onChanged: notifier.setFolderIds,
                  ),
                ),
              ],
              const SizedBox(width: 6),
              FilterChip(
                avatar: const Icon(Icons.tune_outlined, size: 16),
                label: Text(formatLabel),
                selected: view.formatIds.isNotEmpty,
                onSelected: (_) => _showMultiSelect<String?>(
                  context,
                  title: 'Filter by format',
                  options: formatOptions,
                  selected: view.formatIds,
                  onChanged: notifier.setFormatIds,
                ),
              ),
              if (tags.isNotEmpty || view.tagIds.isNotEmpty) ...[
                const SizedBox(width: 6),
                FilterChip(
                  avatar: const Icon(Icons.sell_outlined, size: 16),
                  label: Text(tagLabel),
                  selected: view.tagIds.isNotEmpty,
                  onSelected: (_) => _showMultiSelect<int?>(
                    context,
                    title: 'Filter by tag',
                    options: tagOptions,
                    selected: view.tagIds,
                    onChanged: notifier.setTagIds,
                  ),
                ),
              ],
              const SizedBox(width: 6),
              FilterChip(
                avatar: Icon(
                  view.kind == TeamKindFilter.boxes
                      ? Icons.inventory_2_outlined
                      : Icons.groups_outlined,
                  size: 16,
                ),
                label: Text(kindLabel),
                selected: view.kind != TeamKindFilter.all,
                onSelected: (_) => _showKindSheet(context),
              ),
              if (!view.isDefault) ...[
                const SizedBox(width: 6),
                ActionChip(
                  avatar: const Icon(Icons.close, size: 16),
                  label: const Text('Clear'),
                  onPressed: notifier.reset,
                ),
              ],
            ],
          ),
        ),
        if (!view.isDefault)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 4),
            child: Text(
              'Clear filters to reorder',
              style: Theme.of(context).textTheme.labelSmall?.copyWith(
                    color: colorScheme.onSurfaceVariant,
                  ),
            ),
          ),
      ],
    );
  }

  void _showSortSheet(BuildContext context) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (_) => const _SortSheet(),
    );
  }

  void _showKindSheet(BuildContext context) {
    showModalBottomSheet<void>(
      context: context,
      builder: (sheetContext) => Consumer(
        builder: (context, ref, _) {
          final kind = ref.watch(teamListViewProvider.select((v) => v.kind));
          final colorScheme = Theme.of(context).colorScheme;
          Widget option(TeamKindFilter value, String label, IconData icon) =>
              ListTile(
                leading: Icon(icon),
                title: Text(label),
                trailing: kind == value
                    ? Icon(Icons.check, color: colorScheme.primary)
                    : null,
                onTap: () {
                  ref.read(teamListViewProvider.notifier).setKind(value);
                  Navigator.pop(sheetContext);
                },
              );
          return SafeArea(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const _SheetTitle('Show'),
                option(TeamKindFilter.all, 'Teams & boxes', Icons.apps),
                option(TeamKindFilter.teams, 'Teams only', Icons.groups_outlined),
                option(TeamKindFilter.boxes, 'Boxes only',
                    Icons.inventory_2_outlined),
                const SizedBox(height: 8),
              ],
            ),
          );
        },
      ),
    );
  }

  void _showMultiSelect<T>(
    BuildContext context, {
    required String title,
    required List<_Option<T>> options,
    required Set<T> selected,
    required void Function(Set<T>) onChanged,
  }) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (_) => _MultiSelectSheet<T>(
        title: title,
        options: options,
        initial: selected,
        onChanged: onChanged,
      ),
    );
  }
}

class _Option<T> {
  final T value;
  final String label;
  final IconData? icon;

  /// Shows a tag colour dot (with [color]) in place of an icon.
  final bool tagDot;
  final int? color;

  const _Option(this.value, this.label, this.icon,
      {this.tagDot = false, this.color});
}

class _SheetTitle extends StatelessWidget {
  final String text;
  final Widget? trailing;
  const _SheetTitle(this.text, {this.trailing});

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.fromLTRB(16, 16, 8, 8),
        child: Row(
          children: [
            Expanded(
              child: Text(
                text,
                style: Theme.of(context)
                    .textTheme
                    .titleMedium
                    ?.copyWith(fontWeight: FontWeight.bold),
              ),
            ),
            ?trailing,
          ],
        ),
      );
}

/// Sort field + direction. Reads the view live so the sheet updates as the
/// user taps.
class _SortSheet extends ConsumerWidget {
  const _SortSheet();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final view = ref.watch(teamListViewProvider);
    final notifier = ref.read(teamListViewProvider.notifier);
    final colorScheme = Theme.of(context).colorScheme;
    final (ascLabel, descLabel) = _directionLabels(view.sort);

    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(
          maxHeight: MediaQuery.sizeOf(context).height * 0.8,
        ),
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const _SheetTitle('Sort by'),
              for (final sort in TeamListSort.values)
                ListTile(
                  title: Text(_sortLabel(sort)),
                  trailing: view.sort == sort
                      ? Icon(Icons.check, color: colorScheme.primary)
                      : null,
                  onTap: () {
                    if (view.sort != sort) notifier.setSort(sort);
                  },
                ),
              const Divider(height: 1),
              Padding(
                padding: const EdgeInsets.all(16),
                child: SegmentedButton<bool>(
                  segments: [
                    ButtonSegment(
                      value: true,
                      icon: const Icon(Icons.arrow_upward),
                      label: Text(ascLabel),
                    ),
                    ButtonSegment(
                      value: false,
                      icon: const Icon(Icons.arrow_downward),
                      label: Text(descLabel),
                    ),
                  ],
                  selected: {view.ascending},
                  onSelectionChanged: (s) => notifier.setAscending(s.first),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Multi-select filter sheet. Applies each toggle immediately so the list
/// behind it updates live; an empty selection means "all".
class _MultiSelectSheet<T> extends StatefulWidget {
  final String title;
  final List<_Option<T>> options;
  final Set<T> initial;
  final void Function(Set<T>) onChanged;

  const _MultiSelectSheet({
    super.key,
    required this.title,
    required this.options,
    required this.initial,
    required this.onChanged,
  });

  @override
  State<_MultiSelectSheet<T>> createState() => _MultiSelectSheetState<T>();
}

class _MultiSelectSheetState<T> extends State<_MultiSelectSheet<T>> {
  late Set<T> _selected = {...widget.initial};

  void _update(Set<T> next) {
    setState(() => _selected = next);
    widget.onChanged(next);
  }

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(
          maxHeight: MediaQuery.sizeOf(context).height * 0.7,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            _SheetTitle(
              widget.title,
              trailing: TextButton(
                onPressed: _selected.isEmpty ? null : () => _update({}),
                child: const Text('Clear'),
              ),
            ),
            const Divider(height: 1),
            Flexible(
              child: widget.options.isEmpty
                  ? const Padding(
                      padding: EdgeInsets.all(16),
                      child: Text('Nothing to filter by yet.'),
                    )
                  : ListView(
                      shrinkWrap: true,
                      children: [
                        for (final o in widget.options)
                          CheckboxListTile(
                            value: _selected.contains(o.value),
                            secondary: o.tagDot
                                ? TagDot(color: o.color, size: 12)
                                : o.icon == null
                                    ? null
                                    : Icon(o.icon),
                            title: Text(o.label),
                            onChanged: (checked) => _update(checked == true
                                ? {..._selected, o.value}
                                : ({..._selected}..remove(o.value))),
                          ),
                      ],
                    ),
            ),
            const SizedBox(height: 8),
          ],
        ),
      ),
    );
  }
}

// ── Folder section ────────────────────────────────────────────────────────────

class _FolderSection extends ConsumerStatefulWidget {
  final TeamFolder folder;
  final int index; // position in the reorderable folder list
  final int folderCount;
  final Future<void> Function(int from, int to)? onMove;

  /// Current position of a folder dropped on this header, to reorder it.
  final int Function(TeamFolder folder)? indexOf;

  /// Pre-filtered teams for a non-default view. When set, the section isn't
  /// reorderable: no drag handles, move buttons or drop target (#460).
  final List<Team>? teams;

  const _FolderSection({
    required super.key,
    required this.folder,
    required this.index,
    required this.folderCount,
    required Future<void> Function(int from, int to) this.onMove,
    required int Function(TeamFolder folder) this.indexOf,
  }) : teams = null;

  const _FolderSection.filtered({
    required super.key,
    required this.folder,
    required List<Team> this.teams,
  })  : index = 0,
        folderCount = 0,
        onMove = null,
        indexOf = null;

  bool get reorderable => teams == null;

  @override
  ConsumerState<_FolderSection> createState() => _FolderSectionState();
}

class _FolderSectionState extends ConsumerState<_FolderSection> {
  bool _expanded = true;
  bool _reordering = false;

  Future<void> _moveTeamTo(List<Team> teams, int from, int to) async {
    setState(() => _reordering = true);
    try {
      final reordered = [...teams];
      final moved = reordered.removeAt(from);
      reordered.insert(to, moved);
      for (int i = 0; i < reordered.length; i++) {
        if (reordered[i].sortOrder != i) {
          await updateTeamSortOrder(ref, reordered[i].id, i);
        }
      }
    } finally {
      if (mounted) setState(() => _reordering = false);
    }
  }

  Future<void> _onReorderTeams(List<Team> teams, int oldIndex, int newIndex) async {
    await _moveTeamTo(teams, oldIndex, newIndex);
  }

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final isWide = MediaQuery.of(context).size.width >= 600;
    final reorderable = widget.reorderable;
    final teamsAsync = widget.teams != null
        ? AsyncValue.data(widget.teams!)
        : ref.watch(teamsByFolderProvider(widget.folder.id));
    final folderIcon = Icon(
      _expanded ? Icons.folder_open : Icons.folder,
      color: colorScheme.primary,
    );

    final header = DragTarget<Object>(
      onWillAcceptWithDetails: (d) =>
          reorderable &&
          switch (d.data) {
            Team t => t.folderId != widget.folder.id,
            TeamFolder f => f.id != widget.folder.id,
            _ => false,
          },
      onAcceptWithDetails: (d) {
        switch (d.data) {
          case Team t:
            moveTeamToFolder(ref, t.id, widget.folder.id);
          case TeamFolder f:
            final from = widget.indexOf!(f);
            if (from >= 0) widget.onMove!(from, widget.index);
        }
      },
      builder: (context, candidates, _) {
        final highlight = candidates.isNotEmpty;
        return AnimatedContainer(
          duration: const Duration(milliseconds: 150),
          color: highlight
              ? colorScheme.primaryContainer.withValues(alpha: 0.4)
              : null,
          child: Material(
            type: MaterialType.transparency,
            child: ListTile(
            // A folder spans several slivers, so it can't be an item of a
            // reorderable list: it is dragged onto another folder's header
            // instead, and takes that folder's place (#497).
            leading: reorderable
                ? Draggable<TeamFolder>(
                    data: widget.folder,
                    feedback: Material(
                      elevation: 4,
                      borderRadius: BorderRadius.circular(8),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(
                            horizontal: 12, vertical: 8),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Icon(Icons.folder, color: colorScheme.primary),
                            const SizedBox(width: 6),
                            Text(widget.folder.name,
                                style: const TextStyle(
                                    fontWeight: FontWeight.w600)),
                          ],
                        ),
                      ),
                    ),
                    childWhenDragging:
                        Opacity(opacity: 0.3, child: folderIcon),
                    child: Tooltip(
                      message: 'Drag onto another folder to reorder',
                      child: folderIcon,
                    ),
                  )
                : folderIcon,
            title: Text(
              widget.folder.name,
              overflow: TextOverflow.ellipsis,
              style: Theme.of(context)
                  .textTheme
                  .titleSmall
                  ?.copyWith(fontWeight: FontWeight.bold),
            ),
            subtitle: widget.folder.tagIds.isEmpty
                ? null
                : TagChipRow(tagIds: widget.folder.tagIds),
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (isWide && reorderable) ...[
            IconButton(
              icon: const Icon(Icons.vertical_align_top),
              iconSize: 16,
              padding: EdgeInsets.zero,
              constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
              tooltip: 'Move to top',
              onPressed: widget.index > 0 ? () => widget.onMove!(widget.index, 0) : null,
            ),
            IconButton(
              icon: const Icon(Icons.arrow_upward),
              iconSize: 16,
              padding: EdgeInsets.zero,
              constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
              tooltip: 'Move up',
              onPressed: widget.index > 0 ? () => widget.onMove!(widget.index, widget.index - 1) : null,
            ),
            IconButton(
              icon: const Icon(Icons.arrow_downward),
              iconSize: 16,
              padding: EdgeInsets.zero,
              constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
              tooltip: 'Move down',
              onPressed: widget.index < widget.folderCount - 1 ? () => widget.onMove!(widget.index, widget.index + 1) : null,
            ),
            IconButton(
              icon: const Icon(Icons.vertical_align_bottom),
              iconSize: 16,
              padding: EdgeInsets.zero,
              constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
              tooltip: 'Move to bottom',
              onPressed: widget.index < widget.folderCount - 1 ? () => widget.onMove!(widget.index, widget.folderCount - 1) : null,
            ),
          ],
          IconButton(
            icon: const Icon(Icons.add, size: 20),
            tooltip: 'Add team to folder',
            onPressed: () => _addTeamToFolder(context),
          ),
          PopupMenuButton<String>(
            onSelected: (v) {
              final onMove = widget.onMove;
              if (onMove != null && v == 'move_top') {
                onMove(widget.index, 0);
              } else if (onMove != null && v == 'move_up') {
                onMove(widget.index, widget.index - 1);
              } else if (onMove != null && v == 'move_down') {
                onMove(widget.index, widget.index + 1);
              } else if (onMove != null && v == 'move_bottom') {
                onMove(widget.index, widget.folderCount - 1);
              } else {
                _onFolderAction(context, v);
              }
            },
            itemBuilder: (_) => [
              if (!isWide && reorderable) ...[
                PopupMenuItem(
                  value: 'move_top',
                  enabled: widget.index > 0,
                  child: const Text('Move to top'),
                ),
                PopupMenuItem(
                  value: 'move_up',
                  enabled: widget.index > 0,
                  child: const Text('Move up'),
                ),
                PopupMenuItem(
                  value: 'move_down',
                  enabled: widget.index < widget.folderCount - 1,
                  child: const Text('Move down'),
                ),
                PopupMenuItem(
                  value: 'move_bottom',
                  enabled: widget.index < widget.folderCount - 1,
                  child: const Text('Move to bottom'),
                ),
                const PopupMenuDivider(),
              ],
              const PopupMenuItem(
                value: 'import',
                child: Text('Import from Showdown'),
              ),
              const PopupMenuItem(
                value: 'save_all',
                child: Text('Save All Teams'),
              ),
              const PopupMenuDivider(),
              const PopupMenuItem(value: 'rename', child: Text('Rename')),
              const PopupMenuItem(value: 'tags', child: Text('Tags…')),
              const PopupMenuItem(value: 'delete', child: Text('Delete')),
            ],
          ),
          IconButton(
            icon: Icon(_expanded ? Icons.expand_less : Icons.expand_more),
            onPressed: () => setState(() => _expanded = !_expanded),
          ),
        ],
      ),
            onTap: () => setState(() => _expanded = !_expanded),
            ),
          ),
        );
      },
    );

    return SliverMainAxisGroup(
      slivers: [
        SliverToBoxAdapter(child: header),
        if (_reordering)
          const SliverToBoxAdapter(
            child: LinearProgressIndicator(minHeight: 2),
          ),
        if (_expanded)
          ...teamsAsync.when(
            loading: () => const [
              SliverToBoxAdapter(
                child: SizedBox(
                  height: 48,
                  child: Center(child: CircularProgressIndicator()),
                ),
              ),
            ],
            error: (e, _) => [SliverToBoxAdapter(child: Text('Error: $e'))],
            data: (teams) => [
              if (teams.isEmpty)
                SliverToBoxAdapter(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(24, 0, 16, 8),
                    child: Text(
                      'No teams — tap + to add one.',
                      style: Theme.of(context).textTheme.bodySmall?.copyWith(
                            color: colorScheme.onSurfaceVariant,
                          ),
                    ),
                  ),
                )
              else if (!reorderable)
                SliverList.builder(
                  itemCount: teams.length,
                  itemBuilder: (_, i) => _TeamTile(
                    key: ValueKey(teams[i].id),
                    team: teams[i],
                    allowDrag: false,
                  ),
                )
              else
                // Lazy, unlike the shrink-wrapped list it replaces: only the
                // tiles on screen build and fetch their sprites (#497).
                SliverReorderableList(
                  proxyDecorator: _teamDragProxy,
                  onReorderItem: (o, n) => _onReorderTeams(teams, o, n),
                  itemCount: teams.length,
                  itemBuilder: (_, i) => _TeamTile(
                    key: ValueKey(teams[i].id),
                    team: teams[i],
                    dragIndex: i,
                    teamCount: teams.length,
                    onMove: (from, to) => _moveTeamTo(teams, from, to),
                  ),
                ),
            ],
          ),
        const SliverToBoxAdapter(child: Divider(height: 1)),
      ],
    );
  }

  Future<void> _addTeamToFolder(BuildContext context) async {
    final controller = TextEditingController();
    final name = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('New Team'),
        content: TextField(
          controller: controller,
          autofocus: true,
          decoration:
              const InputDecoration(hintText: 'Team name'),
          textCapitalization: TextCapitalization.words,
          onSubmitted: (v) => Navigator.pop(ctx, v),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () =>
                Navigator.pop(ctx, controller.text),
            child: const Text('Create'),
          ),
        ],
      ),
    );
    if (name != null && name.isNotEmpty) {
      await createTeam(ref, name, folderId: widget.folder.id);
    }
  }

  /// Runs the same "save all slots" flow used on the team detail screen for
  /// every team in this folder, one at a time — writes each team's slots to
  /// the DB and triggers a best-effort PS export per team. Shows a
  /// non-dismissible progress dialog naming the team currently being saved,
  /// and stops immediately (without saving remaining teams) if a DB write
  /// fails — PS export itself is already best-effort/error-swallowing, so
  /// only a DB failure can trigger this.
  Future<void> _saveAllTeams(BuildContext context) async {
    final teamRepo = ref.read(teamRepositoryProvider);
    final slotRepo = ref.read(teamSlotRepositoryProvider);
    final teams = await teamRepo.getByFolder(widget.folder.id);

    if (teams.isEmpty) {
      if (context.mounted) {
        showAppSnackBar(context, 'No teams to save in this folder.');
      }
      return;
    }

    final progress = ValueNotifier<(int, String)>((0, teams.first.name));
    BuildContext? dialogContext;
    if (context.mounted) {
      showDialog<void>(
        context: context,
        barrierDismissible: false,
        builder: (ctx) {
          dialogContext = ctx;
          return PopScope(
            canPop: false,
            child: ValueListenableBuilder<(int, String)>(
              valueListenable: progress,
              builder: (_, value, _) {
                final (index, teamName) = value;
                return AlertDialog(
                  title: const Text('Saving teams'),
                  content: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      LinearProgressIndicator(value: index / teams.length),
                      const SizedBox(height: 12),
                      Text('$teamName (${index + 1}/${teams.length})'),
                    ],
                  ),
                );
              },
            ),
          );
        },
      );
    }

    var slotCount = 0;
    var savedTeams = 0;
    Object? failure;
    try {
      for (final team in teams) {
        progress.value = (savedTeams, team.name);
        final slots = await slotRepo.getByTeam(team.id);
        slotCount += await slotRepo.saveAll(slots);
        await PsExportService.maybeExportTeam(ref: ref, team: team, slots: slots);
        savedTeams++;
      }
    } catch (e) {
      failure = e;
    } finally {
      progress.dispose();
      if (dialogContext != null && dialogContext!.mounted) {
        Navigator.of(dialogContext!).pop();
      }
    }

    if (!context.mounted) return;
    if (failure != null) {
      showAppSnackBar(
        context,
        'Save stopped after $savedTeams/${teams.length} team${teams.length == 1 ? '' : 's'} — $failure',
        isError: true,
      );
    } else {
      showAppSnackBar(context,
          'Saved $slotCount slot${slotCount == 1 ? '' : 's'} across $savedTeams team${savedTeams == 1 ? '' : 's'}.');
    }
  }

  Future<void> _onFolderAction(
      BuildContext context, String action) async {
    if (action == 'import') {
      showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        builder: (_) => PsImportSheet(folderId: widget.folder.id),
      );
    } else if (action == 'save_all') {
      await _saveAllTeams(context);
    } else if (action == 'tags') {
      await showAssignTagsSheet(
        context,
        title: 'Tags for ${widget.folder.name}',
        selected: widget.folder.tagIds,
        onChanged: (ids) => setFolderTags(ref, widget.folder.id, ids),
      );
    } else if (action == 'rename') {
      final controller =
          TextEditingController(text: widget.folder.name);
      final name = await showDialog<String>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: const Text('Rename Folder'),
          content: TextField(
            controller: controller,
            autofocus: true,
            textCapitalization: TextCapitalization.words,
            onSubmitted: (v) => Navigator.pop(ctx, v),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () =>
                  Navigator.pop(ctx, controller.text),
              child: const Text('Save'),
            ),
          ],
        ),
      );
      if (name != null && name.isNotEmpty) {
        await renameFolder(ref, widget.folder.id, name);
      }
    } else if (action == 'delete') {
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: const Text('Delete Folder'),
          content: Text(
              'Delete "${widget.folder.name}"? Teams inside will become ungrouped.'),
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
      if (confirmed == true) {
        await deleteFolder(ref, widget.folder.id);
      }
    }
  }
}

// ── Team tile ─────────────────────────────────────────────────────────────────

class _TeamTile extends ConsumerWidget {
  final Team team;
  // Non-null when inside a reorderable folder section; used for the drag handle.
  final int? dragIndex;
  final int? teamCount;
  final Future<void> Function(int from, int to)? onMove;

  /// False outside the default view: hides the cross-folder drag handle.
  final bool allowDrag;

  /// Folder name shown under the team in flat sorts (name, last updated).
  final String? folderCaption;

  const _TeamTile({
    super.key,
    required this.team,
    this.dragIndex,
    this.teamCount,
    this.onMove,
    this.allowDrag = true,
    this.folderCaption,
  });

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final colorScheme = Theme.of(context).colorScheme;
    final isWide = MediaQuery.of(context).size.width >= 600;
    // Select just this team's membership bool — watching the raw Set would
    // rebuild every tile in the list on every sync-queue emission, even when
    // this team's pending/error status didn't change.
    final hasError = ref.watch(errorTeamIdsProvider.select(
      (async) => async.asData?.value.contains(team.id) ?? false,
    ));
    final hasPending = !hasError && ref.watch(pendingTeamIdsProvider.select(
      (async) => async.asData?.value.contains(team.id) ?? false,
    ));

    return ListTile(
      contentPadding:
          const EdgeInsets.symmetric(horizontal: 24, vertical: 4),
      leading: Stack(
        clipBehavior: Clip.none,
        children: [
          CircleAvatar(
            backgroundColor: colorScheme.primaryContainer,
            child: Icon(Icons.catching_pokemon,
                color: colorScheme.onPrimaryContainer, size: 20),
          ),
          if (hasError)
            Positioned(
              top: -4,
              right: -4,
              child: Icon(
                Icons.warning_rounded,
                size: 16,
                color: colorScheme.error,
              ),
            )
          else if (hasPending)
            Positioned(
              top: -2,
              right: -2,
              child: Container(
                width: 10,
                height: 10,
                decoration: BoxDecoration(
                  color: Colors.orange,
                  shape: BoxShape.circle,
                  border: Border.all(
                    color: colorScheme.surface,
                    width: 1.5,
                  ),
                ),
              ),
            ),
        ],
      ),
      title: Row(
        children: [
          if (team.isBox) ...[
            Icon(Icons.inventory_2_outlined,
                size: 14,
                color: colorScheme.onSurfaceVariant),
            const SizedBox(width: 4),
          ],
          Expanded(child: Text(team.name)),
        ],
      ),
      subtitle: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          _TeamSpriteRow(teamId: team.id, isBox: team.isBox, formatLabel: team.formatLabel),
          if (hasError)
            Text(
              'Sync issue — check sync monitor',
              style: TextStyle(color: colorScheme.error, fontSize: 11),
            )
          else if (team.formatLabel != null)
            Text(
              ref.watch(formatServiceProvider)
                      .formatById(team.formatLabel!)?.name ??
                  team.formatLabel!,
              style: TextStyle(
                color: colorScheme.onSurfaceVariant,
                fontSize: 11,
              ),
            ),
          if (team.tagIds.isNotEmpty) TagChipRow(tagIds: team.tagIds),
          if (folderCaption != null)
            Row(
              children: [
                Icon(Icons.folder_outlined,
                    size: 12, color: colorScheme.onSurfaceVariant),
                const SizedBox(width: 4),
                Flexible(
                  child: Text(
                    folderCaption!,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      color: colorScheme.onSurfaceVariant,
                      fontSize: 11,
                    ),
                  ),
                ),
              ],
            ),
        ],
      ),
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (isWide && dragIndex != null && onMove != null && teamCount != null) ...[
            IconButton(
              icon: const Icon(Icons.vertical_align_top),
              iconSize: 16,
              padding: EdgeInsets.zero,
              constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
              tooltip: 'Move to top',
              onPressed: dragIndex! > 0 ? () => onMove!(dragIndex!, 0) : null,
            ),
            IconButton(
              icon: const Icon(Icons.arrow_upward),
              iconSize: 16,
              padding: EdgeInsets.zero,
              constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
              tooltip: 'Move up',
              onPressed: dragIndex! > 0 ? () => onMove!(dragIndex!, dragIndex! - 1) : null,
            ),
            IconButton(
              icon: const Icon(Icons.arrow_downward),
              iconSize: 16,
              padding: EdgeInsets.zero,
              constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
              tooltip: 'Move down',
              onPressed: dragIndex! < teamCount! - 1 ? () => onMove!(dragIndex!, dragIndex! + 1) : null,
            ),
            IconButton(
              icon: const Icon(Icons.vertical_align_bottom),
              iconSize: 16,
              padding: EdgeInsets.zero,
              constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
              tooltip: 'Move to bottom',
              onPressed: dragIndex! < teamCount! - 1 ? () => onMove!(dragIndex!, teamCount! - 1) : null,
            ),
          ],
          if (dragIndex != null)
            ReorderableDragStartListener(
              index: dragIndex!,
              child: const Padding(
                padding: EdgeInsets.symmetric(horizontal: 4),
                child: Icon(Icons.drag_handle, size: 20),
              ),
            ),
          // Cross-folder drag handle — separate from the intra-folder handle
          // above so they don't compete for the same gesture. Hidden outside
          // the default view, where there are no drop targets (#460).
          if (allowDrag)
          Draggable<Team>(
            data: team,
            feedback: Material(
              elevation: 4,
              borderRadius: BorderRadius.circular(8),
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Icon(Icons.catching_pokemon, size: 18),
                    const SizedBox(width: 6),
                    Text(team.name,
                        style: const TextStyle(fontWeight: FontWeight.w600)),
                  ],
                ),
              ),
            ),
            childWhenDragging: Opacity(
              opacity: 0.3,
              child: Icon(Icons.drive_file_move_outline,
                  size: 20,
                  color: Theme.of(context).colorScheme.onSurfaceVariant),
            ),
            child: Tooltip(
              message: 'Drag to move folder',
              child: Icon(Icons.drive_file_move_outline,
                  size: 20,
                  color: Theme.of(context).colorScheme.onSurfaceVariant),
            ),
          ),
          PopupMenuButton<String>(
            onSelected: (v) {
              if (!isWide && dragIndex != null && onMove != null && teamCount != null) {
                if (v == 'move_top') { onMove!(dragIndex!, 0); return; }
                if (v == 'move_up') { onMove!(dragIndex!, dragIndex! - 1); return; }
                if (v == 'move_down') { onMove!(dragIndex!, dragIndex! + 1); return; }
                if (v == 'move_bottom') { onMove!(dragIndex!, teamCount! - 1); return; }
              }
              _onTeamAction(context, ref, v);
            },
            itemBuilder: (_) => [
              if (!isWide && dragIndex != null && onMove != null && teamCount != null) ...[
                PopupMenuItem(
                  value: 'move_top',
                  enabled: dragIndex! > 0,
                  child: const Text('Move to top'),
                ),
                PopupMenuItem(
                  value: 'move_up',
                  enabled: dragIndex! > 0,
                  child: const Text('Move up'),
                ),
                PopupMenuItem(
                  value: 'move_down',
                  enabled: dragIndex! < teamCount! - 1,
                  child: const Text('Move down'),
                ),
                PopupMenuItem(
                  value: 'move_bottom',
                  enabled: dragIndex! < teamCount! - 1,
                  child: const Text('Move to bottom'),
                ),
                const PopupMenuDivider(),
              ],
              const PopupMenuItem(value: 'rename', child: Text('Rename')),
              const PopupMenuItem(value: 'move', child: Text('Move to folder')),
              const PopupMenuItem(value: 'tags', child: Text('Tags…')),
              const PopupMenuItem(value: 'duplicate', child: Text('Duplicate')),
              const PopupMenuDivider(),
              const PopupMenuItem(value: 'delete', child: Text('Delete')),
            ],
          ),
        ],
      ),
      onTap: () => context.push('/teams/${team.id}'),
    );
  }

  Future<void> _onTeamAction(
      BuildContext context, WidgetRef ref, String action) async {
    if (action == 'rename') {
      final controller = TextEditingController(text: team.name);
      final name = await showDialog<String>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: const Text('Rename Team'),
          content: TextField(
            controller: controller,
            autofocus: true,
            textCapitalization: TextCapitalization.words,
            onSubmitted: (v) => Navigator.pop(ctx, v),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () =>
                  Navigator.pop(ctx, controller.text),
              child: const Text('Save'),
            ),
          ],
        ),
      );
      if (name != null && name.isNotEmpty) {
        await renameTeam(ref, team.id, name);
      }
    } else if (action == 'move') {
      final folders = ref.read(foldersProvider).asData?.value ?? [];
      if (!context.mounted) return;
      final result = await showModalBottomSheet<({int? folderId, bool confirmed})>(
        context: context,
        builder: (_) => _MoveFolderSheet(
          folders: folders,
          currentFolderId: team.folderId,
        ),
      );
      if (result != null && result.confirmed) {
        await moveTeamToFolder(ref, team.id, result.folderId);
      }
    } else if (action == 'tags') {
      await showAssignTagsSheet(
        context,
        title: 'Tags for ${team.name}',
        selected: team.tagIds,
        onChanged: (ids) => setTeamTags(ref, team.id, ids),
      );
    } else if (action == 'duplicate') {
      await duplicateTeam(ref, team.id);
    } else if (action == 'delete') {
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: const Text('Delete Team'),
          content: Text('Delete "${team.name}"? This cannot be undone.'),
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
      if (confirmed == true) {
        await deleteTeam(ref, team.id);
      }
    }
  }
}

// ── Create team dialog (name + optional format) ───────────────────────────────

class _CreateTeamDialog extends ConsumerStatefulWidget {
  const _CreateTeamDialog();

  @override
  ConsumerState<_CreateTeamDialog> createState() => _CreateTeamDialogState();
}

class _CreateTeamDialogState extends ConsumerState<_CreateTeamDialog> {
  final _ctrl = TextEditingController();
  GameFormat? _selectedFormat;
  bool _isBox = false;

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  Future<void> _pickFormat() async {
    final result = await showModalBottomSheet<GameFormat?>(
      context: context,
      isScrollControlled: true,
      builder: (_) => FormatPickerSheet(
        current: _selectedFormat?.id,
      ),
    );
    if (result == null) return; // dismissed
    setState(() {
      _selectedFormat = isFormatCleared(result) ? null : result;
    });
  }

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;

    final maxBoxSize =
        ref.watch(maxBoxSizeProvider).asData?.value ?? kDefaultMaxBoxSize;

    return AlertDialog(
      title: const Text('New Team'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // ── Team type toggle ────────────────────────────────────────────────
          SegmentedButton<bool>(
            segments: const [
              ButtonSegment(
                value: false,
                icon: Icon(Icons.groups_outlined),
                label: Text('Team'),
              ),
              ButtonSegment(
                value: true,
                icon: Icon(Icons.inventory_2_outlined),
                label: Text('Box'),
              ),
            ],
            selected: {_isBox},
            onSelectionChanged: (s) => setState(() => _isBox = s.first),
          ),
          const SizedBox(height: 4),
          Text(
            _isBox
                ? 'A box holds up to $maxBoxSize Pokémon.'
                : 'A team holds up to 6 Pokémon.',
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: Theme.of(context).colorScheme.onSurfaceVariant,
                ),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _ctrl,
            autofocus: true,
            decoration: InputDecoration(
              hintText: _isBox ? 'Box name' : 'Team name',
              border: const OutlineInputBorder(),
              isDense: true,
            ),
            textCapitalization: TextCapitalization.words,
            onSubmitted: (_) => _submit(),
          ),
          const SizedBox(height: 12),
          // Format selector
          InkWell(
            onTap: _pickFormat,
            borderRadius: BorderRadius.circular(8),
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
              decoration: BoxDecoration(
                border: Border.all(color: colorScheme.outline),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Row(
                children: [
                  const Icon(Icons.tune_outlined, size: 18),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      _selectedFormat?.name ?? 'No format',
                      style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                            color: _selectedFormat == null
                                ? colorScheme.onSurfaceVariant
                                : null,
                          ),
                    ),
                  ),
                  const Icon(Icons.chevron_right, size: 18),
                ],
              ),
            ),
          ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Cancel'),
        ),
        FilledButton(
          onPressed: _submit,
          child: const Text('Create'),
        ),
      ],
    );
  }

  void _submit() {
    Navigator.pop(context, (
      name: _ctrl.text.trim(),
      formatId: _selectedFormat?.id,
      isBox: _isBox,
    ));
  }
}

// ── Platform helpers ──────────────────────────────────────────────────────────

bool _isTouchPlatform() {
  if (kIsWeb) return false;
  return Platform.isAndroid || Platform.isIOS;
}

// ── Desktop refresh bar ───────────────────────────────────────────────────────

class _DesktopRefreshBar extends ConsumerWidget {
  final Future<void> Function() onRefresh;
  const _DesktopRefreshBar({required this.onRefresh});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final syncState = ref.watch(syncStateProvider);
    final isSyncing = syncState.status == SyncStatus.syncing;
    final colorScheme = Theme.of(context).colorScheme;

    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
      child: Row(
        children: [
          Icon(Icons.sync, size: 14, color: colorScheme.onSurfaceVariant),
          const SizedBox(width: 6),
          Text(
            'Pull-to-refresh unavailable on desktop',
            style: Theme.of(context).textTheme.labelSmall?.copyWith(
                  color: colorScheme.onSurfaceVariant,
                ),
          ),
          const Spacer(),
          TextButton.icon(
            onPressed: isSyncing ? null : onRefresh,
            icon: isSyncing
                ? SizedBox(
                    width: 12,
                    height: 12,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.refresh, size: 14),
            label: const Text('Sync now'),
            style: TextButton.styleFrom(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
              visualDensity: VisualDensity.compact,
            ),
          ),
        ],
      ),
    );
  }
}

// ── Team sprite row (6 mini sprites, or all filled slots for boxes) ───────────

class _TeamSpriteRow extends ConsumerWidget {
  final int teamId;
  final bool isBox;
  final String? formatLabel;
  const _TeamSpriteRow({required this.teamId, this.isBox = false, this.formatLabel});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final slotsAsync = ref.watch(teamSlotsProvider(teamId));
    final slots = slotsAsync.asData?.value ?? [];
    final colorScheme = Theme.of(context).colorScheme;

    const double width = 60.0;
    const double height = 50.0;
    final dpr = MediaQuery.devicePixelRatioOf(context);
    final cacheWidth = (width * dpr).round();
    final cacheHeight = (height * dpr).round();

    Widget buildEmpty() => Padding(
      padding: const EdgeInsets.only(right: 2),
      child: Icon(
        Icons.catching_pokemon,
        size: 36,
        color: colorScheme.onSurfaceVariant.withValues(alpha: 0.3),
      ),
    );

    final List<Widget> children;
    if (isBox) {
      final filled = slots.toList()..sort((a, b) => a.slot.compareTo(b.slot));
      children = filled.isEmpty
          ? List.generate(6, (_) => buildEmpty())
          : filled.map((s) => TeamSlotSprite(
              key: ValueKey(s.id),
              slot: s,
              formatLabel: formatLabel,
              width: width,
              height: height,
              cacheWidth: cacheWidth,
              cacheHeight: cacheHeight,
            )).toList();
    } else {
      final slotMap = {for (final s in slots) s.slot: s};
      children = List.generate(6, (i) {
        final slot = slotMap[i + 1];
        return slot == null
            ? buildEmpty()
            : TeamSlotSprite(
                key: ValueKey(slot.id),
                slot: slot,
                formatLabel: formatLabel,
                width: width,
                height: height,
                cacheWidth: cacheWidth,
                cacheHeight: cacheHeight,
              );
      });
    }

    return Padding(
      padding: const EdgeInsets.only(top: 4, bottom: 2),
      child: SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: Row(children: children),
      ),
    );
  }
}

// ── Team slot sprite (form-aware) ─────────────────────────────────────────────

/// A slot's team list icon at list-tile size, for dialogs that list slots
/// (box → team, move/copy). Form, Mega, G-Max and shiny aware, and the same
/// image the team list has already cached (#516).
class TeamSlotThumbnail extends StatelessWidget {
  final TeamSlot slot;
  final String? formatLabel;
  const TeamSlotThumbnail({
    super.key,
    required this.slot,
    required this.formatLabel,
  });

  // 38 + TeamSlotSprite's 2 px right padding = the 40 px leading slot.
  static const double _width = 38;
  static const double _height = 32;

  @override
  Widget build(BuildContext context) {
    final dpr = MediaQuery.devicePixelRatioOf(context);
    return SizedBox(
      width: 40,
      height: 40,
      child: Center(
        child: TeamSlotSprite(
          slot: slot,
          formatLabel: formatLabel,
          width: _width,
          height: _height,
          cacheWidth: (_width * dpr).round(),
          cacheHeight: (_height * dpr).round(),
        ),
      ),
    );
  }
}


/// Form-aware slot icon. Also used by the detail screen's Teams tab.
class TeamSlotSprite extends ConsumerWidget {
  final TeamSlot slot;
  final String? formatLabel;
  final double width;
  final double height;
  final int cacheWidth;
  final int cacheHeight;

  const TeamSlotSprite({
    super.key,
    required this.slot,
    required this.formatLabel,
    required this.width,
    required this.height,
    required this.cacheWidth,
    required this.cacheHeight,
  });

  // Whether this slot has an active form/transformation that needs extra data.
  bool get _hasActiveForm =>
      slot.formName != null || slot.isMegaEvolved ||
      (slot.hasGigantamax && slot.gigantamaxEnabled);

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final colorScheme = Theme.of(context).colorScheme;

    // Ensure Showdown format data is loaded; triggers rebuild when ready so
    // formatById returns the correct GameFormat instead of null.
    ref.watch(allFormatsProvider);

    final format = formatLabel != null
        ? ref.watch(formatServiceProvider).formatById(formatLabel!)
        : null;
    final mechanics = format?.mechanics;

    // Only watch varieties/forms when the slot has an active form — avoids
    // firing N×2 backend fetches for every slot on initial teams-screen load.
    // Both providers are now keepAlive so once loaded (e.g. from team_detail)
    // subsequent reads are instant from memory.
    if (_hasActiveForm) {
      return _SlotSpriteFormAware(
        slot: slot,
        format: format,
        mechanics: mechanics,
        width: width,
        height: height,
        cacheWidth: cacheWidth,
        cacheHeight: cacheHeight,
      );
    }

    // Base slot: resolved provider only (keepAlive, instant once loaded).
    final resolvedAsync =
        ref.watch(resolvedPokemonProvider((id: slot.pokemonId, gen: null)));
    final resolved = resolvedAsync.asData?.value;

    // Gender-diff species (Indeedee, Pyroar, Unfezant, …) have a dedicated
    // female icon — see CLAUDE.md "Female form URL pattern". Only species
    // with a real visual difference have iconFemale/gameFrontFemale
    // populated by the backend; falls through to the regular sprite for the
    // vast majority of female Pokémon that look identical to males.
    final isFemale = slot.gender == 'female';
    // No client-built URL as a last resort (#360, #453): it would be the only
    // entry while the provider loads and get fetched before the real icon.
    final spriteFallback =
        (isFemale ? resolved?.spriteUrls.gameFrontFemale : null) ??
            resolved?.spriteUrls.gameFront;

    // Static, icon-sized placeholder — same as _SlotSpriteFormAware's. Not a
    // spinner (#504): a team list loads ~100+ slots at once, and a spinner per
    // slot rebuilt every frame (plus its semantics node on Windows) took
    // ~40% of the UI isolate in profiling (#495).
    final placeholder = SizedBox(width: width, height: height);

    // Don't start any image request until the backend data is in (#453).
    if (resolvedAsync.isLoading && resolved == null) {
      return Padding(
        padding: const EdgeInsets.only(right: 2),
        child: placeholder,
      );
    }

    return Padding(
      padding: const EdgeInsets.only(right: 2),
      // Each icon URL expands to every PokeAPI icon folder (#327) before
      // falling back to the full-size game sprite.
      child: FallbackNetworkImage(
        urls: [
          // Shiny slots try the shiny box icons first (female, then
          // regular) and fall back to the non-shiny chain (#334).
          if (slot.isShiny) ...[
            if (isFemale) ?resolved?.spriteUrls.iconFemaleShiny,
            ?resolved?.spriteUrls.iconShiny,
          ],
          // Female slots try female → male per icon folder, so a missing
          // female icon falls back to the same game's male icon first.
          ...genderedIconUrlCandidates(
            female: isFemale ? resolved?.spriteUrls.iconFemale : null,
            male: resolved?.spriteUrls.icon,
          ),
          ?spriteFallback,
        ],
        width: width,
        height: height,
        fit: BoxFit.contain,
        scale: IconScale.fill,
        memCacheWidth: cacheWidth,
        memCacheHeight: cacheHeight,
        placeholder: (_) => placeholder,
        errorWidget: (_) => Icon(
          Icons.catching_pokemon,
          size: 60,
          color: colorScheme.onSurfaceVariant.withValues(alpha: 0.3),
        ),
      ),
    );
  }
}

// ── Slot sprite — form-aware variant ─────────────────────────────────────────

/// Used by [TeamSlotSprite] only when the slot has an active form/transformation.
/// Separated into its own widget so `ref.watch` for varieties/forms is only
/// called for slots that actually need them.
///
/// Varieties and forms are fetched with gen=null so the cache key is stable
/// across all teams/formats. Icon URLs are gen-agnostic; variety flags
/// (isMega, associatedItem, etc.) are the same for all gens.
class _SlotSpriteFormAware extends ConsumerWidget {
  final TeamSlot slot;
  final GameFormat? format;
  final GenerationMechanics? mechanics;
  final double width;
  final double height;
  final int cacheWidth;
  final int cacheHeight;

  const _SlotSpriteFormAware({
    required this.slot,
    required this.format,
    required this.mechanics,
    required this.width,
    required this.height,
    required this.cacheWidth,
    required this.cacheHeight,
  });

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final colorScheme = Theme.of(context).colorScheme;

    // gen: null keeps the cache key stable across formats — icon URLs and
    // variety flags are the same regardless of gen.
    final resolvedAsync =
        ref.watch(resolvedPokemonProvider((id: slot.pokemonId, gen: null)));
    final varietiesAsync =
        ref.watch(pokemonVarietiesProvider((id: slot.pokemonId, gen: null)));
    final formsAsync =
        ref.watch(pokemonFormsProvider((id: slot.pokemonId, gen: null)));
    final resolved = resolvedAsync.asData?.value;
    final varietiesData = varietiesAsync.asData?.value;
    final formsData = formsAsync.asData?.value;

    // Wait for every source the active sprite can come from before starting
    // an image request, so the base icon isn't fetched first and then
    // swapped for the form's (#453). A failed provider stops the wait.
    bool pending(AsyncValue<Object?> a) => a.isLoading && !a.hasValue;
    if (pending(resolvedAsync) || pending(varietiesAsync) || pending(formsAsync)) {
      return Padding(
        padding: const EdgeInsets.only(right: 2),
        child: SizedBox(width: width, height: height),
      );
    }

    final cosmeticForms = resolved?.cosmeticForms ?? [];
    final slotMoves = [slot.move1, slot.move2, slot.move3, slot.move4];

    final megaVariety = (mechanics?.hasMegaStone == true && slot.isMegaEvolved)
        ? varietiesData?.where((v) {
            if (v.isMega != true) return false;
            if (v.associatedItem != null &&
                slot.heldItemName == v.associatedItem) { return true; }
            if (v.associatedMove != null &&
                slotMoves.contains(v.associatedMove)) { return true; }
            return false;
          }).firstOrNull
        : null;

    final isCosmeticForm =
        slot.formName != null && cosmeticForms.any((f) => f.name == slot.formName);
    final formVariety = (slot.formName != null && !isCosmeticForm)
        ? varietiesData?.where((v) => v.name == slot.formName).firstOrNull
        : null;

    // The `-gmax` variety of the active battle form or the base Pokémon
    // (#515). No format means no restriction, as in slot config.
    final gmaxVariety = (mechanics == null || mechanics!.hasGigantamax) &&
            slot.hasGigantamax &&
            slot.gigantamaxEnabled
        ? gmaxVarietyFor(varietiesData, formVariety?.name ?? resolved?.name)
        : null;
    final cosmeticFullSprite = isCosmeticForm
        ? formsData?.where((fd) => fd.name == slot.formName).firstOrNull
        : null;

    // Active sprite source: GMax > Mega > variety form > cosmetic form > base.
    final activeSpriteSource = gmaxVariety?.spriteUrls
        ?? megaVariety?.spriteUrls
        ?? formVariety?.spriteUrls
        ?? cosmeticFullSprite?.spriteUrls
        ?? resolved?.spriteUrls;

    final iconUrl = activeSpriteSource?.icon;
    final spriteFallback = activeSpriteSource?.gameFront;

    // Build image at a given scale — same URL so HTTP cache is shared.
    // Each icon URL expands to every PokeAPI icon folder (#327) — G-Max
    // icons only exist in Sword/Shield, Megas only in gen VII.
    Widget buildImage(double scale) => FallbackNetworkImage(
          urls: [
            // Shiny box icon of the active form first (#334).
            if (slot.isShiny) ?activeSpriteSource?.iconShiny,
            ...iconUrlCandidates(iconUrl),
            ?spriteFallback,
          ],
          width: width * scale,
          height: height * scale,
          fit: BoxFit.contain,
          scale: IconScale.fill,
          memCacheWidth: (cacheWidth * scale).round(),
          memCacheHeight: (cacheHeight * scale).round(),
          placeholder: (_) =>
              SizedBox(width: width * scale, height: height * scale),
          errorWidget: (_) => Icon(
            Icons.catching_pokemon,
            size: 60,
            color: colorScheme.onSurfaceVariant.withValues(alpha: 0.3),
          ),
        );

    Widget child;
    if (gmaxVariety != null) {
      // GMax — magenta/red aura: blurred + colored copies stacked behind the sprite.
      child = Stack(
        alignment: Alignment.center,
        clipBehavior: Clip.none,
        children: [
          ImageFiltered(
            imageFilter: ImageFilter.blur(sigmaX: 10, sigmaY: 10),
            child: ColorFiltered(
              colorFilter:
                  const ColorFilter.mode(Color(0x99FF0000), BlendMode.srcIn),
              child: buildImage(1.35),
            ),
          ),
          ImageFiltered(
            imageFilter: ImageFilter.blur(sigmaX: 5, sigmaY: 5),
            child: ColorFiltered(
              colorFilter:
                  const ColorFilter.mode(Color(0xCCE91E8C), BlendMode.srcIn),
              child: buildImage(1.18),
            ),
          ),
          buildImage(1.0),
        ],
      );
    } else if (megaVariety != null) {
      // Mega — rainbow glow: sweep-gradient + blurred copy behind the sprite.
      child = Stack(
        alignment: Alignment.center,
        clipBehavior: Clip.none,
        children: [
          ImageFiltered(
            imageFilter: ImageFilter.blur(sigmaX: 5, sigmaY: 5),
            child: ShaderMask(
              shaderCallback: (bounds) => const SweepGradient(colors: [
                Color(0xFFFF0000), Color(0xFFFF8800), Color(0xFFFFFF00),
                Color(0xFF00FF00), Color(0xFF0000FF), Color(0xFF8800FF),
                Color(0xFFFF0000),
              ]).createShader(bounds),
              blendMode: BlendMode.srcIn,
              child: buildImage(1.2),
            ),
          ),
          buildImage(1.0),
        ],
      );
    } else {
      child = buildImage(1.0);
    }

    return Padding(
      padding: const EdgeInsets.only(right: 2),
      child: child,
    );
  }
}

// ── Move to folder bottom sheet ───────────────────────────────────────────────

/// Lists all folders + Ungrouped. Returns `(folderId, confirmed: true)` on
/// selection, or null on dismiss.
class _MoveFolderSheet extends StatelessWidget {
  final List<TeamFolder> folders;
  final int? currentFolderId;

  const _MoveFolderSheet({
    required this.folders,
    required this.currentFolderId,
  });

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    return SafeArea(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
            child: Text(
              'Move to…',
              style: Theme.of(context)
                  .textTheme
                  .titleMedium
                  ?.copyWith(fontWeight: FontWeight.bold),
            ),
          ),
          const Divider(height: 1),
          ListTile(
            leading: Icon(Icons.inbox_outlined,
                color: currentFolderId == null
                    ? colorScheme.primary
                    : colorScheme.onSurfaceVariant),
            title: const Text('Ungrouped'),
            trailing: currentFolderId == null
                ? Icon(Icons.check, color: colorScheme.primary)
                : null,
            enabled: currentFolderId != null,
            onTap: currentFolderId == null
                ? null
                : () => Navigator.pop(
                    context, (folderId: null as int?, confirmed: true)),
          ),
          if (folders.isNotEmpty) const Divider(height: 1),
          ...folders.map((f) => ListTile(
                leading: Icon(Icons.folder_outlined,
                    color: currentFolderId == f.id
                        ? colorScheme.primary
                        : colorScheme.onSurfaceVariant),
                title: Text(f.name),
                trailing: currentFolderId == f.id
                    ? Icon(Icons.check, color: colorScheme.primary)
                    : null,
                enabled: currentFolderId != f.id,
                onTap: currentFolderId == f.id
                    ? null
                    : () => Navigator.pop(
                        context, (folderId: f.id as int?, confirmed: true)),
              )),
          const SizedBox(height: 8),
        ],
      ),
    );
  }
}
