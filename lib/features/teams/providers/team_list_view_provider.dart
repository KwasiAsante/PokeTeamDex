import 'dart:async';
import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/database/database_providers.dart';
import 'package:poke_team_dex/features/teams/providers/tags_provider.dart';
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

  /// Grouped under tag-name headers ("Untagged" last), teams by name. A team
  /// shows under each of its own and its folder's tags (#464).
  tags,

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

  /// Tag ids to show; a `null` entry means "Untagged". Empty = all. A team
  /// matches a tag if it or its folder has it (#464).
  final Set<int?> tagIds;

  final TeamKindFilter kind;
  final TeamListSort sort;
  final bool ascending;

  const TeamListView({
    this.query = '',
    this.folderIds = const {},
    this.formatIds = const {},
    this.tagIds = const {},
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
      tagIds.isNotEmpty ||
      kind != TeamKindFilter.all;

  /// The default view: folder order, no search, no filter. Drag reordering
  /// is only offered here.
  bool get isDefault => !isNarrowed && sort == TeamListSort.folder && ascending;

  /// True when everything but the search text matches [other].
  bool sameFilters(TeamListView other) =>
      kind == other.kind &&
      sort == other.sort &&
      ascending == other.ascending &&
      folderIds.length == other.folderIds.length &&
      folderIds.containsAll(other.folderIds) &&
      formatIds.length == other.formatIds.length &&
      formatIds.containsAll(other.formatIds) &&
      tagIds.length == other.tagIds.length &&
      tagIds.containsAll(other.tagIds);

  /// Filters and sort as JSON for "Remember team list view" (#461). The
  /// search text is left out so the screen doesn't reopen looking empty.
  String toJson() => jsonEncode({
        'folderIds': folderIds.toList(),
        'formatIds': formatIds.toList(),
        'tagIds': tagIds.toList(),
        'kind': kind.name,
        'sort': sort.name,
        'ascending': ascending,
      });

  /// Parses [toJson] output; null if it isn't valid. Unknown values fall
  /// back to the defaults.
  static TeamListView? fromJson(String source) {
    try {
      final m = jsonDecode(source);
      if (m is! Map<String, dynamic>) return null;
      T byName<T extends Enum>(List<T> values, Object? name, T fallback) =>
          values.where((v) => v.name == name).firstOrNull ?? fallback;
      return TeamListView(
        folderIds: {
          for (final id in (m['folderIds'] as List? ?? const []))
            if (id == null || id is int) id as int?,
        },
        formatIds: {
          for (final id in (m['formatIds'] as List? ?? const []))
            if (id == null || id is String) id as String?,
        },
        tagIds: {
          for (final id in (m['tagIds'] as List? ?? const []))
            if (id == null || id is int) id as int?,
        },
        kind: byName(TeamKindFilter.values, m['kind'], TeamKindFilter.all),
        sort: byName(TeamListSort.values, m['sort'], TeamListSort.folder),
        ascending: m['ascending'] is bool ? m['ascending'] as bool : true,
      );
    } on FormatException {
      return null;
    } on TypeError {
      return null; // valid JSON of the wrong shape
    }
  }

  TeamListView copyWith({
    String? query,
    Set<int?>? folderIds,
    Set<String?>? formatIds,
    Set<int?>? tagIds,
    TeamKindFilter? kind,
    TeamListSort? sort,
    bool? ascending,
  }) => TeamListView(
    query: query ?? this.query,
    folderIds: folderIds ?? this.folderIds,
    formatIds: formatIds ?? this.formatIds,
    tagIds: tagIds ?? this.tagIds,
    kind: kind ?? this.kind,
    sort: sort ?? this.sort,
    ascending: ascending ?? this.ascending,
  );
}

class TeamListViewNotifier extends Notifier<TeamListView> {
  /// How long to wait after the last change before saving the view.
  static const saveDebounce = Duration(milliseconds: 300);

  Timer? _saveTimer;

  /// Mirrors the "Remember team list view" setting. Read once on load;
  /// [setRemember] is the only writer of that setting, so it updates this
  /// directly instead of watching the stream (which could deliver a stale
  /// value after a toggle).
  bool _remember = false;
  bool _rememberSetLocally = false;
  bool _changedByUser = false;

  @override
  TeamListView build() {
    ref.onDispose(() => _saveTimer?.cancel());
    // A tag deleted (here or by sync) drops out of the filter, so the list
    // doesn't sit empty filtering by a tag that no longer exists.
    ref.listen(tagsProvider, (_, next) {
      final tags = next.asData?.value;
      if (tags == null || state.tagIds.isEmpty) return;
      final ids = tags.map((t) => t.id).toSet();
      final kept =
          state.tagIds.where((id) => id == null || ids.contains(id)).toSet();
      if (kept.length != state.tagIds.length) {
        state = state.copyWith(tagIds: kept);
      }
    });
    listenSelf((previous, next) {
      if (_remember && previous != null && !next.sameFilters(previous)) {
        _scheduleSave();
      }
    });
    _loadSaved();
    return const TeamListView();
  }

  /// Restores the saved filters and sort when "Remember team list view" is
  /// on (#461). Folder and tag ids that no longer exist are dropped. Skipped if the
  /// user changed the view before the load finished.
  Future<void> _loadSaved() async {
    final config = ref.read(appConfigRepositoryProvider);
    final remember = await config.getRememberTeamListView();
    if (!ref.mounted || _rememberSetLocally) return;
    _remember = remember;
    if (!remember) return;
    final json = await config.getTeamListView();
    final folders = await ref.read(teamFolderRepositoryProvider).getAll();
    final tags = await ref.read(tagRepositoryProvider).getAll();
    if (!ref.mounted || _changedByUser || json == null) return;
    final saved = TeamListView.fromJson(json);
    if (saved == null) return;
    final folderIds = folders.map((f) => f.id).toSet();
    final tagIds = tags.map((t) => t.id).toSet();
    state = saved.copyWith(
      query: state.query,
      folderIds: saved.folderIds
          .where((id) => id == null || folderIds.contains(id))
          .toSet(),
      tagIds:
          saved.tagIds.where((id) => id == null || tagIds.contains(id)).toSet(),
    );
  }

  void _scheduleSave() {
    _saveTimer?.cancel();
    _saveTimer = Timer(saveDebounce, _saveNow);
  }

  Future<void> _saveNow() async {
    _saveTimer?.cancel();
    _saveTimer = null;
    if (!ref.mounted || !_remember) return;
    await ref.read(appConfigRepositoryProvider).setTeamListView(state.toJson());
  }

  /// Turns "Remember team list view" on or off. On saves the current view
  /// right away; off clears the saved one.
  Future<void> setRemember(bool value) async {
    _remember = value;
    _rememberSetLocally = true;
    final config = ref.read(appConfigRepositoryProvider);
    await config.setRememberTeamListView(value);
    if (value) {
      await _saveNow();
    } else {
      _saveTimer?.cancel();
      await config.clearTeamListView();
    }
  }

  void _set(TeamListView next) {
    _changedByUser = true;
    state = next;
  }

  void setQuery(String query) => _set(state.copyWith(query: query));

  void setFolderIds(Set<int?> ids) => _set(state.copyWith(folderIds: ids));

  void setFormatIds(Set<String?> ids) => _set(state.copyWith(formatIds: ids));

  void setTagIds(Set<int?> ids) => _set(state.copyWith(tagIds: ids));

  void setKind(TeamKindFilter kind) => _set(state.copyWith(kind: kind));

  /// Picks a sort field. Picking a new field resets the direction to that
  /// field's default; picking the current one again flips it.
  void setSort(TeamListSort sort) {
    if (sort == state.sort) {
      _set(state.copyWith(ascending: !state.ascending));
    } else {
      _set(state.copyWith(sort: sort, ascending: sort.defaultAscending));
    }
  }

  void setAscending(bool ascending) =>
      _set(state.copyWith(ascending: ascending));

  /// Back to the default view, search text included.
  void reset() => _set(const TeamListView());
}

final teamListViewProvider =
    NotifierProvider<TeamListViewNotifier, TeamListView>(
      TeamListViewNotifier.new,
    );

// ── Derived sections ──────────────────────────────────────────────────────────

/// One block of the team list: a folder, the ungrouped teams, a format or
/// tag group, or (for flat sorts) the whole list.
class TeamListSection {
  /// The folder, for folder sections.
  final TeamFolder? folder;

  /// The tag, for tag groups other than "Untagged".
  final Tag? tag;

  /// True for the "Ungrouped" block under the folder sorts.
  final bool isUngrouped;

  /// Header text for format and tag groups; null for folder, ungrouped and
  /// flat sections.
  final String? title;

  final List<Team> teams;

  const TeamListSection({
    this.folder,
    this.tag,
    this.isUngrouped = false,
    this.title,
    required this.teams,
  });
}

/// Label used for teams with no format, in the format sort and filter.
const kNoFormatLabel = 'No format';

/// Label used for teams with no tags, in the tag sort and filter.
const kUntaggedLabel = 'Untagged';

/// Builds the visible sections for [view]. Pure so it can be unit tested.
///
/// [formatName] maps a format id to its display name; sorting and grouping
/// by format use the display name, not the raw id.
///
/// A team's tags for filtering and grouping are its own plus its folder's;
/// ids of tags not in [tags] are ignored.
List<TeamListSection> buildTeamListSections({
  required List<TeamFolder> folders,
  required List<Team> teams,
  required TeamListView view,
  required String Function(String formatId) formatName,
  List<Tag> tags = const [],
}) {
  final query = view.query.trim().toLowerCase();
  final folderById = {for (final f in folders) f.id: f};
  final tagById = {for (final t in tags) t.id: t};

  Set<int> tagsOf(Team t) => {
        for (final id in [...t.tagIds, ...?folderById[t.folderId]?.tagIds])
          if (tagById.containsKey(id)) id,
      };

  bool matches(Team t) {
    // A team whose folder no longer exists locally counts as ungrouped.
    final folderId = folderById.containsKey(t.folderId) ? t.folderId : null;
    if (view.folderIds.isNotEmpty && !view.folderIds.contains(folderId)) {
      return false;
    }
    if (view.formatIds.isNotEmpty && !view.formatIds.contains(t.formatLabel)) {
      return false;
    }
    if (view.tagIds.isNotEmpty) {
      final own = tagsOf(t);
      final hit = own.isEmpty
          ? view.tagIds.contains(null)
          : own.any(view.tagIds.contains);
      if (!hit) return false;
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

    case TeamListSort.tags:
      // With a tag filter on, only the picked tags get groups: a team that
      // matched on one tag shouldn't also show under its others.
      bool shown(int? id) => view.tagIds.isEmpty || view.tagIds.contains(id);
      final byTag = <int, List<Team>>{};
      final untagged = <Team>[];
      for (final t in visible) {
        final own = tagsOf(t);
        if (own.isEmpty) {
          if (shown(null)) untagged.add(t);
          continue;
        }
        for (final id in own) {
          if (shown(id)) byTag.putIfAbsent(id, () => []).add(t);
        }
      }
      final groupTags = [for (final id in byTag.keys) tagById[id]!]
        ..sort((a, b) {
          final c = a.name.toLowerCase().compareTo(b.name.toLowerCase());
          return dir * (c != 0 ? c : a.id.compareTo(b.id));
        });
      return [
        for (final tag in groupTags)
          TeamListSection(
            tag: tag,
            title: tag.name,
            teams: byTag[tag.id]!..sort(byName),
          ),
        if (untagged.isNotEmpty)
          TeamListSection(title: kUntaggedLabel, teams: untagged..sort(byName)),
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
  final tags = ref.watch(tagsProvider).asData?.value ?? const <Tag>[];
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
      tags: tags,
    ),
  );
});
