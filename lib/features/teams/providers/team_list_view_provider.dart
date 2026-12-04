import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/features/teams/providers/teams_provider.dart';
import 'package:poke_team_dex/services/format/format_providers.dart';

// ── View state ────────────────────────────────────────────────────────────────

/// Which kind of team to show.
enum TeamKindFilter { all, teams, boxes }

/// How the team list is ordered and grouped.
enum TeamListSort {
  /// Folders in their manual order, teams in their manual order (default).
  folder,

  /// Folders by name, teams in their manual order inside each folder.
  folderName,

  /// One flat list by team name; each tile shows its folder as a caption.
  name,

  /// Grouped under format-name headers ("No format" last), teams by name.
  format,

  /// One flat list by last-updated time.
  updated;

  /// The direction a sort starts in when picked: newest first for
  /// [updated], A→Z / manual order for the rest.
  bool get defaultAscending => this != TeamListSort.updated;

  /// Flat sorts show every team in one list with a folder caption.
  bool get isFlat => this == TeamListSort.name || this == TeamListSort.updated;
}

/// Search, filter and sort state for the team list (#460).
class TeamListView {
  /// Case-insensitive substring matched against team and folder names.
  final String query;

  /// Folder ids to show; a `null` entry means "No folder". Empty = all.
  final Set<int?> folderIds;

  /// Format ids to show; a `null` entry means "No format". Empty = all.
  final Set<String?> formatIds;

  final TeamKindFilter kind;
  final TeamListSort sort;
  final bool ascending;

  const TeamListView({
    this.query = '',
    this.folderIds = const {},
    this.formatIds = const {},
    this.kind = TeamKindFilter.all,
    this.sort = TeamListSort.folder,
    this.ascending = true,
  });

  bool get hasQuery => query.trim().isNotEmpty;

  /// True when any search text or filter narrows the list.
  bool get isNarrowed =>
      hasQuery ||
      folderIds.isNotEmpty ||
      formatIds.isNotEmpty ||
      kind != TeamKindFilter.all;

  /// The default view: folder order, no search, no filter. Drag reordering
  /// is only offered here.
  bool get isDefault => !isNarrowed && sort == TeamListSort.folder && ascending;

  TeamListView copyWith({
    String? query,
    Set<int?>? folderIds,
    Set<String?>? formatIds,
    TeamKindFilter? kind,
    TeamListSort? sort,
    bool? ascending,
  }) => TeamListView(
    query: query ?? this.query,
    folderIds: folderIds ?? this.folderIds,
    formatIds: formatIds ?? this.formatIds,
    kind: kind ?? this.kind,
    sort: sort ?? this.sort,
    ascending: ascending ?? this.ascending,
  );
}

class TeamListViewNotifier extends Notifier<TeamListView> {
  @override
  TeamListView build() => const TeamListView();

  void setQuery(String query) => state = state.copyWith(query: query);

  void setFolderIds(Set<int?> ids) => state = state.copyWith(folderIds: ids);

  void setFormatIds(Set<String?> ids) => state = state.copyWith(formatIds: ids);

  void setKind(TeamKindFilter kind) => state = state.copyWith(kind: kind);

  /// Picks a sort field. Picking a new field resets the direction to that
  /// field's default; picking the current one again flips it.
  void setSort(TeamListSort sort) {
    if (sort == state.sort) {
      state = state.copyWith(ascending: !state.ascending);
    } else {
      state = state.copyWith(sort: sort, ascending: sort.defaultAscending);
    }
  }

  void setAscending(bool ascending) =>
      state = state.copyWith(ascending: ascending);

  /// Back to the default view, search text included.
  void reset() => state = const TeamListView();
}

final teamListViewProvider =
    NotifierProvider<TeamListViewNotifier, TeamListView>(
      TeamListViewNotifier.new,
    );

// ── Derived sections ──────────────────────────────────────────────────────────

/// One block of the team list: a folder, the ungrouped teams, a format
/// group, or (for flat sorts) the whole list.
class TeamListSection {
  /// The folder, for folder sections.
  final TeamFolder? folder;

  /// True for the "Ungrouped" block under the folder sorts.
  final bool isUngrouped;

  /// Header text for format groups; null for folder, ungrouped and flat
  /// sections.
  final String? title;

  final List<Team> teams;

  const TeamListSection({
    this.folder,
    this.isUngrouped = false,
    this.title,
    required this.teams,
  });
}

/// Label used for teams with no format, in the format sort and filter.
const kNoFormatLabel = 'No format';

