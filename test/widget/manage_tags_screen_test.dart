// Manage tags screen (#464): create, rename (with a name clash), recolour and
// delete with the usage count in the confirmation.

import 'package:drift/drift.dart' show Value;
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/database/repositories/sync_queue_repository.dart';
import 'package:poke_team_dex/database/repositories/tag_repository.dart';
import 'package:poke_team_dex/database/repositories/team_repository.dart';
import 'package:poke_team_dex/features/teams/presentation/manage_tags_screen.dart';
import 'package:poke_team_dex/features/teams/presentation/tag_widgets.dart';
import '../helpers/test_app.dart';
import '../helpers/test_database.dart';

void main() {
  late AppDatabase db;
  late TagRepository tags;

  setUp(() {
    db = openTestDatabase();
    tags = TagRepository(db, SyncQueueRepository(db));
  });

  Future<void> open(WidgetTester tester) async {
    await pumpTestApp(tester, const ManageTagsScreen(), db: db);
    await tester.pumpAndSettle();
  }

  Future<void> cleanUp(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(milliseconds: 1));
  }

  Future<void> menu(WidgetTester tester, String tag, String item) async {
    await tester.tap(find.descendant(
      of: find.widgetWithText(ListTile, tag),
      matching: find.byType(PopupMenuButton<String>),
    ));
    await tester.pumpAndSettle();
    await tester.tap(find.text(item).last);
    await tester.pumpAndSettle();
  }

  testWidgets('empty state, then a tag created from the FAB', (tester) async {
    await open(tester);
    expect(find.text('No tags yet'), findsOneWidget);

    await tester.tap(find.text('New tag'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), '  VGC  ');
    await tester.tap(find.text('Create'));
    await tester.pumpAndSettle();

    expect(find.text('VGC'), findsOneWidget);
    expect(find.text('Not used'), findsOneWidget);
    expect((await tags.getAll()).single.name, 'VGC');
    await cleanUp(tester);
  });

  testWidgets('renaming onto another tag\'s name is refused', (tester) async {
    await tags.create('VGC');
    await tags.create('Ladder');
    await open(tester);

    await menu(tester, 'Ladder', 'Rename');
    await tester.enterText(find.byType(TextField), 'vgc');
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();

    expect(find.text('A tag named "vgc" already exists.'), findsOneWidget);
    expect((await tags.getAll()).map((t) => t.name), ['VGC', 'Ladder']);
    await cleanUp(tester);
  });

  testWidgets('recolour picks a palette colour', (tester) async {
    final id = await tags.create('VGC');
    await open(tester);

    await menu(tester, 'VGC', 'Colour');
    await tester.tap(find.byTooltip(kTagPalette.first.$2));
    await tester.pumpAndSettle();

    expect((await tags.getByIdOrNull(id))!.color, kTagPalette.first.$1);
    await cleanUp(tester);
  });

  testWidgets('delete shows the usage and strips the tag', (tester) async {
    final id = await tags.create('VGC');
    final team = await db.into(db.teams).insert(
        TeamsCompanion(name: const Value('Rain'), tagIds: Value([id])));
    await open(tester);
    expect(find.text('1 team'), findsOneWidget);

    await menu(tester, 'VGC', 'Delete');
    expect(find.text('Delete "VGC"? It will be removed from 1 team.'),
        findsOneWidget);
    await tester.tap(find.widgetWithText(FilledButton, 'Delete'));
    await tester.pumpAndSettle();

    expect(find.text('No tags yet'), findsOneWidget);
    expect((await TeamRepository(db).getById(team)).tagIds, isEmpty);
    await cleanUp(tester);
  });
}
