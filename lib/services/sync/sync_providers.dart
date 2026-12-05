import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:poke_team_dex/database/database_providers.dart';
import 'package:poke_team_dex/services/api/api_client.dart';
import 'package:poke_team_dex/services/api/team_sync_api.dart';
import 'package:poke_team_dex/services/sync/sync_service.dart';
import 'package:poke_team_dex/services/sync/sync_status.dart';

// ── Sync state ────────────────────────────────────────────────────────────────

/// Minimal interface used by [SyncService] so the notifier can be faked in
/// tests without needing a Riverpod [ProviderContainer].
abstract class SyncNotifier {
  void setSyncing();
  void setSuccess();
  void setError(String message);
}

final syncStateProvider = NotifierProvider<SyncStateNotifier, SyncState>(
  SyncStateNotifier.new,
);

class SyncStateNotifier extends Notifier<SyncState> implements SyncNotifier {
  @override
  SyncState build() => const SyncState();

  // Clear any previous error when starting a new cycle so stale error
  // messages aren't shown while the new sync is in progress.
  @override
  void setSyncing() => state = state.copyWith(
        status: SyncStatus.syncing,
        errorMessage: null,
      );

  @override
  void setSuccess() => state = state.copyWith(
        status: SyncStatus.success,
        lastSyncAt: DateTime.now(),
        errorMessage: null,
      );

  @override
  void setError(String message) => state = state.copyWith(
        status: SyncStatus.error,
        errorMessage: message,
      );

  void setIdle() => state = state.copyWith(status: SyncStatus.idle);
}

// ── Sync service (wired to notifier) ─────────────────────────────────────────

final syncServiceProvider = Provider<SyncService>((ref) {
  return SyncService(
    syncQueue: ref.read(syncQueueRepositoryProvider),
    folderRepo: ref.read(teamFolderRepositoryProvider),
    teamRepo: ref.read(teamRepositoryProvider),
    slotRepo: ref.read(teamSlotRepositoryProvider),
    instanceRepo: ref.read(pokemonInstanceRepositoryProvider),
    tagRepo: ref.read(tagRepositoryProvider),
    metaRepo: ref.read(metaRepositoryProvider),
    api: ref.read(teamSyncApiProvider),
    db: ref.read(appDatabaseProvider),
    notifier: ref.read(syncStateProvider.notifier),
  );
});

// ── Pending ops count ─────────────────────────────────────────────────────────

final pendingSyncCountProvider = StreamProvider<int>((ref) {
  return ref.watch(syncQueueRepositoryProvider).watchPendingCount();
});

// ── Pending ops list ──────────────────────────────────────────────────────────

final pendingSyncOpsProvider = FutureProvider((ref) {
  return ref.watch(syncQueueRepositoryProvider).getPending();
});

// ── Team IDs with pending ops ─────────────────────────────────────────────────
// Returns the set of local team IDs that have at least one pending sync op.
// Includes direct team ops and slot ops (via team_local_id in payload).

final pendingTeamIdsProvider = StreamProvider<Set<int>>((ref) {
  return ref.watch(syncQueueRepositoryProvider).watchPending().map((ops) {
    final ids = <int>{};
    for (final op in ops) {
      if (op.entityType == 'team') {
        ids.add(op.entityId);
      } else if (op.entityType == 'team_slot') {
        final payload = jsonDecode(op.payload) as Map<String, dynamic>;
        final teamLocalId = payload['team_local_id'];
        if (teamLocalId is int) ids.add(teamLocalId);
      }
    }
    return ids;
  });
});

// ── Team IDs with errored ops ─────────────────────────────────────────────────
// Returns the set of local team IDs that have at least one op with >= 3
// failed attempts (PRD threshold). These teams need user attention.

const syncErrorAttemptThreshold = 3;

final errorTeamIdsProvider = StreamProvider<Set<int>>((ref) {
  return ref.watch(syncQueueRepositoryProvider).watchPending().map((ops) {
    final ids = <int>{};
    for (final op in ops.where((o) => o.attempts >= syncErrorAttemptThreshold)) {
      if (op.entityType == 'team') {
        ids.add(op.entityId);
      } else if (op.entityType == 'team_slot') {
        final payload = jsonDecode(op.payload) as Map<String, dynamic>;
        final teamLocalId = payload['team_local_id'];
        if (teamLocalId is int) ids.add(teamLocalId);
      }
    }
    return ids;
  });
});

// ── Backend health ────────────────────────────────────────────────────────────

enum HealthStatus { checking, healthy, unreachable }

final backendHealthProvider =
    FutureProvider.autoDispose<HealthStatus>((ref) async {
  try {
    final dio = ref.read(apiClientProvider).dio;
    final res = await dio.get<Map<String, dynamic>>(
      '/health',
      options: Options(receiveTimeout: const Duration(seconds: 5)),
    );
    return res.statusCode == 200
        ? HealthStatus.healthy
        : HealthStatus.unreachable;
  } catch (_) {
    return HealthStatus.unreachable;
  }
});

// ── PokéAPI health ────────────────────────────────────────────────────────────

final pokeApiHealthProvider =
    FutureProvider.autoDispose<HealthStatus>((ref) async {
  try {
    final dio = Dio(BaseOptions(
      baseUrl: 'https://pokeapi.co',
      connectTimeout: const Duration(seconds: 5),
      receiveTimeout: const Duration(seconds: 5),
    ));
    final res = await dio.get<dynamic>('/api/v2/pokemon/1');
    return res.statusCode == 200
        ? HealthStatus.healthy
        : HealthStatus.unreachable;
  } catch (_) {
    return HealthStatus.unreachable;
  }
});
