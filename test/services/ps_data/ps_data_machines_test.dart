// The bundled shared/machines.json (#538): PsDataService loads and indexes it
// for the offline catalog and learnsets. Uses the real asset, so this also
// fails if pubspec.yaml stops bundling it.

import 'package:flutter_test/flutter_test.dart';
import 'package:poke_team_dex/services/pokemon_resolved/models.dart';
import 'package:poke_team_dex/services/pokemon_resolved/pokemon_resolved_providers.dart';
import 'package:poke_team_dex/services/ps_data/ps_data_service.dart';

void main() {
  late PsDataService psData;

  setUpAll(() async {
    TestWidgetsFlutterBinding.ensureInitialized();
    psData = PsDataService();
    await psData.initialize();
  });

  test('items: label, kind, first gen and every game', () {
    final tm02 = psData.machineItem('tm02')!;
    expect(tm02['label'], 'TM02');
    expect(tm02['kind'], 'tm');
    final games = {
      for (final m in tm02['machines'] as List) (m as Map)['version_group']: (m['move'], m['type']),
    };
    expect(games['scarlet-violet'], ('charm', 'fairy'));
    expect(psData.machineItem('tm51')!['first_gen'], 4);
    expect(psData.machineItem('leftovers'), isNull);
  });

  test('moves: which machine teaches it in each game', () {
    expect(psData.machineFor('scarlet-violet', 'charm'), 'tm02');
    expect(psData.machineFor('red-blue', 'thunderbolt'), 'tm24');
    expect(psData.machineFor('scarlet-violet', 'tackle'), isNull);
    expect(psData.machinesForMove('charm').map((m) => m.item), contains('tm02'));
    expect(psData.versionGroupGen('legends-za'), 9);
  });

  test('offline learnsets get the TM of each machine row', () {
    final moves = withMachineItems([
      const MoveSummary(name: 'thunderbolt', learnDetails: [
        MoveLearnDetail(versionGroup: 'red-blue', method: 'machine', level: 0),
        MoveLearnDetail(versionGroup: 'red-blue', method: 'level-up', level: 26),
      ]),
    ], psData);
    expect(moves.single.learnDetails.map((d) => d.machine), ['tm24', null]);
  });
}
