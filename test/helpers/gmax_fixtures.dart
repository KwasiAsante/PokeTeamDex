import 'package:poke_team_dex/services/pokemon_resolved/models.dart';

/// Backend varieties for the G-Max tests (#515), shaped like prod's
/// `/pokemon/varieties/{id}`: each G-Max variety is `<form or default>-gmax`
/// with its own sprite service URLs. Every URL is `https://s/NAME.png` (plus
/// `-shiny`, `-art`, `-icon` variants), so a test can tell which variety an
/// image came from.
SpriteUrlsFull gmaxTestSprites(String name) => SpriteUrlsFull(
      home: 'https://s/$name.png',
      homeShiny: 'https://s/$name-shiny.png',
      officialArtwork: 'https://s/$name-art.png',
      officialArtworkShiny: 'https://s/$name-art-shiny.png',
      icon: 'https://s/$name-icon.png',
      iconShiny: 'https://s/$name-icon-shiny.png',
    );

VarietyBackendData _variety(String name, int id,
        {bool gmax = false, bool mega = false, String? item}) =>
    VarietyBackendData(
      name: name,
      pokemonId: id,
      isDefault: false,
      isGmax: gmax,
      isMega: mega,
      associatedItem: item,
      spriteUrls: gmaxTestSprites(name),
    );

/// Default variety names (the backend's `/resolved` `name`).
const kGmaxTestDefaultNames = {
  6: 'charizard',
  892: 'urshifu-single-strike',
  849: 'toxtricity-amped',
};

final kGmaxTestVarieties = <int, List<VarietyBackendData>>{
  6: [
    _variety('charizard-mega-x', 10034, mega: true, item: 'charizardite-x'),
    _variety('charizard-mega-y', 10035, mega: true, item: 'charizardite-y'),
    _variety('charizard-gmax', 10196, gmax: true),
  ],
  // Listed in prod's order: the single-strike G-Max first, so a "first
  // isGmax" lookup would pick the wrong one for Rapid Strike.
  892: [
    _variety('urshifu-rapid-strike', 10191),
    _variety('urshifu-single-strike-gmax', 10226, gmax: true),
    _variety('urshifu-rapid-strike-gmax', 10227, gmax: true),
  ],
  849: [
    _variety('toxtricity-low-key', 10184),
    _variety('toxtricity-amped-gmax', 10219, gmax: true),
    _variety('toxtricity-low-key-gmax', 10228, gmax: true),
  ],
};
