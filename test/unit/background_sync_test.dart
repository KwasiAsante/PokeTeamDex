// Background sync (#479): the WorkManager task's sync run must actually push
// and pull when signed in. It used to call SyncService.run() without the
// token, which returns immediately.

import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/database/repositories/app_config_repository.dart';
import 'package:poke_team_dex/database/repositories/sync_queue_repository.dart';
import 'package:poke_team_dex/database/repositories/tag_repository.dart';
import 'package:poke_team_dex/services/api/team_sync_api.dart';
import 'package:poke_team_dex/services/sync/background_sync.dart';
import '../helpers/test_database.dart';

class MockTeamSyncApi extends Mock implements TeamSyncApi {}

void main() {
  late AppDatabase db;
  late MockTeamSyncApi api;
  late List<(String, String)> built;

  setUpAll(() => registerFallbackValue(<Map<String, dynamic>>[]));

  setUp(() {
    db = openTestDatabase();
    api = MockTeamSyncApi();
    built = [];
    when(() => api.pushBatch(any())).thenAnswer((_) async => {'created': []});
    when(() => api.pullSince(any())).thenAnswer((_) async => {
          'folders': <dynamic>[],
          'teams': <dynamic>[],
          'slots': <dynamic>[],
          'instances': <dynamic>[],
        });
  });

  tearDown(() => db.close());

  TeamSyncApi factory(String baseUrl, String token) {
    built.add((baseUrl, token));
    return api;
  }

  test('signed in: pushes queued ops and pulls, using the stored base URL',
      () async {
    await AppConfigRepository(db).setApiBaseUrl('https://example.test');
    await TagRepository(db, SyncQueueRepository(db)).create('VGC');

    final ran = await runBackgroundSync(
        db: db, token: 'tok', apiFactory: factory);

    expect(ran, isTrue);
    expect(built, [('https://example.test', 'tok')]);
    final batch = verify(() => api.pushBatch(captureAny())).captured.single
        as List;
    expect(batch.single['type'], 'tag_create');
    verify(() => api.pullSince(any())).called(1);
  });

  for (final token in [null, '']) {
    test('signed out (token ${token == null ? 'null' : 'empty'}): does nothing',
        () async {
      await TagRepository(db, SyncQueueRepository(db)).create('VGC');

      final ran = await runBackgroundSync(
          db: db, token: token, apiFactory: factory);

      expect(ran, isFalse);
      expect(built, isEmpty);
      verifyNever(() => api.pushBatch(any()));
      expect(await SyncQueueRepository(db).getPending(), hasLength(1));
    });
  }
}
