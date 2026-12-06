import 'dart:async';

import 'package:drift/drift.dart' show Value;
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/features/pokedex/models/resolved_pokemon.dart';
import 'package:poke_team_dex/features/pokedex/providers/pokemon_detail_provider.dart';
import 'package:poke_team_dex/features/pokedex/providers/resolved_pokemon_provider.dart';
import 'package:poke_team_dex/features/teams/presentation/team_detail_screen.dart';
import 'package:poke_team_dex/services/format/format_providers.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_form_entry.dart';
import 'package:poke_team_dex/services/pokeapi/models/pokemon_species_entry.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart';
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_resolved_providers.dart';
import 'package:poke_team_dex/shared/widgets/pokemon_sprite.dart';
import 'package:poke_team_dex/shared/widgets/type_badge.dart';

import '../helpers/gmax_fixtures.dart';
import '../helpers/test_app.dart';
import '../helpers/test_database.dart';

// ── Fixtures ──────────────────────────────────────────────────────────────

ResolvedPokemon _resolved(
  int id,
  String name,
  List<String> types, {
  List<PokemonFormEntry> cosmeticForms = const [],
}) =>
    ResolvedPokemon(
      detail: PokemonEntry(
        id: id,
        name: name,
        height: 10,
        weight: 100,
        types: types,
        formNames: [name],
      ),
      species: PokemonSpeciesEntry(
        id: id,
        name: name,
        eggGroups: const [],
        flavorTextEntries: const [],
      ),
      cosmeticForms: cosmeticForms,
      spriteUrls: SpriteUrlsFull(home: 'https://s/$name.png'),
    );

final _pokemon = {
  // Variety form: Rotom-Wash changes type.
  479: _resolved(479, 'rotom', ['electric', 'ghost']),
  // Form-entry cosmetic: Shellos East Sea has no /pokemon resource.
  422: _resolved(422, 'shellos', ['water'], cosmeticForms: [
    PokemonFormEntry(
        id: 10039, name: 'shellos-east', formName: 'east', isDefault: false),
  ]),
  // Mega, triggered by a move.
  384: _resolved(384, 'rayquaza', ['dragon', 'flying']),
  // G-Max (#515): Charizard, and the two-form G-Max species.
  6: _resolved(6, 'charizard', ['fire', 'flying']),
  892: _resolved(892, 'urshifu-single-strike', ['fighting', 'dark']),
  849: _resolved(849, 'toxtricity-amped', ['electric', 'poison']),
  // Plain.
  25: _resolved(25, 'pikachu', ['electric']),
};

final _varieties = <int, List<VarietyBackendData>>{
  ...kGmaxTestVarieties,
  479: const [
    VarietyBackendData(name: 'rotom', pokemonId: 479, isDefault: true),
    VarietyBackendData(
      name: 'rotom-wash',
      pokemonId: 10009,
      isDefault: false,
      types: ['electric', 'water'],
      spriteUrls: SpriteUrlsFull(home: 'https://s/rotom-wash.png'),
    ),
  ],
  384: const [
    VarietyBackendData(name: 'rayquaza', pokemonId: 384, isDefault: true),
    VarietyBackendData(
      name: 'rayquaza-mega',
      pokemonId: 10079,
      isDefault: false,
      isMega: true,
      associatedMove: 'dragon-ascent',
      types: ['dragon', 'flying'],
      spriteUrls: SpriteUrlsFull(home: 'https://s/rayquaza-mega.png'),
    ),
  ],
};

final _forms = {
  422: const [
    FormBackendData(name: 'shellos', isDefault: true),
    FormBackendData(
      name: 'shellos-east',
      isDefault: false,
      spriteUrls: SpriteUrlsFull(home: 'https://s/shellos-east.png'),
    ),
  ],
};

// ── Harness ───────────────────────────────────────────────────────────────

class _Calls {
  final forms = <int>[];
  final varieties = <int>[];
  final byName = <String>[];
}

Future<_Calls> _pumpSlot(
  WidgetTester tester,
  TeamSlotsCompanion slot,
) async {
  final db = openTestDatabase();
  final teamId = await db.into(db.teams).insert(const TeamsCompanion(
        name: Value('Team'),
      ));
  await db.into(db.teamSlots).insert(slot.copyWith(
        teamId: Value(teamId),
        slot: const Value(1), // positions are 1-based
      ));

  final calls = _Calls();
  await pumpTestApp(
    tester,
    TeamDetailScreen(teamId: teamId),
    db: db,
    extraOverrides: [
      allFormatsProvider.overrideWith((_) async => []),
      generalFormatsProvider.overrideWith((_) async => []),
      gameFormatsProvider.overrideWith((_) async => []),
      resolvedPokemonProvider
          .overrideWith((ref, key) async => _pokemon[key.id]!),
      pokemonFormsProvider.overrideWith((ref, key) async {
        calls.forms.add(key.id);
        return _forms[key.id] ?? const [];
      }),
      pokemonVarietiesProvider.overrideWith((ref, key) async {
        calls.varieties.add(key.id);
        return _varieties[key.id] ?? const [];
      }),
      pokemonByNameProvider.overrideWith((ref, name) {
        calls.byName.add(name);
        return Completer<PokemonEntry>().future;
      }),
    ],
  );
  await tester.pumpAndSettle();
  return calls;
}

