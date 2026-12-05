import 'package:drift/drift.dart' show Value;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/database/database_providers.dart';
import 'package:poke_team_dex/database/repositories/app_config_repository.dart';
import 'package:poke_team_dex/database/repositories/sync_queue_repository.dart';
import 'package:poke_team_dex/database/repositories/tag_repository.dart';
import 'package:poke_team_dex/features/teams/providers/tags_provider.dart';
import 'package:poke_team_dex/features/teams/providers/team_list_view_provider.dart';

import '../helpers/test_database.dart';

final _t0 = DateTime(2026, 1, 1);

TeamFolder _folder(int id, String name, int sortOrder,
        {List<int> tags = const []}) =>
    TeamFolder(
      id: id,
      name: name,
      sortOrder: sortOrder,
      tagIds: tags,
      isDeleted: false,
      syncStatus: 'synced',
      createdAt: _t0,
      updatedAt: _t0,
    );

Team _team(
  int id,
  String name, {
  int? folderId,
  String? format,
  bool isBox = false,
  int sortOrder = 0,
  int updatedDay = 1,
  List<int> tags = const [],
}) =>
    Team(
      id: id,
      name: name,
      folderId: folderId,
      formatLabel: format,
      isBox: isBox,
      sortOrder: sortOrder,
      tagIds: tags,
      isDeleted: false,
      syncStatus: 'synced',
      createdAt: _t0,
      updatedAt: DateTime(2026, 1, updatedDay),
    );

Tag _tag(int id, String name, {int sortOrder = 0}) => Tag(
      id: id,
      name: name,
      sortOrder: sortOrder,
      createdAt: _t0,
      updatedAt: _t0,
    );

String _formatName(String id) =>
    const {'gen9vgc': 'VGC 2026', 'gen9ou': 'OU'}[id] ?? id;

