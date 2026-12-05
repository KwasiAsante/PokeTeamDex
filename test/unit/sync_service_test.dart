import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/database/repositories/meta_repository.dart';
import 'package:poke_team_dex/database/repositories/pokemon_instance_repository.dart';
import 'package:poke_team_dex/database/repositories/sync_queue_repository.dart';
import 'package:poke_team_dex/database/repositories/tag_repository.dart';
import 'package:poke_team_dex/database/repositories/team_folder_repository.dart';
import 'package:poke_team_dex/database/repositories/team_repository.dart';
import 'package:poke_team_dex/database/repositories/team_slot_repository.dart';
import 'package:poke_team_dex/services/api/team_sync_api.dart';
import 'package:poke_team_dex/services/sync/sync_providers.dart';
import 'package:poke_team_dex/services/sync/sync_service.dart';
import 'package:poke_team_dex/services/sync/sync_status.dart';

// ── Mocks ─────────────────────────────────────────────────────────────────────

class MockSyncQueue extends Mock implements SyncQueueRepository {}
class MockFolderRepo extends Mock implements TeamFolderRepository {}
class MockTeamRepo extends Mock implements TeamRepository {}
class MockSlotRepo extends Mock implements TeamSlotRepository {}
class MockInstanceRepo extends Mock implements PokemonInstanceRepository {}
class MockTagRepo extends Mock implements TagRepository {}
class MockMetaRepo extends Mock implements MetaRepository {}
class MockTeamSyncApi extends Mock implements TeamSyncApi {}
class MockAppDatabase extends Mock implements AppDatabase {
  // Mocktail can't match `transaction`'s generic type argument reliably via
  // `when()`/`any()`, so run the action straight through — the merge/write
  // calls inside still hit the other (stubbed) repository mocks as normal.
  @override
  Future<T> transaction<T>(Future<T> Function() action, {bool requireNew = false}) =>
      action();
}

/// Simple spy that records which state-transition methods were called.
class _FakeNotifier implements SyncNotifier {
  final calls = <String>[];
  @override void setSyncing() => calls.add('syncing');
  @override void setSuccess() => calls.add('success');
  @override void setError(String message) => calls.add('error:$message');
}

// ── Helpers ───────────────────────────────────────────────────────────────────

/// Empty pull response — no remote entities to merge.
const _emptyPull = <String, dynamic>{
  'folders': [],
  'teams': [],
  'slots': [],
  'instances': [],
};

/// No local tags: the heal step and the pull's tag id map read these.
MockTagRepo _emptyTagRepo() {
  final repo = MockTagRepo();
  when(repo.getAll).thenAnswer((_) async => []);
  when(repo.getUnsynced).thenAnswer((_) async => []);
  return repo;
}

SyncService _makeService({
  required MockSyncQueue syncQueue,
  required MockTeamSyncApi api,
  required MockMetaRepo metaRepo,
  required _FakeNotifier notifier,
}) =>
    SyncService(
      syncQueue: syncQueue,
      folderRepo: MockFolderRepo(),
      teamRepo: MockTeamRepo(),
      slotRepo: MockSlotRepo(),
      instanceRepo: MockInstanceRepo(),
      tagRepo: _emptyTagRepo(),
      metaRepo: metaRepo,
      api: api,
      db: MockAppDatabase(),
      notifier: notifier,
    );