/// Builds the visible sections for [view]. Pure so it can be unit tested.
///
/// [formatName] maps a format id to its display name; sorting and grouping
/// by format use the display name, not the raw id.
List<TeamListSection> buildTeamListSections({
  required List<TeamFolder> folders,
  required List<Team> teams,
  required TeamListView view,
  required String Function(String formatId) formatName,
}) {
  final query = view.query.trim().toLowerCase();
  final folderById = {for (final f in folders) f.id: f};

  bool matches(Team t) {
    // A team whose folder no longer exists locally counts as ungrouped.
    final folderId = folderById.containsKey(t.folderId) ? t.folderId : null;
    if (view.folderIds.isNotEmpty && !view.folderIds.contains(folderId)) {
      return false;
    }
    if (view.formatIds.isNotEmpty && !view.formatIds.contains(t.formatLabel)) {
      return false;
    }
    switch (view.kind) {
      case TeamKindFilter.all:
        break;
      case TeamKindFilter.teams:
        if (t.isBox) return false;
      case TeamKindFilter.boxes:
        if (!t.isBox) return false;
    }
    if (query.isNotEmpty) {
      final folderName = folderById[folderId]?.name.toLowerCase() ?? '';
      if (!t.name.toLowerCase().contains(query) &&
          !folderName.contains(query)) {
        return false;
      }
    }
    return true;
  }

  final visible = teams.where(matches).toList();
  final dir = view.ascending ? 1 : -1;

  int byName(Team a, Team b) {
    final c = a.name.toLowerCase().compareTo(b.name.toLowerCase());
    return c != 0 ? c : a.id.compareTo(b.id);
  }

  int byManualOrder(Team a, Team b) {
    final c = a.sortOrder.compareTo(b.sortOrder);
    return c != 0 ? c : a.id.compareTo(b.id);
  }

  switch (view.sort) {
    case TeamListSort.folder:
    case TeamListSort.folderName:
      final orderedFolders = [...folders];
      if (view.sort == TeamListSort.folderName) {
        orderedFolders.sort((a, b) {
          final c = a.name.toLowerCase().compareTo(b.name.toLowerCase());
          return c != 0 ? c : a.id.compareTo(b.id);
        });
      } else {
        orderedFolders.sort((a, b) {
          final c = a.sortOrder.compareTo(b.sortOrder);
          return c != 0 ? c : a.id.compareTo(b.id);
        });
      }
      final folderSections = <TeamListSection>[];
      for (final folder in orderedFolders) {
        if (view.folderIds.isNotEmpty && !view.folderIds.contains(folder.id)) {
          continue;
        }
        final inFolder = visible.where((t) => t.folderId == folder.id).toList()
          ..sort(byManualOrder);
        // Empty folders are shown in an unfiltered view (so "tap + to add"
        // still works) and hidden while a search or filter is active.
        if (inFolder.isEmpty && view.isNarrowed) continue;
        folderSections.add(TeamListSection(folder: folder, teams: inFolder));
      }
      final ungrouped =
          visible.where((t) => !folderById.containsKey(t.folderId)).toList()
            ..sort(byManualOrder);
      return [
        ...(view.ascending ? folderSections : folderSections.reversed),
        if (ungrouped.isNotEmpty)
          TeamListSection(isUngrouped: true, teams: ungrouped),
      ];

    case TeamListSort.name:
      visible.sort((a, b) => dir * byName(a, b));
      return visible.isEmpty ? const [] : [TeamListSection(teams: visible)];

    case TeamListSort.updated:
      visible.sort((a, b) {
        final c = a.updatedAt.compareTo(b.updatedAt);
        return dir * (c != 0 ? c : byName(a, b));
      });
      return visible.isEmpty ? const [] : [TeamListSection(teams: visible)];

    case TeamListSort.format:
      final groups = <String, List<Team>>{};
      final noFormat = <Team>[];
      for (final t in visible) {
        if (t.formatLabel == null) {
          noFormat.add(t);
        } else {
          groups.putIfAbsent(formatName(t.formatLabel!), () => []).add(t);
        }
      }
      final names = groups.keys.toList()
        ..sort((a, b) => dir * a.toLowerCase().compareTo(b.toLowerCase()));
      return [
        for (final name in names)
          TeamListSection(title: name, teams: groups[name]!..sort(byName)),
        if (noFormat.isNotEmpty)
          TeamListSection(title: kNoFormatLabel, teams: noFormat..sort(byName)),
      ];
  }
}

/// The team list as the screen shows it: [allTeamsProvider] and
/// [foldersProvider] run through [teamListViewProvider].
final filteredTeamListProvider = Provider<AsyncValue<List<TeamListSection>>>((
  ref,
) {
  final foldersAsync = ref.watch(foldersProvider);
  final teamsAsync = ref.watch(allTeamsProvider);
  final view = ref.watch(teamListViewProvider);
  // Rebuild once format data loads so names replace raw ids.
  ref.watch(allFormatsProvider);
  final formats = ref.watch(formatServiceProvider);

  if (foldersAsync.hasError) {
    return AsyncValue.error(foldersAsync.error!, foldersAsync.stackTrace!);
  }
  if (teamsAsync.hasError) {
    return AsyncValue.error(teamsAsync.error!, teamsAsync.stackTrace!);
  }
  final folders = foldersAsync.asData?.value;
  final teams = teamsAsync.asData?.value;
  if (folders == null || teams == null) return const AsyncValue.loading();

  return AsyncValue.data(
    buildTeamListSections(
      folders: folders,
      teams: teams,
      view: view,
      formatName: (id) => formats.formatById(id)?.name ?? id,
    ),
  );
});
