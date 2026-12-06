import 'package:drift/drift.dart' show OrderingTerm, Value;
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/database/repositories/app_config_repository.dart';
import 'package:poke_team_dex/database/repositories/sync_queue_repository.dart';
import 'package:poke_team_dex/database/repositories/tag_repository.dart';
import 'package:poke_team_dex/database/repositories/team_repository.dart';
import 'package:poke_team_dex/features/teams/presentation/teams_screen.dart';
import 'package:poke_team_dex/features/teams/providers/team_list_view_provider.dart';
import '../helpers/test_app.dart';
import '../helpers/test_database.dart';

void main() {
  group('TeamsScreen', () {
    testWidgets('shows "My Teams" title with empty state', (tester) async {
      final db = openTestDatabase();

      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      expect(find.text('My Teams'), findsOneWidget);

      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    });

    testWidgets('shows FAB to create a team', (tester) async {
      final db = openTestDatabase();

      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      expect(find.byType(FloatingActionButton), findsOneWidget);

      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    });

    testWidgets('shows folder name when a folder exists in the database', (tester) async {
      final db = openTestDatabase();

      await db.into(db.teamFolders).insert(
        TeamFoldersCompanion(
          name: const Value('Competitive'),
          createdAt: Value(DateTime.now()),
          updatedAt: Value(DateTime.now()),
        ),
      );

      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      expect(find.text('Competitive'), findsOneWidget);

      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    });

    testWidgets('shows team name when a team exists in the database', (tester) async {
      final db = openTestDatabase();

      await db.into(db.teams).insert(
        TeamsCompanion(
          name: const Value('Rain Team'),
          createdAt: Value(DateTime.now()),
          updatedAt: Value(DateTime.now()),
        ),
      );

      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      expect(find.text('Rain Team'), findsOneWidget);

      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    });

    testWidgets('shows multiple teams', (tester) async {
      final db = openTestDatabase();

      final now = DateTime.now();
      await db.into(db.teams).insert(
        TeamsCompanion(name: const Value('Team Alpha'), createdAt: Value(now), updatedAt: Value(now)),
      );
      await db.into(db.teams).insert(
        TeamsCompanion(name: const Value('Team Beta'), createdAt: Value(now), updatedAt: Value(now)),
      );

      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      expect(find.text('Team Alpha'), findsOneWidget);
      expect(find.text('Team Beta'), findsOneWidget);

      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    });

    testWidgets('shows team under its folder', (tester) async {
      final db = openTestDatabase();

      final now = DateTime.now();
      final folderId = await db.into(db.teamFolders).insert(
        TeamFoldersCompanion(
          name: const Value('VGC'),
          createdAt: Value(now),
          updatedAt: Value(now),
        ),
      );
      await db.into(db.teams).insert(
        TeamsCompanion(
          name: const Value('Trick Room'),
          folderId: Value(folderId),
          createdAt: Value(now),
          updatedAt: Value(now),
        ),
      );

      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      expect(find.text('VGC'), findsOneWidget);
      expect(find.text('Trick Room'), findsOneWidget);

      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    });

    testWidgets('shows offline indicator when not connected', (tester) async {
      final db = openTestDatabase();

      // isOnlineProvider is overridden with Stream.value(false) in pumpTestApp
      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      // Offline banner / indicator should be present
      expect(find.byIcon(Icons.cloud_off_outlined), findsAny);

      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    });

    testWidgets('single folder has all four reorder buttons disabled', (tester) async {
      final db = openTestDatabase();
      final now = DateTime.now();
      await db.into(db.teamFolders).insert(
        TeamFoldersCompanion(
          name: const Value('Only Folder'),
          sortOrder: const Value(0),
          createdAt: Value(now),
          updatedAt: Value(now),
        ),
      );

      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      IconButton? btn(String tooltip) => tester
          .widgetList<IconButton>(find.byType(IconButton))
          .where((b) => b.tooltip == tooltip)
          .firstOrNull;

      expect(btn('Move to top')?.onPressed, isNull);
      expect(btn('Move up')?.onPressed, isNull);
      expect(btn('Move down')?.onPressed, isNull);
      expect(btn('Move to bottom')?.onPressed, isNull);

      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    });

    testWidgets('folder reorder buttons respect boundary constraints with two folders', (tester) async {
      final db = openTestDatabase();
      final now = DateTime.now();
      await db.into(db.teamFolders).insert(
        TeamFoldersCompanion(
          name: const Value('First Folder'),
          sortOrder: const Value(0),
          createdAt: Value(now),
          updatedAt: Value(now),
        ),
      );
      await db.into(db.teamFolders).insert(
        TeamFoldersCompanion(
          name: const Value('Second Folder'),
          sortOrder: const Value(1),
          createdAt: Value(now),
          updatedAt: Value(now),
        ),
      );

      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      List<IconButton> btns(String tooltip) => tester
          .widgetList<IconButton>(find.byType(IconButton))
          .where((b) => b.tooltip == tooltip)
          .toList();

      // First folder (index 0): top/up disabled, down/bottom enabled
      expect(btns('Move to top')[0].onPressed, isNull);
      expect(btns('Move up')[0].onPressed, isNull);
      expect(btns('Move down')[0].onPressed, isNotNull);
      expect(btns('Move to bottom')[0].onPressed, isNotNull);

      // Last folder (index 1): top/up enabled, down/bottom disabled
      expect(btns('Move to top')[1].onPressed, isNotNull);
      expect(btns('Move up')[1].onPressed, isNotNull);
      expect(btns('Move down')[1].onPressed, isNull);
      expect(btns('Move to bottom')[1].onPressed, isNull);

      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    });
  });

  group('TeamsScreen search, filter and sort (#460)', () {
    Future<AppDatabase> seed() async {
      final db = openTestDatabase();
      final now = DateTime.now();
      final folderId = await db.into(db.teamFolders).insert(
            TeamFoldersCompanion(
              name: const Value('VGC Folder'),
              createdAt: Value(now),
              updatedAt: Value(now),
            ),
          );
      await db.into(db.teams).insert(TeamsCompanion(
            name: const Value('Trick Room'),
            folderId: Value(folderId),
            createdAt: Value(now),
            updatedAt: Value(now),
          ));
      await db.into(db.teams).insert(TeamsCompanion(
            name: const Value('Rain Dance'),
            createdAt: Value(now),
            updatedAt: Value(now),
          ));
      await db.into(db.teams).insert(TeamsCompanion(
            name: const Value('Storage'),
            isBox: const Value(true),
            createdAt: Value(now),
            updatedAt: Value(now),
          ));
      return db;
    }

    Future<void> cleanUp(WidgetTester tester) async {
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    }

    testWidgets('no search bar on the empty "No teams yet" screen', (tester) async {
      await pumpTestApp(tester, const TeamsScreen(), db: openTestDatabase());
      await tester.pumpAndSettle();

      expect(find.text('No teams yet'), findsOneWidget);
      expect(find.byType(SearchBar), findsNothing);
      await cleanUp(tester);
    });

    testWidgets('default view shows drag handles and no reorder hint', (tester) async {
      await pumpTestApp(tester, const TeamsScreen(), db: await seed());
      await tester.pumpAndSettle();

      expect(find.byType(SearchBar), findsOneWidget);
      expect(find.byIcon(Icons.drag_handle), findsWidgets);
      expect(find.text('Clear filters to reorder'), findsNothing);
      await cleanUp(tester);
    });

    testWidgets('search narrows the list and turns reordering off', (tester) async {
      await pumpTestApp(tester, const TeamsScreen(), db: await seed());
      await tester.pumpAndSettle();

      await tester.enterText(find.byType(SearchBar), 'rain');
      await tester.pumpAndSettle();

      expect(find.text('Rain Dance'), findsOneWidget);
      expect(find.text('Trick Room'), findsNothing);
      expect(find.text('Storage'), findsNothing);
      expect(find.byTooltip('Clear search'), findsOneWidget);
      // Folder with no matching team is hidden.
      expect(find.text('VGC Folder'), findsNothing);
      expect(find.text('Clear filters to reorder'), findsOneWidget);
      expect(find.byIcon(Icons.drag_handle), findsNothing);
      expect(find.byIcon(Icons.drive_file_move_outline), findsNothing);
      expect(
        tester
            .widgetList<IconButton>(find.byType(IconButton))
            .where((b) => b.tooltip == 'Move to top'),
        isEmpty,
      );
      await cleanUp(tester);
    });

    testWidgets('search matches a folder name and shows its teams', (tester) async {
      await pumpTestApp(tester, const TeamsScreen(), db: await seed());
      await tester.pumpAndSettle();

      await tester.enterText(find.byType(SearchBar), 'vgc');
      await tester.pumpAndSettle();

      expect(find.text('VGC Folder'), findsOneWidget);
      expect(find.text('Trick Room'), findsOneWidget);
      expect(find.text('Rain Dance'), findsNothing);
      await cleanUp(tester);
    });

    testWidgets('no match shows the empty state; Clear filters restores the list', (tester) async {
      await pumpTestApp(tester, const TeamsScreen(), db: await seed());
      await tester.pumpAndSettle();

      await tester.enterText(find.byType(SearchBar), 'zzz');
      await tester.pumpAndSettle();
      expect(find.text('No teams match'), findsOneWidget);

      await tester.tap(find.text('Clear filters'));
      await tester.pumpAndSettle();

      expect(find.text('No teams match'), findsNothing);
      expect(find.text('Rain Dance'), findsOneWidget);
      expect(find.text('Trick Room'), findsOneWidget);
      // The search field was cleared too.
      expect(find.text('zzz'), findsNothing);
      await cleanUp(tester);
    });

    testWidgets('kind filter shows only boxes', (tester) async {
      await pumpTestApp(tester, const TeamsScreen(), db: await seed());
      await tester.pumpAndSettle();

      await tester.tap(find.text('Teams & boxes'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Boxes only'));
      await tester.pumpAndSettle();

      expect(find.text('Storage'), findsOneWidget);
      expect(find.text('Rain Dance'), findsNothing);
      expect(find.text('Trick Room'), findsNothing);
      await cleanUp(tester);
    });

    testWidgets('folder filter "No folder" hides foldered teams', (tester) async {
      await pumpTestApp(tester, const TeamsScreen(), db: await seed());
      await tester.pumpAndSettle();

      await tester.tap(find.widgetWithText(FilterChip, 'Folder'));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(CheckboxListTile, 'No folder'));
      await tester.pumpAndSettle();
      await tester.tapAt(const Offset(10, 10)); // dismiss the sheet
      await tester.pumpAndSettle();

      expect(find.text('Rain Dance'), findsOneWidget);
      expect(find.text('Storage'), findsOneWidget);
      expect(find.text('Trick Room'), findsNothing);
      await cleanUp(tester);
    });

    testWidgets('opens with the saved view when "Remember team list view" is on (#461)', (tester) async {
      final db = await seed();
      final config = AppConfigRepository(db);
      await config.setRememberTeamListView(true);
      await config.setTeamListView(
          const TeamListView(kind: TeamKindFilter.boxes).toJson());

      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      expect(find.text('Boxes only'), findsOneWidget);
      expect(find.text('Storage'), findsOneWidget);
      expect(find.text('Rain Dance'), findsNothing);
      await cleanUp(tester);
    });

    testWidgets('team name sort is a flat list with folder captions', (tester) async {
      await pumpTestApp(tester, const TeamsScreen(), db: await seed());
      await tester.pumpAndSettle();

      await tester.tap(find.textContaining('Folder order'));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(ListTile, 'Team name'));
      await tester.pumpAndSettle();
      await tester.tapAt(const Offset(10, 10));
      await tester.pumpAndSettle();

      final rain = tester.getTopLeft(find.text('Rain Dance')).dy;
      final storage = tester.getTopLeft(find.text('Storage')).dy;
      final trick = tester.getTopLeft(find.text('Trick Room')).dy;
      expect(rain < storage && storage < trick, isTrue);
      // Folder header replaced by a caption on the team's tile.
      expect(find.text('VGC Folder'), findsOneWidget);
      expect(find.byIcon(Icons.folder_outlined), findsWidgets);
      expect(find.byIcon(Icons.folder_open), findsNothing);
      expect(find.text('Clear filters to reorder'), findsOneWidget);
      await cleanUp(tester);
    });
  });

  group('TeamsScreen tags (#464)', () {
    // Folder "Comp" tagged Ladder holds "Rain" (tagged VGC); "Sun" is ungrouped
    // and untagged.
    Future<(AppDatabase, int, int)> seed() async {
      final db = openTestDatabase();
      final tags = TagRepository(db, SyncQueueRepository(db));
      final vgc = await tags.create('VGC', color: 0xFFE53935);
      final ladder = await tags.create('Ladder');
      final folderId = await db
          .into(db.teamFolders)
          .insert(TeamFoldersCompanion(name: const Value('Comp'), tagIds: Value([ladder])));
      final rain = await db.into(db.teams).insert(TeamsCompanion(
            name: const Value('Rain'),
            folderId: Value(folderId),
            tagIds: Value([vgc]),
          ));
      await db.into(db.teams).insert(const TeamsCompanion(name: Value('Sun')));
      return (db, rain, vgc);
    }

    Future<void> cleanUp(WidgetTester tester) async {
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    }

    Finder teamMenu(String name) => find.descendant(
          of: find.widgetWithText(ListTile, name),
          matching: find.byType(PopupMenuButton<String>),
        );

    testWidgets('chips show on the team tile and the folder header', (tester) async {
      final (db, _, _) = await seed();
      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      expect(find.text('VGC'), findsOneWidget); // on Rain
      expect(find.text('Ladder'), findsOneWidget); // on the Comp header
      await cleanUp(tester);
    });

    testWidgets('Tags filter matches folder tags too', (tester) async {
      final (db, _, _) = await seed();
      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      await tester.tap(find.widgetWithText(FilterChip, 'Tags'));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(CheckboxListTile, 'Ladder'));
      await tester.pumpAndSettle();
      await tester.tapAt(const Offset(10, 10));
      await tester.pumpAndSettle();

      expect(find.text('Rain'), findsOneWidget);
      expect(find.text('Sun'), findsNothing);
      expect(find.widgetWithText(FilterChip, 'Ladder'), findsOneWidget);
      await cleanUp(tester);
    });

    testWidgets('Tags sort groups teams under tag headers, Untagged last', (tester) async {
      // Tall window: every group must be built, not lazily skipped.
      tester.view.physicalSize = const Size(800, 2400);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final (db, _, _) = await seed();
      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      await tester.tap(find.textContaining('Folder order'));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(ListTile, 'Tags'));
      await tester.pumpAndSettle();
      await tester.tapAt(const Offset(10, 10));
      await tester.pumpAndSettle();

      // Rain is under Ladder (via its folder) and VGC; Sun under Untagged.
      expect(find.text('Rain'), findsNWidgets(2));
      expect(find.text('Untagged'), findsOneWidget);
      final untagged = tester.getTopLeft(find.text('Untagged')).dy;
      expect(tester.getTopLeft(find.text('Sun')).dy, greaterThan(untagged));
      await cleanUp(tester);
    });

    testWidgets('"Tags…" on a team creates and assigns a tag inline', (tester) async {
      final (db, rain, vgc) = await seed();
      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      await tester.tap(teamMenu('Rain'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Tags…'));
      await tester.pumpAndSettle();
      expect(find.text('Tags for Rain'), findsOneWidget);

      await tester.enterText(find.widgetWithText(TextField, 'New tag'), 'Rain team');
      await tester.tap(find.byTooltip('Add tag'));
      await tester.pumpAndSettle();
      // Untick VGC.
      await tester.tap(find.widgetWithText(CheckboxListTile, 'VGC'));
      await tester.pumpAndSettle();

      final team = await TeamRepository(db).getById(rain);
      final created = await TagRepository(db, SyncQueueRepository(db)).findByName('Rain team');
      expect(team.tagIds, [created!.id]);
      expect(team.tagIds, isNot(contains(vgc)));
      await cleanUp(tester);
    });

    testWidgets('Manage tags button opens the tag manager', (tester) async {
      final (db, _, _) = await seed();
      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      await tester.tap(find.byTooltip('Manage tags'));
      await tester.pumpAndSettle();
      expect(find.text('Manage tags'), findsOneWidget); // the route stub
      await cleanUp(tester);
    });
  });
  // #497: folder teams used to sit in a shrink-wrapped list that built every
  // tile (and fetched every slot sprite) even off screen.
  group('TeamsScreen lazy folders (#497)', () {
    Future<int> folder(AppDatabase db, String name, int order) => db
        .into(db.teamFolders)
        .insert(
          TeamFoldersCompanion(name: Value(name), sortOrder: Value(order)),
        );

    Future<void> teams(
      AppDatabase db,
      int folderId,
      String prefix,
      int n,
    ) async {
      for (var i = 0; i < n; i++) {
        await db
            .into(db.teams)
            .insert(
              TeamsCompanion(
                name: Value('$prefix $i'),
                folderId: Value(folderId),
                sortOrder: Value(i),
              ),
            );
      }
    }

    Future<List<String>> namesIn(AppDatabase db, int folderId) async {
      final rows =
          await (db.select(db.teams)
                ..where((t) => t.folderId.equals(folderId))
                ..orderBy([(t) => OrderingTerm(expression: t.sortOrder)]))
              .get();
      return rows.map((t) => t.name).toList();
    }

    Future<void> cleanUp(WidgetTester tester) async {
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(milliseconds: 1));
    }

    Finder inTile(String team, IconData icon) => find.descendant(
      of: find.widgetWithText(ListTile, team),
      matching: find.byIcon(icon),
    );

    Future<void> dragTo(WidgetTester tester, Finder from, Offset to) async {
      final g = await tester.startGesture(tester.getCenter(from));
      await tester.pump();
      final start = tester.getCenter(from);
      for (var i = 1; i <= 10; i++) {
        await g.moveTo(Offset.lerp(start, to, i / 10)!);
        await tester.pump(const Duration(milliseconds: 16));
      }
      await g.up();
      await tester.pumpAndSettle();
    }

    testWidgets('only the teams on screen are built', (tester) async {
      final db = openTestDatabase();
      final id = await folder(db, 'Big', 0);
      await teams(db, id, 'Team', 40);

      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      expect(find.text('Team 0'), findsOneWidget);
      expect(find.text('Team 39'), findsNothing);

      await tester.scrollUntilVisible(
        find.text('Team 39'),
        400,
        scrollable: find
            .descendant(
              of: find.byType(CustomScrollView),
              matching: find.byType(Scrollable),
            )
            .first,
      );
      expect(find.text('Team 39'), findsOneWidget);
      expect(find.text('Team 0'), findsNothing);
      await cleanUp(tester);
    });

    testWidgets('the filtered view builds folder teams lazily too', (
      tester,
    ) async {
      final db = openTestDatabase();
      final id = await folder(db, 'Big', 0);
      await teams(db, id, 'Team', 40);

      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(SearchBar), 'team');
      await tester.pumpAndSettle();

      expect(find.text('Big'), findsOneWidget);
      expect(find.text('Team 0'), findsOneWidget);
      expect(find.text('Team 39'), findsNothing);
      expect(find.byIcon(Icons.drag_handle), findsNothing);
      await cleanUp(tester);
    });

    testWidgets('dragging a team reorders it within its folder', (
      tester,
    ) async {
      final db = openTestDatabase();
      final id = await folder(db, 'VGC', 0);
      await teams(db, id, 'Team', 3);

      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      // Down by one row: from Team 0's handle to the same spot on Team 1.
      final handle = inTile('Team 0', Icons.drag_handle);
      final rowHeight =
          tester.getCenter(find.widgetWithText(ListTile, 'Team 1')).dy -
          tester.getCenter(find.widgetWithText(ListTile, 'Team 0')).dy;
      await dragTo(
        tester,
        handle,
        tester.getCenter(handle) + Offset(0, rowHeight + 4),
      );

      expect(await namesIn(db, id), ['Team 1', 'Team 0', 'Team 2']);
      await cleanUp(tester);
    });

    testWidgets('dropping a team on another folder moves it there', (
      tester,
    ) async {
      final db = openTestDatabase();
      final a = await folder(db, 'Folder A', 0);
      final b = await folder(db, 'Folder B', 1);
      await teams(db, a, 'Team', 2);

      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      await dragTo(
        tester,
        inTile('Team 0', Icons.drive_file_move_outline),
        tester.getCenter(find.text('Folder B')),
      );

      expect(await namesIn(db, a), ['Team 1']);
      expect(await namesIn(db, b), ['Team 0']);
      await cleanUp(tester);
    });

    testWidgets('dropping a folder on another folder takes its place', (
      tester,
    ) async {
      final db = openTestDatabase();
      await folder(db, 'Folder A', 0);
      await folder(db, 'Folder B', 1);
      await folder(db, 'Folder C', 2);

      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();

      final handle = find.descendant(
        of: find.widgetWithText(ListTile, 'Folder C'),
        matching: find.byType(Draggable<TeamFolder>),
      );
      await dragTo(tester, handle, tester.getCenter(find.text('Folder A')));

      final order = await (db.select(
        db.teamFolders,
      )..orderBy([(f) => OrderingTerm(expression: f.sortOrder)])).get();
      expect(order.map((f) => f.name), ['Folder C', 'Folder A', 'Folder B']);
      expect(
        tester.getTopLeft(find.text('Folder C')).dy,
        lessThan(tester.getTopLeft(find.text('Folder A')).dy),
      );
      await cleanUp(tester);
    });

    testWidgets('a folder collapses and expands', (tester) async {
      final db = openTestDatabase();
      final id = await folder(db, 'VGC', 0);
      await teams(db, id, 'Team', 2);

      await pumpTestApp(tester, const TeamsScreen(), db: db);
      await tester.pumpAndSettle();
      expect(find.text('Team 0'), findsOneWidget);

      await tester.tap(find.text('VGC'));
      await tester.pumpAndSettle();
      expect(find.text('Team 0'), findsNothing);

      await tester.tap(find.text('VGC'));
      await tester.pumpAndSettle();
      expect(find.text('Team 0'), findsOneWidget);
      await cleanUp(tester);
    });
  });
}
