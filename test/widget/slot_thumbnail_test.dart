import 'dart:async';

import 'package:drift/drift.dart' show Value;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/features/pokedex/models/resolved_pokemon.dart';
import 'package:poke_team_dex/features/pokedex/providers/resolved_pokemon_provider.dart';
import 'package:poke_team_dex/features/teams/presentation/move_copy_slot_sheet.dart';
import 'package:poke_team_dex/features/teams/presentation/team_detail_screen.dart';
import 'package:poke_team_dex/features/teams/presentation/teams_screen.dart';
import 'package:poke_team_dex/services/format/format_providers.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart';
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_resolved_providers.dart';

import '../helpers/test_app.dart';
import '../helpers/test_database.dart';

// #516: the box → team dialog and the move/copy sheet showed a thumbnail
// built on the client as base-species HOME art (pokemonHomeUrl), so forms,
// Megas, G-Max and shiny were ignored and sprite admin pins bypassed. They
// now show the team list's own icon.

/// Backend data never arrives: the screens stay in their loading states, and
/// nothing here depends on a sprite URL.
final _overrides = [
  allFormatsProvider.overrideWith((_) async => []),
  generalFormatsProvider.overrideWith((_) async => []),
  gameFormatsProvider.overrideWith((_) async => []),
  resolvedPokemonProvider
      .overrideWith((ref, _) => Completer<ResolvedPokemon>().future),
  pokemonVarietiesProvider
      .overrideWith((ref, _) => Completer<List<VarietyBackendData>>().future),
  pokemonFormsProvider
      .overrideWith((ref, _) => Completer<List<FormBackendData>>().future),
];

Future<int> _team(AppDatabase db, String name,
        {bool isBox = false, String? format}) =>
    db.into(db.teams).insert(TeamsCompanion(
          name: Value(name),
          isBox: Value(isBox),
          formatLabel: Value(format),
        ));

Future<int> _slot(AppDatabase db, int teamId, int position, int pokemonId) =>
    db.into(db.teamSlots).insert(TeamSlotsCompanion(
          teamId: Value(teamId),
          slot: Value(position),
          pokemonId: Value(pokemonId),
        ));

Future<void> _cleanUp(WidgetTester tester) async {
  await tester.pumpWidget(const SizedBox());
  await tester.pump(const Duration(milliseconds: 1));
}

void main() {
  testWidgets('box → team dialog: each slot shows its team list icon',
      (tester) async {
    final db = openTestDatabase();
    final box = await _team(db, 'Box', isBox: true, format: 'gen8ou');
    for (var i = 1; i <= 7; i++) {
      await _slot(db, box, i, 24 + i);
    }

    await pumpTestApp(tester, TeamDetailScreen(teamId: box),
        db: db, extraOverrides: _overrides);
    await tester.pumpAndSettle();
    // Narrow layout: the action is in the AppBar's overflow menu.
    await tester.tap(find.descendant(
        of: find.byType(AppBar), matching: find.byIcon(Icons.more_vert)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Demote to Team'));
    await tester.pumpAndSettle();

    final dialog = find.byType(AlertDialog);
    expect(find.descendant(of: dialog, matching: find.text('Select Pokémon for Team')),
        findsOneWidget);
    final thumbs = tester
        .widgetList<TeamSlotThumbnail>(
            find.descendant(of: dialog, matching: find.byType(TeamSlotThumbnail)))
        .toList();
    expect(thumbs, isNotEmpty);
    expect(thumbs.first.slot.pokemonId, 25);
    // The box's format, so gen-gated forms (Mega, G-Max) match the team list.
    expect(thumbs.first.formatLabel, 'gen8ou');
    await _cleanUp(tester);
  });

  testWidgets('move/copy sheet: an occupied target slot shows its icon',
      (tester) async {
    final db = openTestDatabase();
    final source = await _team(db, 'Source');
    final sourceSlotId = await _slot(db, source, 1, 6);
    final target = await _team(db, 'Target', format: 'gen9ou');
    await _slot(db, target, 1, 25);

    final sourceSlot = await (db.select(db.teamSlots)
          ..where((s) => s.id.equals(sourceSlotId)))
        .getSingle();

    await pumpTestApp(
      tester,
      Consumer(
        builder: (context, ref, _) => Scaffold(
          body: TextButton(
            onPressed: () => showMoveCopySlotSheet(context, ref,
                sourceSlots: [sourceSlot], deleteSource: false),
            child: const Text('Open'),
          ),
        ),
      ),
      db: db,
      extraOverrides: _overrides,
    );
    await tester.tap(find.text('Open'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Target'));
    await tester.pumpAndSettle();

    final occupied = find.widgetWithText(ListTile, 'Slot 1 — replace');
    expect(occupied, findsOneWidget);
    final thumb = tester.widget<TeamSlotThumbnail>(
        find.descendant(of: occupied, matching: find.byType(TeamSlotThumbnail)));
    expect(thumb.slot.pokemonId, 25);
    expect(thumb.formatLabel, 'gen9ou');
    // Empty slots keep the "add" icon.
    expect(
      find.descendant(
          of: find.widgetWithText(ListTile, 'Slot 2 — empty'),
          matching: find.byType(TeamSlotThumbnail)),
      findsNothing,
    );
    await _cleanUp(tester);
  });
}
