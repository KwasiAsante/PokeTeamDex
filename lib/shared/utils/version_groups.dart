/// Display labels for PokéAPI version groups, shared by the move, item and
/// ability detail screens. Covers every version group PokéAPI has, including
/// the Japanese Red/Green and Blue, Colosseum/XD, the DLCs, Legends: Z-A and
/// Mega Dimension (#525).
library;

const Map<String, String> kVersionGroupLabels = {
  'red-green-japan': 'Red/Green (JP)',
  'blue-japan': 'Blue (JP)',
  'red-blue': 'Red/Blue',
  'yellow': 'Yellow',
  'gold-silver': 'Gold/Silver',
  'crystal': 'Crystal',
  'ruby-sapphire': 'Ruby/Sapphire',
  'emerald': 'Emerald',
  'colosseum': 'Colosseum',
  'xd': 'XD',
  'firered-leafgreen': 'FR/LG',
  'diamond-pearl': 'Diamond/Pearl',
  'platinum': 'Platinum',
  'heartgold-soulsilver': 'HG/SS',
  'black-white': 'Black/White',
  'black-2-white-2': 'B2/W2',
  'x-y': 'X/Y',
  'omega-ruby-alpha-sapphire': 'OR/AS',
  'sun-moon': 'Sun/Moon',
  'ultra-sun-ultra-moon': 'US/UM',
  'lets-go-pikachu-lets-go-eevee': "Let's Go",
  'sword-shield': 'Sword/Shield',
  'the-isle-of-armor': 'Isle of Armor',
  'the-crown-tundra': 'Crown Tundra',
  // PokéAPI's name; the "-and-" spelling never occurs but is kept harmless.
  'brilliant-diamond-shining-pearl': 'BD/SP',
  'brilliant-diamond-and-shining-pearl': 'BD/SP',
  'legends-arceus': 'Legends: Arceus',
  'scarlet-violet': 'Scarlet/Violet',
  'the-teal-mask': 'Teal Mask',
  'the-indigo-disk': 'Indigo Disk',
  'legends-za': 'Legends: Z-A',
  'mega-dimension': 'Mega Dimension',
};

/// `scarlet-violet` → `Scarlet/Violet`; an unknown group is title-cased.
String versionGroupLabel(String versionGroup) =>
    kVersionGroupLabels[versionGroup] ??
    versionGroup
        .split('-')
        .map((p) => p.isEmpty ? '' : '${p[0].toUpperCase()}${p.substring(1)}')
        .join(' ');