Future<void> _cleanUp(WidgetTester tester) async {
  await tester.pumpWidget(const SizedBox());
  await tester.pump(const Duration(milliseconds: 1));
}

List<String> _types(WidgetTester tester) =>
    tester.widgetList<TypeBadge>(find.byType(TypeBadge)).map((b) => b.type).toList();

String? _sprite(WidgetTester tester) =>
    tester.widget<PokemonSprite>(find.byType(PokemonSprite).first).defaultUrl;

// ── Tests ─────────────────────────────────────────────────────────────────

void main() {
  // #499: the slot card used to request forms and varieties for every slot,
  // though it only reads them for an active form or Mega.
  group('Team detail slot card: forms/varieties requests (#499)', () {
    testWidgets('a plain slot requests neither', (tester) async {
      final calls = await _pumpSlot(
          tester, const TeamSlotsCompanion(pokemonId: Value(25)));

      expect(_sprite(tester), 'https://s/pikachu.png');
      expect(calls.forms, isEmpty);
      expect(calls.varieties, isEmpty);
      await _cleanUp(tester);
    });

    testWidgets('a plain slot with the G-Max factor but G-Max off requests '
        'neither and shows the base art', (tester) async {
      final calls = await _pumpSlot(
        tester,
        const TeamSlotsCompanion(
          pokemonId: Value(6),
          hasGigantamax: Value(true),
        ),
      );

      expect(_sprite(tester), 'https://s/charizard.png');
      expect(calls.forms, isEmpty);
      expect(calls.varieties, isEmpty);
      await _cleanUp(tester);
    });
    testWidgets('a variety form (Rotom-Wash) still shows its types and sprite',
        (tester) async {
      final calls = await _pumpSlot(
        tester,
        const TeamSlotsCompanion(
          pokemonId: Value(479),
          formName: Value('rotom-wash'),
        ),
      );

      expect(calls.varieties, contains(479));
      expect(_types(tester), ['electric', 'water']);
      expect(_sprite(tester), 'https://s/rotom-wash.png');
      await _cleanUp(tester);
    });

    testWidgets(
        'a form-entry cosmetic (Shellos East) still shows its sprite, '
        'without pokemonByNameProvider', (tester) async {
      final calls = await _pumpSlot(
        tester,
        const TeamSlotsCompanion(
          pokemonId: Value(422),
          formName: Value('shellos-east'),
        ),
      );

      expect(calls.forms, contains(422));
      expect(_sprite(tester), 'https://s/shellos-east.png');
      expect(calls.byName, isEmpty);
      await _cleanUp(tester);
    });

    testWidgets('a Mega slot requests varieties only and shows the Mega art',
        (tester) async {
      final calls = await _pumpSlot(
        tester,
        const TeamSlotsCompanion(
          pokemonId: Value(384),
          isMegaEvolved: Value(true),
          move1: Value('dragon-ascent'),
        ),
      );

      expect(calls.varieties, contains(384));
      expect(calls.forms, isEmpty);
      expect(_sprite(tester), 'https://s/rayquaza-mega.png');
      await _cleanUp(tester);
    });
  });

  // #515: G-Max art used to come from PokéAPI (pokemonByNameProvider) with a
  // client-built GitHub HOME URL, ignoring the sprite service and its pins.
  group('Team detail slot card: G-Max art from backend varieties (#515)', () {
    TeamSlotsCompanion gmax(int id, {String? form, bool shiny = false}) =>
        TeamSlotsCompanion(
          pokemonId: Value(id),
          formName: Value(form),
          isShiny: Value(shiny),
          hasGigantamax: const Value(true),
          gigantamaxEnabled: const Value(true),
        );

    testWidgets('Charizard: the -gmax variety, without PokéAPI',
        (tester) async {
      final calls = await _pumpSlot(tester, gmax(6));

      expect(_sprite(tester), 'https://s/charizard-gmax.png');
      expect(calls.varieties, contains(6));
      expect(calls.forms, isEmpty);
      expect(calls.byName, isEmpty);
      await _cleanUp(tester);
    });

    testWidgets('shiny Charizard: the -gmax variety\'s shiny art',
        (tester) async {
      final calls = await _pumpSlot(tester, gmax(6, shiny: true));

      expect(_sprite(tester), 'https://s/charizard-gmax-shiny.png');
      expect(calls.byName, isEmpty);
      await _cleanUp(tester);
    });

    testWidgets('Urshifu Rapid Strike: the rapid-strike G-Max, not the first '
        'listed', (tester) async {
      final calls = await _pumpSlot(tester, gmax(892, form: 'urshifu-rapid-strike'));

      expect(_sprite(tester), 'https://s/urshifu-rapid-strike-gmax.png');
      expect(calls.byName, isEmpty);
      await _cleanUp(tester);
    });

    testWidgets('Urshifu Single Strike (default): its own G-Max',
        (tester) async {
      await _pumpSlot(tester, gmax(892));

      expect(_sprite(tester), 'https://s/urshifu-single-strike-gmax.png');
      await _cleanUp(tester);
    });

    testWidgets('Toxtricity Low Key: the low-key G-Max', (tester) async {
      final calls = await _pumpSlot(tester, gmax(849, form: 'toxtricity-low-key'));

      expect(_sprite(tester), 'https://s/toxtricity-low-key-gmax.png');
      expect(calls.byName, isEmpty);
      await _cleanUp(tester);
    });
  });
}
