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
}
