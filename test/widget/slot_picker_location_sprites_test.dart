import 'package:drift/drift.dart' show Value;
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/features/locations/presentation/location_detail_screen.dart';
import 'package:poke_team_dex/features/locations/providers/locations_provider.dart';
import 'package:poke_team_dex/features/pokedex/models/resolved_pokemon.dart';
import 'package:poke_team_dex/features/pokedex/providers/pokemon_list_provider.dart';
import 'package:poke_team_dex/features/pokedex/providers/resolved_pokemon_provider.dart';
import 'package:poke_team_dex/features/teams/presentation/slot_picker_screen.dart';
import 'package:poke_team_dex/services/format/format_providers.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_list_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_species_entry.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart';
import 'package:poke_team_dex/shared/widgets/fallback_network_image.dart';
import 'package:poke_team_dex/shared/widgets/pokemon_sprite.dart';

import '../helpers/test_app.dart';
import '../helpers/test_database.dart';

// #517: the slot picker showed PokéAPI list artwork (or a GitHub URL built
// from the id) and location detail a Showdown gen 5 URL built from the name.
// Both now show the backend's sprite URLs (#360), so sprite admin pins apply.

ResolvedPokemon _resolved(int id, String name) => ResolvedPokemon(
      detail: PokemonEntry(
          id: id, name: name, height: 10, weight: 100, types: const ['normal']),
      species: PokemonSpeciesEntry(
          id: id, name: name, eggGroups: const [], flavorTextEntries: const []),
      cosmeticForms: const [],
      spriteUrls: SpriteUrlsFull(
        home: 'https://s/$name-home.png',
        officialArtwork: 'https://s/$name-art.png',
        icon: 'https://s/$name-icon.png',
      ),
    );

const _names = {25: 'pikachu', 10091: 'rattata-alola'};

final _resolvedOverride = resolvedPokemonProvider
    .overrideWith((ref, key) async => _resolved(key.id, _names[key.id]!));

Future<void> _cleanUp(WidgetTester tester) async {
  await tester.pumpWidget(const SizedBox());
  await tester.pump(const Duration(milliseconds: 1));
}

void main() {
  testWidgets('slot picker: a tile shows the backend official artwork',
      (tester) async {
    final db = openTestDatabase();
    final teamId = await db
        .into(db.teams)
        .insert(const TeamsCompanion(name: Value('Team')));
    // PokéAPI list data with its own artwork: must not be what's shown.
    final entry = PokemonListEntry.fromJson({
      'name': 'pikachu',
      'url': 'https://pokeapi.co/api/v2/pokemon/25/',
      'sprites': {
        'other': {
          'official-artwork': {'front_default': 'https://pokeapi/25.png'},
        },
      },
    });

    await pumpTestApp(
      tester,
      SlotPickerScreen(teamId: teamId, slotNumber: 1),
      db: db,
      extraOverrides: [
        allFormatsProvider.overrideWith((_) async => []),
        pokemonListProvider.overrideWith((ref) async => [entry]),
        _resolvedOverride,
      ],
    );
    await tester.pumpAndSettle();

    final tile = find.widgetWithText(ListTile, 'Pikachu');
    expect(tile, findsOneWidget);
    final sprite = tester.widget<PokemonSprite>(
        find.descendant(of: tile, matching: find.byType(PokemonSprite)));
    expect(sprite.defaultUrl, 'https://s/pikachu-art.png');
    await _cleanUp(tester);
  });

  testWidgets(
      'location detail: an encounter shows the backend icon for its id',
      (tester) async {
    final db = openTestDatabase();
    Map<String, dynamic> encounter(String name, int id) => {
          'pokemon': {
            'name': name,
            'url': 'https://pokeapi.co/api/v2/pokemon/$id/',
          },
          'version_details': [
            {
              'version': {'name': 'sun'},
              'encounter_details': [
                {
                  'method': {'name': 'walk'},
                  'min_level': 3,
                  'max_level': 5,
                  'chance': 30,
                },
              ],
            },
          ],
        };

    await pumpTestApp(
      tester,
      const LocationDetailScreen(locationName: 'route-1'),
      db: db,
      extraOverrides: [
        locationDetailProvider.overrideWith((ref, _) async => {
              'region': {'name': 'alola'},
              'areas': [
                {'name': 'route-1-area'},
              ],
            }),
        locationAreaProvider.overrideWith((ref, _) async => {
              'pokemon_encounters': [
                encounter('pikachu', 25),
                // A regional form keeps its variety id.
                encounter('rattata-alola', 10091),
              ],
            }),
        _resolvedOverride,
      ],
    );
    await tester.pumpAndSettle();

    final urls = tester
        .widgetList<FallbackNetworkImage>(find.byType(FallbackNetworkImage))
        .map((w) => w.urls.first)
        .toList();
    expect(urls, [
      'https://s/pikachu-icon.png',
      'https://s/rattata-alola-icon.png',
    ]);
    final all = tester
        .widgetList<FallbackNetworkImage>(find.byType(FallbackNetworkImage))
        .expand((w) => w.urls);
    expect(all.where((u) => u.contains('pokemonshowdown')), isEmpty);
    await _cleanUp(tester);
  });
}
