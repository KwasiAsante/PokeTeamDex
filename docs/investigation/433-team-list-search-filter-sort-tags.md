# Investigation: Team List Search, Filter, Sort and Tags

**Issue:** [#433](https://github.com/KwasiAsante/PokeTeamDex/issues/433)  
**Branch:** `investigation/team-list-search-filter-sort-tags`  
**Status:** Investigation complete, ready for implementation

---

## 0. Summary

The team list (`lib/features/teams/presentation/teams_screen.dart`) shows every folder (reorderable) followed by the ungrouped teams (reorderable). It has no search, filter or sort, so it gets hard to use as the number of teams grows.

The work splits into two parts:

- **Part A: view controls.** Search, filter and sort run on the client, using fields that already exist (name, folder, format, box flag). No schema or sync changes. Includes an opt-in setting that remembers the view between sessions.
- **Part B: tags.** A new synced entity. Tags can be put on teams and on folders, and Part A's filter and sort gain tag options.

| Decision | Choice |
|---|---|
| Remember filter/sort between sessions | Settings toggle **"Remember team list view"**, off by default. When on, the view state is saved to `AppConfigs` (local only, never synced). |
| Tags sync across devices | **Yes.** New `tags` entity in the sync contract. |
| Tag assignment storage | A `tag_ids` list on `teams` and `team_folders` (Postgres `INTEGER[]`, Drift JSON text), synced through the existing team and folder ops. No junction tables (see §3.2). |
| Tag namespace | One tag pool per user, shared by teams and folders. |
| Folder tags in filtering | A team matches a tag filter if **the team or its folder** has the tag. |
| Sort by team name | Flat list with a **small folder caption** on each tile (see §3.4). |
| Manual reorder | Drag reordering is available only in the default view: folder order, no search, no filter. |

---

## 1. Current State

### 1.1 Screen

| Piece | Location | Notes |
|---|---|---|
| `TeamsScreen` | `teams_screen.dart:34` | AppBar with sync/actions; body is `_TeamsList` |
| `_TeamsList` | `teams_screen.dart:207` | `CustomScrollView`: `SliverReorderableList` of folders, then an "Ungrouped" drop target, then a `SliverReorderableList` of ungrouped teams |
| `_FolderSection` | `teams_screen.dart:366` | Collapsible folder; watches `teamsByFolderProvider(folder.id)`; its own `ReorderableListView` |
| `_TeamTile` | `teams_screen.dart:773` | Name, sprite row, format subtitle (`formatServiceProvider.formatById(formatLabel).name`), sync badges, drag handle / move buttons on wide layouts |

### 1.2 Data

| Provider | Source |
|---|---|
| `foldersProvider` | `teamFolderRepository.watchAll()` |
| `allTeamsProvider` | `teamRepository.watchAll()` |
| `teamsByFolderProvider(id)` | `teamRepository.watchByFolder(id)` |

Fields that can be filtered or sorted today (`lib/database/tables/teams_table.dart`, `team_folders_table.dart`): team `name`, `folderId`, `formatLabel` (a format **id**, shown through `formatById(...).name`), `isBox`, `sortOrder`, `createdAt`, `updatedAt`; folder `name`, `sortOrder`.

### 1.3 Existing patterns to reuse

- **Search + filter chips:** `pokedex_screen.dart` (`_SearchBar` using `SearchBar`, `FilterChip`s, a modal filter sheet) with state in `pokedexFilterProvider` (`pokemon_list_provider.dart:26`), and a derived filtered/sorted provider.
- **Local settings:** `AppConfigRepository` (`lib/database/repositories/app_config_repository.dart`) key/value with `watchX`/`setX` pairs, exposed as `StreamProvider`s in `database_providers.dart` (e.g. `maxBoxSizeProvider`). `AppConfigs` is documented as never synced, which fits a per-device view preference.

### 1.4 Sync path (for Part B)

- Client push: `_buildOp` in `lib/services/sync/sync_service.dart` (`team_folder:*`, `team:*`, `pokemon_instance:*`, `team_slot:*`). Create-ordering uses `creatingFolderIds` / `creatingTeamIds` sets and `*_client_local_id` references, e.g. `folder_client_local_id` when a team references a folder created in the same batch (`sync_service.dart:313-370`).
- Optional update fields use the `update_<field>` flag pattern (`update_folder`, `update_sort_order`, `update_is_box`).
- Pull: `_pull` merges `folders → teams → instances → slots` in one transaction (`sync_service.dart:520-545`).
- Backend: `backend/app/models/team.py`, `backend/app/schemas/team.py`, `backend/app/routers/sync.py` (`/sync/pull`, `/sync/push`), latest Alembic revision `0010_add_catalog_cache`.

---

## 2. Part A: Search, Filter, Sort

### 2.1 State

New `TeamListView` value class plus `teamListViewProvider` (Notifier) in `lib/features/teams/providers/team_list_view_provider.dart`:

```dart
class TeamListView {
  final String query;               // case-insensitive substring on team name (and folder name)
  final Set<int?> folderIds;        // null entry = "No folder"; empty = all
  final Set<String?> formatIds;     // null entry = "No format"; empty = all
  final Set<int> tagIds;            // Part B; empty = all
  final TeamKindFilter kind;        // all | teams | boxes
  final TeamListSort sort;          // folder (default) | name | format | tags | updated
  final bool ascending;
}
```

A derived `filteredTeamListProvider` combines `foldersProvider`, `allTeamsProvider` and the view, and returns a list of display sections:

- **`sort == folder`:** folders in their order (or by folder name A→Z / Z→A when the user explicitly picks "Folder name"), each holding its matching teams, then Ungrouped. Folders with no matching teams are hidden while a search or filter is active.
- **`sort == name`:** one flat list; each tile carries its folder name for the caption (§3.4).
- **`sort == format`:** grouped under a format-name header ("No format" last), teams by name inside.
- **`sort == tags`** (Part B): grouped by tag name; a team with several tags appears under each; "Untagged" last.

Format sorting and grouping use the **display name** from `formatServiceProvider`, not the raw id.

### 2.2 UI

- A `SearchBar` under the AppBar (same component as the Pokédex) with a clear button.
- A filter/sort row: a "Sort" chip opening a sheet (sort field + asc/desc toggle), and `FilterChip`s for Folder, Format, Kind, and Tags (Part B), each opening a multi-select sheet (`isScrollControlled: true`, height-capped, per the list rules in `CLAUDE.md`).
- A "Clear" action whenever the view isn't the default.
- Empty result: `EmptyState` "No teams match" with a clear-filters button.

### 2.3 Reordering

Drag handles, the move buttons and the folder drop targets only make sense in the default view. When the view isn't the default (any query, any filter, or a sort other than folder order), they are hidden and a one-line hint says "Clear filters to reorder". Moving a team to a folder through the context menu still works in every view.

### 2.4 Remember view setting

- `AppConfigRepository`: `watchRememberTeamListView` / `setRememberTeamListView` (bool, default `false`) and `watchTeamListView` / `setTeamListView` (JSON).
- Settings screen: a `SwitchListTile` "Remember team list view" under the Teams settings (next to max box size).
- `teamListViewProvider` loads the saved JSON on build when the toggle is on and writes (debounced) on change. Turning the toggle off clears the saved value. The search query is **not** saved, only the filters and sort, so the screen doesn't reopen looking empty.
- Saved ids that no longer exist (deleted folder or tag) are dropped on load.

---

## 3. Part B: Tags

### 3.1 Model

| Field | Type | Notes |
|---|---|---|
| `id` | int | |
| `user_id` | FK users | backend only |
| `name` | String(50) | unique per user (case-insensitive), enforced client-side and with a backend unique index on `(user_id, lower(name))` where not deleted |
| `color` | int (ARGB) nullable | null = theme default chip colour |
| `sort_order` | int | order in the tag manager |
| `created_at` / `updated_at` / `is_deleted` | | same as folders |

Plus `tag_ids` on `teams` and `team_folders`.

### 3.2 Why a `tag_ids` list instead of junction tables

| | `tag_ids` list on team/folder | `team_tags` / `folder_tags` junction tables |
|---|---|---|
| Sync ops | Reuses `team_update` / `team_folder_update` with `update_tag_ids` | Two new entity types with create/delete ops, remote ids and dependency ordering |
| Pull | Comes with the team/folder row | Two more lists to pull and merge |
| Conflicts | Last write wins on the whole list (the rest of the team row already works this way) | Per-link, finer-grained |
| Querying | Filter in Dart over a small list | SQL joins |

The app has one user per account and a few hundred teams at most, so finer conflict handling isn't worth two extra sync entities. Filtering already happens in Dart (§2.1).

### 3.3 Sync contract changes

| Layer | File | Change |
|---|---|---|
| Backend model | `backend/app/models/team.py` | New `Tag`; `tag_ids: ARRAY(Integer)` on `Team` and `TeamFolder` (server default `{}`) |
| Backend migration | `backend/alembic/versions/0011_add_tags.py` | Create `tags`; add `tag_ids` columns |
| Push schema | `backend/app/schemas/team.py` | `TagCreateOp` / `TagUpdateOp` / `TagDeleteOp`; `tag_ids` + `tag_client_local_ids` on team/folder create ops; `update_tag_ids` + both lists on update ops |
| Push handler | `backend/app/routers/sync.py` | Handle tag ops **before** folder and team ops; resolve `tag_client_local_ids` from the batch; reject ids not owned by the user; on tag delete, soft-delete and remove the id from every team/folder `tag_ids` (bumping their `updated_at` so other devices pull the change) |
| Pull schema | `backend/app/schemas/team.py` | `TagResponse`; `tags` list in `SyncPullResponse`; `tag_ids` on team/folder responses |
| Flutter tables | `lib/database/tables/tags_table.dart` (new); `teams_table.dart`, `team_folders_table.dart` | `Tags` table; `tagIds` TextColumn (JSON, default `'[]'`). Bump `schemaVersion` 12 → 13 with try/catch migration steps |
| Flutter push | `sync_service.dart` `_buildOp` | `tag:create/update/delete`; `creatingTagIds` set; translate local tag ids → remote ids or `tag_client_local_ids`; return `null` (wait) if a referenced tag has no remote id and isn't in the batch |
| Flutter pull | `sync_service.dart` | `_mergeTags` runs **first** in the pull transaction; `_mergeFolders` / `_mergeTeams` translate remote tag ids → local ids |

`tag_ids` is stored with **local** ids in Drift, like `folderId`.

### 3.4 Sort by team name: folder header vs caption

You leaned towards a small header. The trade-offs:

**Small header (group label above runs of teams):**
- Pro: familiar, and it keeps folder context visible.
- Con: name sorting interleaves folders (Alpha in A, Beta ungrouped, Charlie in A). Headers then either repeat ("A", "—", "A", …) or force grouping by folder, which is just the folder sort again.
- Con: a header only describes the run below it, so a single-team run gets a header row as tall as the team.

**Caption on each tile (e.g. a small "📁 Folder A" line or chip next to the format):**
- Pro: works with any order. Every team shows its folder, nothing repeats, and no rows are spent on headers.
- Pro: the same caption can show in search results under folder sort, where folders might otherwise be collapsed.
- Con: adds a little text to each tile (it already has a format subtitle).

**Recommendation:** use the caption in the flat name sort. Keep real section headers for the sorts that actually group (folder, format, tags). If you still want headers, the doable version is to show one only when the folder changes between consecutive teams. It would repeat often in practice.

### 3.5 Tags UI

- **Manage tags:** a "Manage tags" item in the teams AppBar menu opens a screen to create, rename, recolour, reorder and delete tags (delete confirms and shows how many teams/folders use it).
- **Assign:** "Tags…" in the team and folder context menus opens a multi-select sheet with an inline "New tag" field.
- **Display:** small tag chips on `_TeamTile` (max 3 + "+N") and on the folder header.
- **Filter/sort:** the Tags filter chip and the Tags sort from §2.

---

## 4. Implementation Plan

Each task ships on its own branch and PR.

| # | Task | Depends on | Labels |
|---|---|---|---|
| 1 | **Team list search, filter and sort (existing fields).** `TeamListView` state, `filteredTeamListProvider`, search bar, folder/format/kind filters, sort by folder / folder name / team name (with folder caption) / format / last updated, asc/desc, reorder disabled outside the default view, empty state. Widget + provider tests. | — | `enhancement`, `ui/ux` |
| 2 | **"Remember team list view" setting.** AppConfig keys, settings toggle, load/save in `teamListViewProvider`, stale id cleanup. Tests for on/off and deleted-folder cleanup. | 1 | `enhancement`, `ui/ux` |
| 3 | **Tags backend.** `Tag` model, `tag_ids` columns, migration `0011`, push/pull schemas and handlers, delete cascade, backend tests. | — | `enhancement`, `sync` |
| 4 | **Tags in the Flutter data layer and sync.** `Tags` table, `tagIds` columns, schema v13 migration, `TagRepository`, tag actions + sync ops, `_buildOp`, `_mergeTags`, tag id translation in folder/team merges. Sync tests incl. a tag created and assigned in the same batch. | 3 | `enhancement`, `sync` |
| 5 | **Tags UI.** Manage tags screen, assign sheet for teams and folders, chips on tiles and folder headers, Tags filter and Tags sort in the view controls. Widget tests. | 1, 4 | `enhancement`, `ui/ux` |

Tasks 1–2 and task 3 can run in parallel.

---

## 5. Open Questions (defaults chosen, change if you disagree)

1. Folder tags count for the teams inside them when filtering (§0). Alternative: folder tags only filter folders.
2. Search also matches folder names, so searching "VGC" shows every team in a "VGC" folder.
3. Tag colours: optional, from a small fixed palette.
4. "Last updated" sort is included as a cheap extra (uses `updatedAt`).
