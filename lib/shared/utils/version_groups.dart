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

/// Every version group in release order (the Moves tab's game chips, #526).
const List<String> kVersionGroupOrder = [
  'red-green-japan',
  'blue-japan',
  'red-blue',
  'yellow',
  'gold-silver',
  'crystal',
  'ruby-sapphire',
  'colosseum',
  'firered-leafgreen',
  'emerald',
  'xd',
  'diamond-pearl',
  'platinum',
  'heartgold-soulsilver',
  'black-white',
  'black-2-white-2',
  'x-y',
  'omega-ruby-alpha-sapphire',
  'sun-moon',
  'ultra-sun-ultra-moon',
  'lets-go-pikachu-lets-go-eevee',
  'sword-shield',
  'the-isle-of-armor',
  'the-crown-tundra',
  'brilliant-diamond-shining-pearl',
  'legends-arceus',
  'scarlet-violet',
  'the-teal-mask',
  'the-indigo-disk',
  'legends-za',
  'mega-dimension',
];

/// A machine item's label: `tm24` → `TM24`, `hm01` → `HM01` (#526).
String machineLabel(String item) => item.toUpperCase();

/// Sort key for machine items: TMs, then HMs, then TRs, each by number.
(int, int) machineSortKey(String item) {
  const kinds = ['tm', 'hm', 'tr'];
  final kind = item.length > 2 ? kinds.indexOf(item.substring(0, 2)) : -1;
  final number = int.tryParse(item.length > 2 ? item.substring(2) : '') ?? 0;
  return (kind == -1 ? kinds.length : kind, number);
}

/// `scarlet-violet` → `Scarlet/Violet`; an unknown group is title-cased.
String versionGroupLabel(String versionGroup) =>
    kVersionGroupLabels[versionGroup] ??
    versionGroup
        .split('-')
        .map((p) => p.isEmpty ? '' : '${p[0].toUpperCase()}${p.substring(1)}')
        .join(' ');