void main() {
  rememberTests();
  tagTests();

  // Folders: "Zeta" first in manual order, "Alpha" second.
  final folders = [_folder(1, 'Zeta', 0), _folder(2, 'Alpha', 1)];
  final teams = [
    _team(10, 'Rain', folderId: 1, format: 'gen9vgc', sortOrder: 1, updatedDay: 3),
    _team(11, 'Sun', folderId: 1, format: 'gen9ou', sortOrder: 0, updatedDay: 5),
    _team(12, 'Box One', folderId: 2, isBox: true, updatedDay: 2),
    _team(13, 'charge', format: 'gen9vgc', sortOrder: 0, updatedDay: 4),
    _team(14, 'Bulky', sortOrder: 1, updatedDay: 1),
  ];

  List<TeamListSection> build(TeamListView view, {List<Team>? t}) =>
      buildTeamListSections(
        folders: folders,
        teams: t ?? teams,
        view: view,
        formatName: _formatName,
      );

  List<String> names(TeamListSection s) => s.teams.map((t) => t.name).toList();

  group('TeamListView', () {
    test('default view is default and not narrowed', () {
      const v = TeamListView();
      expect(v.isDefault, isTrue);
      expect(v.isNarrowed, isFalse);
    });

    test('a query, filter, other sort or descending leaves the default view', () {
      expect(const TeamListView(query: 'x').isDefault, isFalse);
      expect(const TeamListView(query: '   ').isDefault, isTrue);
      expect(const TeamListView(folderIds: {null}).isDefault, isFalse);
      expect(const TeamListView(formatIds: {'ou'}).isDefault, isFalse);
      expect(const TeamListView(kind: TeamKindFilter.boxes).isDefault, isFalse);
      expect(const TeamListView(sort: TeamListSort.name).isDefault, isFalse);
      expect(const TeamListView(ascending: false).isDefault, isFalse);
    });
  });

  group('TeamListViewNotifier', () {
    test('picking a new sort resets direction; picking it again flips it', () {
      final db = openTestDatabase();
      final container = ProviderContainer(
        overrides: [appDatabaseProvider.overrideWithValue(db)],
      );
      addTearDown(db.close);
      addTearDown(container.dispose);
      final n = container.read(teamListViewProvider.notifier);

      n.setSort(TeamListSort.updated);
      expect(container.read(teamListViewProvider).ascending, isFalse,
          reason: 'last updated starts newest first');

      n.setSort(TeamListSort.name);
      expect(container.read(teamListViewProvider).ascending, isTrue);

      n.setSort(TeamListSort.name);
      expect(container.read(teamListViewProvider).ascending, isFalse);

      n.setQuery('rain');
      n.reset();
      expect(container.read(teamListViewProvider).isDefault, isTrue);
      expect(container.read(teamListViewProvider).query, '');
    });
  });

  group('buildTeamListSections', () {
    test('folder sort: folders in manual order, teams by sortOrder, ungrouped last', () {
      final s = build(const TeamListView());
      expect(s.map((x) => x.folder?.name), ['Zeta', 'Alpha', null]);
      expect(names(s[0]), ['Sun', 'Rain']);
      expect(s.last.isUngrouped, isTrue);
      expect(names(s.last), ['charge', 'Bulky']);
    });

    test('folder sort descending reverses folders, keeps ungrouped last', () {
      final s = build(const TeamListView(ascending: false));
      expect(s.map((x) => x.folder?.name), ['Alpha', 'Zeta', null]);
    });

    test('folder name sort orders folders A→Z', () {
      final s = build(const TeamListView(sort: TeamListSort.folderName));
      expect(s.map((x) => x.folder?.name), ['Alpha', 'Zeta', null]);
    });

    test('empty folders show without filters and hide with a search', () {
      final onlyUngrouped = [_team(20, 'Solo')];
      expect(build(const TeamListView(), t: onlyUngrouped).length, 3);
      final searched =
          build(const TeamListView(query: 'solo'), t: onlyUngrouped);
      expect(searched.length, 1);
      expect(searched.single.isUngrouped, isTrue);
    });

    test('search matches team names case-insensitively', () {
      final s = build(const TeamListView(query: 'RAI'));
      expect(s.length, 1);
      expect(s.single.folder?.name, 'Zeta');
      expect(names(s.single), ['Rain']);
    });

    test('search matches folder names and shows every team inside', () {
      final s = build(const TeamListView(query: 'alp'));
      expect(s.length, 1);
      expect(names(s.single), ['Box One']);
    });

    test('folder filter with "No folder" shows only ungrouped teams', () {
      final s = build(const TeamListView(folderIds: {null}));
      expect(s.length, 1);
      expect(s.single.isUngrouped, isTrue);
    });

    test('folder filter combines a folder with "No folder"', () {
      final s = build(const TeamListView(folderIds: {2, null}));
      expect(s.map((x) => x.folder?.name), ['Alpha', null]);
    });

    test('format filter, including "No format"', () {
      final vgc = build(const TeamListView(formatIds: {'gen9vgc'}));
      expect(vgc.expand((x) => x.teams).map((t) => t.name),
          containsAll(['Rain', 'charge']));
      expect(vgc.expand((x) => x.teams).length, 2);

      final none = build(const TeamListView(formatIds: {null}));
      expect(none.expand((x) => x.teams).map((t) => t.name).toSet(),
          {'Box One', 'Bulky'});
    });

    test('kind filter', () {
      final boxes = build(const TeamListView(kind: TeamKindFilter.boxes));
      expect(boxes.expand((x) => x.teams).map((t) => t.name), ['Box One']);
      final teamsOnly = build(const TeamListView(kind: TeamKindFilter.teams));
      expect(teamsOnly.expand((x) => x.teams).length, 4);
    });

    test('name sort is one flat case-insensitive list, both directions', () {
      final asc = build(const TeamListView(sort: TeamListSort.name));
      expect(asc.length, 1);
      expect(asc.single.folder, isNull);
      expect(asc.single.title, isNull);
      expect(names(asc.single), ['Box One', 'Bulky', 'charge', 'Rain', 'Sun']);

      final desc = build(
          const TeamListView(sort: TeamListSort.name, ascending: false));
      expect(names(desc.single), ['Sun', 'Rain', 'charge', 'Bulky', 'Box One']);
    });

    test('updated sort, newest first when descending', () {
      final s = build(
          const TeamListView(sort: TeamListSort.updated, ascending: false));
      expect(names(s.single), ['Sun', 'charge', 'Rain', 'Box One', 'Bulky']);
    });

    test('format sort groups by display name, "No format" last', () {
      final s = build(const TeamListView(sort: TeamListSort.format));
      expect(s.map((x) => x.title), ['OU', 'VGC 2026', kNoFormatLabel]);
      expect(names(s[1]), ['charge', 'Rain']);
      expect(names(s[2]), ['Box One', 'Bulky']);

      final desc = build(
          const TeamListView(sort: TeamListSort.format, ascending: false));
      expect(desc.map((x) => x.title), ['VGC 2026', 'OU', kNoFormatLabel]);
    });

    test('no match gives no sections', () {
      expect(build(const TeamListView(query: 'zzz')), isEmpty);
      expect(
          build(const TeamListView(sort: TeamListSort.name, query: 'zzz')),
          isEmpty);
    });

    test('a team pointing at a missing folder counts as ungrouped', () {
      final s = build(const TeamListView(folderIds: {null}),
          t: [_team(30, 'Orphan', folderId: 99)]);
      expect(names(s.single), ['Orphan']);
    });
  });
}