void main() {
  late MockSyncQueue syncQueue;
  late MockTeamSyncApi api;
  late MockMetaRepo metaRepo;
  late _FakeNotifier notifier;

  setUp(() {
    syncQueue = MockSyncQueue();
    api = MockTeamSyncApi();
    metaRepo = MockMetaRepo();
    notifier = _FakeNotifier();
  });

  group('SyncService.run', () {
    test('no-ops when token is null', () async {
      final svc = _makeService(
        syncQueue: syncQueue, api: api, metaRepo: metaRepo, notifier: notifier,
      );
      await svc.run(token: null);
      expect(notifier.calls, isEmpty);
    });

    test('no-ops when token is empty string', () async {
      final svc = _makeService(
        syncQueue: syncQueue, api: api, metaRepo: metaRepo, notifier: notifier,
      );
      await svc.run(token: '');
      expect(notifier.calls, isEmpty);
    });

    test('no-ops when already running (second call skipped)', () async {
      // Return a pending op on first call, then hang on pushBatch so the
      // service stays "running". We check that a concurrent second call
      // returns immediately without touching the notifier a second time.
      when(() => syncQueue.getPending()).thenAnswer((_) async => []);
      when(() => metaRepo.get(any())).thenAnswer((_) async => null);
      when(() => api.pullSince(any())).thenAnswer((_) async => _emptyPull);

      final svc = _makeService(
        syncQueue: syncQueue, api: api, metaRepo: metaRepo, notifier: notifier,
      );

      final first = svc.run(token: 'tok');
      final second = svc.run(token: 'tok'); // should be a no-op
      await Future.wait([first, second]);

      // setSyncing should only have been called once.
      expect(notifier.calls.where((c) => c == 'syncing'), hasLength(1));
    });

    test('setSuccess when push queue empty and pull succeeds', () async {
      when(() => syncQueue.getPending()).thenAnswer((_) async => []);
      when(() => metaRepo.get(any())).thenAnswer((_) async => null);
      when(() => metaRepo.set(any(), any())).thenAnswer((_) async {});
      when(() => api.pullSince(any())).thenAnswer((_) async => _emptyPull);

      final svc = _makeService(
        syncQueue: syncQueue, api: api, metaRepo: metaRepo, notifier: notifier,
      );
      await svc.run(token: 'tok');

      expect(notifier.calls, ['syncing', 'success']);
    });

    test('setError(retry message) when push fails with DioException but pull succeeds', () async {
      // Return one active op so drain tries to push.
      final op = PendingSyncOp(
        id: 1,
        operation: 'create',
        entityType: 'team_folder',
        entityId: 1,
        payload: '{"name":"Foo"}',
        attempts: 0,
        createdAt: DateTime(2024),
      );
      when(() => syncQueue.getPending()).thenAnswer((_) async => [op]);
      when(() => syncQueue.markAttempted(any(), any())).thenAnswer((_) async {});

      // pushBatch throws a DioException.
      when(() => api.pushBatch(any())).thenThrow(
        DioException(requestOptions: RequestOptions()),
      );

      when(() => metaRepo.get(any())).thenAnswer((_) async => null);
      when(() => metaRepo.set(any(), any())).thenAnswer((_) async {});
      when(() => api.pullSince(any())).thenAnswer((_) async => _emptyPull);

      final svc = _makeService(
        syncQueue: syncQueue, api: api, metaRepo: metaRepo, notifier: notifier,
      );
      await svc.run(token: 'tok');

      expect(notifier.calls.first, 'syncing');
      expect(
        notifier.calls.last,
        startsWith('error:Some changes failed to sync'),
      );
    });

    test('setError with pull exception message when pull throws', () async {
      when(() => syncQueue.getPending()).thenAnswer((_) async => []);
      when(() => metaRepo.get(any())).thenAnswer((_) async => null);
      when(() => api.pullSince(any()))
          .thenThrow(Exception('network timeout'));

      final svc = _makeService(
        syncQueue: syncQueue, api: api, metaRepo: metaRepo, notifier: notifier,
      );
      await svc.run(token: 'tok');

      expect(notifier.calls.first, 'syncing');
      expect(notifier.calls.last, contains('error:'));
      expect(notifier.calls.last, contains('network timeout'));
    });
    // ── 401: the token was rejected (#438) ──────────────────────────────────

    DioException unauthorized() {
      final req = RequestOptions(path: '/sync/pull');
      return DioException(
        requestOptions: req,
        response: Response(requestOptions: req, statusCode: 401),
        type: DioExceptionType.badResponse,
      );
    }

    test('401 on push keeps ops queued, skips pull, shows session expired', () async {
      final op = PendingSyncOp(
        id: 1,
        operation: 'delete',
        entityType: 'team_folder',
        entityId: 1,
        payload: '{"remote_id":"7"}', // reaches pushBatch with no repo reads
        attempts: 4, // one more counted attempt would delete it
        createdAt: DateTime(2024),
      );
      when(() => syncQueue.getPending()).thenAnswer((_) async => [op]);
      when(() => api.pushBatch(any())).thenThrow(unauthorized());
      when(() => syncQueue.delete(any())).thenAnswer((_) async => 1);
      when(() => syncQueue.markAttempted(any(), any())).thenAnswer((_) async {});

      final svc = _makeService(
        syncQueue: syncQueue, api: api, metaRepo: metaRepo, notifier: notifier,
      );
      await svc.run(token: 'tok');

      verifyNever(() => syncQueue.markAttempted(any(), any()));
      verifyNever(() => syncQueue.delete(any()));
      verifyNever(() => api.pullSince(any()));
      expect(notifier.calls, ['syncing', 'error:$kSessionExpiredMessage']);
    });

    test('401 on pull shows session expired, not the raw DioException', () async {
      when(() => syncQueue.getPending()).thenAnswer((_) async => []);
      when(() => metaRepo.get(any())).thenAnswer((_) async => null);
      when(() => api.pullSince(any())).thenThrow(unauthorized());

      final svc = _makeService(
        syncQueue: syncQueue, api: api, metaRepo: metaRepo, notifier: notifier,
      );
      await svc.run(token: 'tok');

      expect(notifier.calls, ['syncing', 'error:$kSessionExpiredMessage']);
    });

    test('can run again after a 401 (running flag reset)', () async {
      when(() => syncQueue.getPending()).thenAnswer((_) async => []);
      when(() => metaRepo.get(any())).thenAnswer((_) async => null);
      when(() => api.pullSince(any())).thenThrow(unauthorized());

      final svc = _makeService(
        syncQueue: syncQueue, api: api, metaRepo: metaRepo, notifier: notifier,
      );
      await svc.run(token: 'tok');
      await svc.run(token: 'tok');

      expect(notifier.calls.where((c) => c == 'syncing'), hasLength(2));
    });
  });
}
