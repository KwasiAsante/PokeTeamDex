import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

// #360 rule: Pokémon images come from the backend's SpriteUrlsFull (the sprite
// service's choice, admin pins included), never from a URL the app builds.
// HOME artwork was the last one built in widgets (pokemonHomeUrl, removed in
// #516); the only place allowed to know the HOME path is the PokéAPI offline
// fallback in sprite_url_builder.dart.
void main() {
  test('no HOME artwork path in lib/ outside the offline sprite URL builder',
      () {
    const allowed = 'lib/services/pokemon_resolved/sprite_url_builder.dart';
    final homePath = RegExp(r'other/home|sprites/home/');
    final offenders = <String>[];
    final files = Directory('lib')
        .listSync(recursive: true)
        .whereType<File>()
        .where((f) => f.path.endsWith('.dart') && !f.path.endsWith('.g.dart'))
        .where((f) => f.path.replaceAll(r'\', '/') != allowed);
    for (final file in files) {
      final lines = file.readAsLinesSync();
      for (var i = 0; i < lines.length; i++) {
        if (homePath.hasMatch(lines[i])) {
          offenders.add('${file.path}:${i + 1} ${lines[i].trim()}');
        }
      }
    }
    expect(offenders, isEmpty);
  });

  // #517: the slot picker built a GitHub URL and location detail a Showdown
  // one. Sprite hosts belong only in the documented offline fallbacks.
  test('no sprite host URL in lib/ outside the offline fallbacks', () {
    const allowed = {
      'lib/services/pokemon_resolved/sprite_url_builder.dart',
      'lib/services/pokemon_resolved/self_hosted_sprites.dart',
      'lib/data/pokemon_data_resolver.dart',
      'lib/features/pokedex/providers/resolved_pokemon_provider.dart',
    };
    final host =
        RegExp(r'pokemonshowdown\.com/sprites|githubusercontent\.com/PokeAPI/sprites');
    final offenders = <String>[];
    final files = Directory('lib')
        .listSync(recursive: true)
        .whereType<File>()
        .where((f) => f.path.endsWith('.dart') && !f.path.endsWith('.g.dart'))
        .where((f) => !allowed.contains(f.path.replaceAll(r'\', '/')));
    for (final file in files) {
      final lines = file.readAsLinesSync();
      for (var i = 0; i < lines.length; i++) {
        if (host.hasMatch(lines[i])) {
          offenders.add('${file.path}:${i + 1} ${lines[i].trim()}');
        }
      }
    }
    expect(offenders, isEmpty);
  });
}