// ── Tags (#464) ──────────────────────────────────────────────────────────────

void tagTests() {
  group('buildTeamListSections with tags', () {
    // Tags: VGC (1), Ladder (2), Fun (3). Folder 1 is tagged Ladder.
    final tags = [_tag(1, 'VGC'), _tag(2, 'ladder', sortOrder: 1), _tag(3, 'Fun')];
    final folders = [_folder(1, 'Comp', 0, tags: [2]), _folder(2, 'Misc', 1)];
    final teams = [
      _team(10, 'Rain', folderId: 1, tags: [1]), // VGC + Ladder (folder)
      _team(11, 'Sun', folderId: 1), // Ladder (folder)
      _team(12, 'Box', folderId: 2, tags: [3, 99]), // Fun; 99 = deleted tag
      _team(13, 'Bare'), // untagged
    ];

    List<TeamListSection> build(TeamListView view) => buildTeamListSections(
          folders: folders,
          teams: teams,
          view: view,
          formatName: _formatName,
          tags: tags,
        );

    List<String> all(List<TeamListSection> sections) =>
        [for (final s in sections) ...s.teams.map((t) => t.name)];

    test('tag filter matches a team by its own or its folder\'s tags', () {
      expect(all(build(const TeamListView(tagIds: {2}))), ['Rain', 'Sun']);
      expect(all(build(const TeamListView(tagIds: {1}))), ['Rain']);
      expect(all(build(const TeamListView(tagIds: {1, 3}))), ['Rain', 'Box']);
    });

    test('"Untagged" ignores deleted tag ids', () {
      expect(all(build(const TeamListView(tagIds: {null}))), ['Bare']);
      final onlyDeleted = buildTeamListSections(
        folders: folders,
        teams: [_team(20, 'Ghost', tags: [99])],
        view: const TeamListView(tagIds: {null}),
        formatName: _formatName,
        tags: tags,
      );
      expect(all(onlyDeleted), ['Ghost']);
    });

    test('tag sort groups by tag name, a team under each tag, Untagged last',
        () {
      final sections = build(const TeamListView(sort: TeamListSort.tags));
      expect(sections.map((s) => s.title), ['Fun', 'ladder', 'VGC', 'Untagged']);
      expect(sections.map((s) => s.tag?.id), [3, 2, 1, null]);
      expect(sections[1].teams.map((t) => t.name), ['Rain', 'Sun']);
      expect(sections[2].teams.map((t) => t.name), ['Rain']);
      expect(sections[3].teams.map((t) => t.name), ['Bare']);

      final desc = build(
          const TeamListView(sort: TeamListSort.tags, ascending: false));
      expect(desc.map((s) => s.title), ['VGC', 'ladder', 'Fun', 'Untagged']);
    });

    test('tag sort with a tag filter shows only the picked tags\' groups', () {
      final sections =
          build(const TeamListView(sort: TeamListSort.tags, tagIds: {1}));
      expect(sections.map((s) => s.title), ['VGC']);
      expect(sections.single.teams.map((t) => t.name), ['Rain']);
    });

    test('a tag filter narrows the view', () {
      expect(const TeamListView(tagIds: {1}).isNarrowed, isTrue);
      expect(const TeamListView(tagIds: {1}).isDefault, isFalse);
    });
  });
}

// ── Remember team list view (#461) ───────────────────────────────────────────

