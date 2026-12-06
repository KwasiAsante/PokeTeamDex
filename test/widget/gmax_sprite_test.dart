import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/features/pokedex/models/resolved_pokemon.dart';
import 'package:poke_team_dex/features/pokedex/providers/resolved_pokemon_provider.dart';
import 'package:poke_team_dex/features/teams/presentation/instance_picker_sheet.dart';
import 'package:poke_team_dex/features/teams/presentation/teams_screen.dart';
import 'package:poke_team_dex/features/teams/providers/team_detail_providers.dart';
import 'package:poke_team_dex/services/format/format_providers.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_species_entry.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart';
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_resolved_providers.dart';
import 'package:poke_team_dex/shared/widgets/fallback_network_image.dart';
import 'package:poke_team_dex/shared/widgets/pokemon_sprite.dart';

import '../helpers/gmax_fixtures.dart';

// #515: the team list and the instance picker pick the G-Max variety with the
// same lookup as the team detail card. They used to match loosely on the form
// name (falling back to "the first G-Max variety"), and the instance picker
// never checked G-Max for a slot that also had a form.

TeamSlot _slot(int pokemonId,
        {String? form, bool gmax = true, bool shiny = false}) =>
    TeamSlot(
      id: 1,
      teamId: 1,
      slot: 1,
      pokemonId: pokemonId,
      formName: form,
      isShiny: shiny,
      syncStatus: 'synced',
      isDeleted: false,
      isMegaEvolved: false,
      hasGigantamax: gmax,
      gigantamaxEnabled: gmax,
      isAlpha: false,
      createdAt: DateTime(2024),
      updatedAt: DateTime(2024),
    );

ResolvedPokemon _resolved(int id) {
  final name = kGmaxTestDefaultNames[id]!;
  return ResolvedPokemon(
    detail: PokemonEntry(
        id: id, name: name, height: 10, weight: 100, types: const ['normal']),
    species: PokemonSpeciesEntry(
        id: id, name: name, eggGroups: const [], flavorTextEntries: const []),
    cosmeticForms: const [],
    spriteUrls: gmaxTestSprites(name),
  );
}

List<Override> _overrides() => [
      allFormatsProvider.overrideWith((_) async => []),
      resolvedPokemonProvider.overrideWith((ref, key) async => _resolved(key.id)),
      pokemonVarietiesProvider
          .overrideWith((ref, key) async => kGmaxTestVarieties[key.id]!),
      pokemonFormsProvider
          .overrideWith((ref, key) async => const <FormBackendData>[]),
    ];

Future<String> _teamListIcon(WidgetTester tester, TeamSlot slot) async {
  await tester.pumpWidget(ProviderScope(
    overrides: _overrides(),
    child: MaterialApp(
      home: Scaffold(
        body: TeamSlotSprite(
          slot: slot,
          formatLabel: null,
          width: 40,
          height: 30,
          cacheWidth: 40,
          cacheHeight: 30,
        ),
      ),
    ),
  ));
  await tester.pumpAndSettle();
  // G-Max draws the icon three times (two blurred copies for its aura); all
  // use the same URLs.
  return tester
      .widget<FallbackNetworkImage>(find.byType(FallbackNetworkImage).first)
      .urls
      .first;
}

Future<String?> _pickerArt(WidgetTester tester, TeamSlot slot) async {
  await tester.pumpWidget(ProviderScope(
    overrides: [
      ..._overrides(),
      linkableSlotsProvider.overrideWith((ref, _) async => [slot]),
      allTeamsProvider.overrideWith((ref) => Stream.value(const <Team>[])),
    ],
    child: MaterialApp(
      home: Scaffold(
        body: InstancePickerSheet(
          originSlot: _slot(1, gmax: false),
          forwardDirection: true,
          onPick: (_) {},
        ),
      ),
    ),
  ));
  await tester.pumpAndSettle();
  final sprite = tester.widget<PokemonSprite>(find.byType(PokemonSprite));
  return sprite.shiny ? sprite.shinyUrl : sprite.defaultUrl;
}

void main() {
  group('Team list slot icon: G-Max (#515)', () {
    testWidgets('Charizard shows the -gmax icon', (tester) async {
      expect(await _teamListIcon(tester, _slot(6)),
          'https://s/charizard-gmax-icon.png');
    });

    testWidgets('Urshifu Rapid Strike shows its own G-Max, not the first listed',
        (tester) async {
      expect(await _teamListIcon(tester, _slot(892, form: 'urshifu-rapid-strike')),
          'https://s/urshifu-rapid-strike-gmax-icon.png');
    });

    testWidgets('Toxtricity (Amped, default) shows the amped G-Max',
        (tester) async {
      expect(await _teamListIcon(tester, _slot(849)),
          'https://s/toxtricity-amped-gmax-icon.png');
    });

    testWidgets('G-Max off shows the base icon', (tester) async {
      expect(await _teamListIcon(tester, _slot(6, gmax: false)),
          'https://s/charizard-icon.png');
    });
  });

  group('Instance picker: G-Max (#515)', () {
    testWidgets('a form slot with G-Max shows the form\'s G-Max',
        (tester) async {
      expect(await _pickerArt(tester, _slot(849, form: 'toxtricity-low-key')),
          'https://s/toxtricity-low-key-gmax.png');
    });

    testWidgets('shiny Charizard shows the G-Max shiny art', (tester) async {
      expect(await _pickerArt(tester, _slot(6, shiny: true)),
          'https://s/charizard-gmax-shiny.png');
    });

    testWidgets('G-Max off shows the base art', (tester) async {
      expect(await _pickerArt(tester, _slot(6, gmax: false)),
          'https://s/charizard.png');
    });
  });
}
