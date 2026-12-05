import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/features/pokedex/models/resolved_pokemon.dart';
import 'package:poke_team_dex/features/pokedex/providers/resolved_pokemon_provider.dart';
import 'package:poke_team_dex/features/teams/presentation/teams_screen.dart';
import 'package:poke_team_dex/services/format/format_providers.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart';
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_resolved_providers.dart';

TeamSlot _slot({String? formName}) => TeamSlot(
      id: 1,
      teamId: 1,
      slot: 0,
      pokemonId: 25,
      formName: formName,
      isShiny: false,
      syncStatus: 'synced',
      isDeleted: false,
      isMegaEvolved: false,
      hasGigantamax: false,
      gigantamaxEnabled: false,
      isAlpha: false,
      createdAt: DateTime(2024),
      updatedAt: DateTime(2024),
    );

const _width = 40.0;
const _height = 30.0;

/// Pumps a [TeamSlotSprite] whose backend data never arrives, so it stays in
/// its loading state for the whole test.
Future<void> _pumpLoadingSprite(WidgetTester tester, TeamSlot slot) async {
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        allFormatsProvider.overrideWith((_) async => []),
        resolvedPokemonProvider
            .overrideWith((ref, _) => Completer<ResolvedPokemon>().future),
        pokemonVarietiesProvider
            .overrideWith((ref, _) => Completer<List<VarietyBackendData>>().future),
        pokemonFormsProvider
            .overrideWith((ref, _) => Completer<List<FormBackendData>>().future),
      ],
      child: MaterialApp(
        home: Scaffold(
          body: Center(
            child: TeamSlotSprite(
              slot: slot,
              formatLabel: null,
              width: _width,
              height: _height,
              cacheWidth: 40,
              cacheHeight: 30,
            ),
          ),
        ),
      ),
    ),
  );
  await tester.pump();
}

void main() {
  // #504: one spinner per loading slot cost ~40% of the UI isolate on a large
  // team list (#495), so loading slots show a static, icon-sized box.
  group('TeamSlotSprite loading state', () {
    testWidgets('plain slot shows no spinner and keeps the icon size',
        (tester) async {
      await _pumpLoadingSprite(tester, _slot());

      expect(find.byType(CircularProgressIndicator), findsNothing);
      // Icon box + the 2px right padding every slot sprite has.
      expect(tester.getSize(find.byType(TeamSlotSprite)),
          const Size(_width + 2, _height));
      // Nothing is animating, so the tree settles.
      await tester.pumpAndSettle();
    });

    testWidgets('form slot shows no spinner and keeps the icon size',
        (tester) async {
      await _pumpLoadingSprite(tester, _slot(formName: 'pikachu-alola-cap'));

      expect(find.byType(CircularProgressIndicator), findsNothing);
      expect(tester.getSize(find.byType(TeamSlotSprite)),
          const Size(_width + 2, _height));
      await tester.pumpAndSettle();
    });
  });
}