void rememberTests() {
  group('TeamListView JSON', () {
    test('round-trips filters and sort, leaves out the search text', () {
      const view = TeamListView(
        query: 'rain',
        folderIds: {3, null},
        formatIds: {'gen9ou', null},
        tagIds: {7, null},
        kind: TeamKindFilter.boxes,
        sort: TeamListSort.format,
        ascending: false,
      );
      final back = TeamListView.fromJson(view.toJson())!;
      expect(back.query, '');
      expect(back.folderIds, {3, null});
      expect(back.formatIds, {'gen9ou', null});
      expect(back.tagIds, {7, null});
      expect(back.kind, TeamKindFilter.boxes);
      expect(back.sort, TeamListSort.format);
      expect(back.ascending, isFalse);
    });

    test('bad input gives null; unknown values fall back to defaults', () {
      expect(TeamListView.fromJson('not json'), isNull);
      expect(TeamListView.fromJson('[1, 2]'), isNull);
      expect(TeamListView.fromJson('{"folderIds": "x"}'), isNull);
      final v = TeamListView.fromJson('{"sort": "bogus", "kind": "??"}')!;
      expect(v.sort, TeamListSort.folder);
      expect(v.kind, TeamKindFilter.all);
      expect(v.isDefault, isTrue);
    });
  });

  group('TeamListViewNotifier persistence', () {
    late AppDatabase db;
    setUp(() => db = openTestDatabase());
    tearDown(() => db.close());

    ProviderContainer makeContainer() {
      final c = ProviderContainer(
        overrides: [appDatabaseProvider.overrideWithValue(db)],
      );
      addTearDown(c.dispose);
      // Keep the provider alive and start its load.
      c.listen(teamListViewProvider, (_, _) {});
      return c;
    }

    Future<void> settle() =>
        Future<void>.delayed(TeamListViewNotifier.saveDebounce * 2);

    AppConfigRepository config() => AppConfigRepository(db);

    test('off by default: nothing is saved', () async {
      final c = makeContainer();
      c.read(teamListViewProvider.notifier).setKind(TeamKindFilter.boxes);
      await settle();
      expect(await config().getRememberTeamListView(), isFalse);
      expect(await config().getTeamListView(), isNull);
    });

    test('turning it on saves now; later changes save after the debounce',
        () async {
      final c = makeContainer();
      final n = c.read(teamListViewProvider.notifier);
      n.setKind(TeamKindFilter.boxes);
      await n.setRemember(true);
      expect(TeamListView.fromJson((await config().getTeamListView())!)!.kind,
          TeamKindFilter.boxes);

      n.setSort(TeamListSort.name);
      await settle();
      expect(TeamListView.fromJson((await config().getTeamListView())!)!.sort,
          TeamListSort.name);
    });

    test('a new session restores the view without search text and drops '
        'deleted folders', () async {
      final now = DateTime.now();
      final keptId = await db.into(db.teamFolders).insert(TeamFoldersCompanion(
            name: const Value('Kept'),
            createdAt: Value(now),
            updatedAt: Value(now),
          ));
      await config().setRememberTeamListView(true);
      await config().setTeamListView(TeamListView(
        query: 'ignored',
        folderIds: {keptId, 999, null},
        sort: TeamListSort.updated,
        ascending: false,
      ).toJson());

      final c = makeContainer();
      await settle();
      final view = c.read(teamListViewProvider);
      expect(view.query, '');
      expect(view.folderIds, {keptId, null});
      expect(view.sort, TeamListSort.updated);
      expect(view.ascending, isFalse);
    });

    test('a restored view drops deleted tags (#464)', () async {
      final tagId = await TagRepository(db, SyncQueueRepository(db)).create('VGC');
      await config().setRememberTeamListView(true);
      await config().setTeamListView(
          TeamListView(tagIds: {tagId, 999, null}).toJson());

      final c = makeContainer();
      await settle();
      expect(c.read(teamListViewProvider).tagIds, {tagId, null});
    });

    test('deleting a tag drops it from the active filter (#464)', () async {
      final tags = TagRepository(db, SyncQueueRepository(db));
      final keep = await tags.create('Keep');
      final drop = await tags.create('Drop');
      final c = makeContainer();
      c.listen(tagsProvider, (_, _) {});
      await settle();
      c.read(teamListViewProvider.notifier).setTagIds({keep, drop});

      await tags.delete(drop);
      await settle();
      expect(c.read(teamListViewProvider).tagIds, {keep});
    });

    test('nothing is restored when the setting is off', () async {
      await config().setTeamListView(
          const TeamListView(kind: TeamKindFilter.boxes).toJson());
      final c = makeContainer();
      await settle();
      expect(c.read(teamListViewProvider).isDefault, isTrue);
    });

    test('a change made before the load finishes wins', () async {
      await config().setRememberTeamListView(true);
      await config().setTeamListView(
          const TeamListView(kind: TeamKindFilter.boxes).toJson());
      final c = makeContainer();
      c.read(teamListViewProvider.notifier).setSort(TeamListSort.name);
      await settle();
      final view = c.read(teamListViewProvider);
      expect(view.sort, TeamListSort.name);
      expect(view.kind, TeamKindFilter.all);
    });

    test('turning it off clears the saved view', () async {
      final c = makeContainer();
      final n = c.read(teamListViewProvider.notifier);
      await n.setRemember(true);
      expect(await config().getTeamListView(), isNotNull);
      await n.setRemember(false);
      expect(await config().getRememberTeamListView(), isFalse);
      expect(await config().getTeamListView(), isNull);
    });
  });
}
