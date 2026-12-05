import 'package:dio/dio.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/database/repositories/app_config_repository.dart';
import 'package:poke_team_dex/database/repositories/meta_repository.dart';
import 'package:poke_team_dex/database/repositories/pokemon_instance_repository.dart';
import 'package:poke_team_dex/database/repositories/sync_queue_repository.dart';
import 'package:poke_team_dex/database/repositories/tag_repository.dart';
import 'package:poke_team_dex/database/repositories/team_folder_repository.dart';
import 'package:poke_team_dex/database/repositories/team_repository.dart';
import 'package:poke_team_dex/database/repositories/team_slot_repository.dart';
import 'package:poke_team_dex/services/api/team_sync_api.dart';
import 'package:poke_team_dex/services/sync/sync_providers.dart' show SyncNotifier;
import 'package:poke_team_dex/services/sync/sync_service.dart';
import 'package:poke_team_dex/utils/app_logger.dart';

/// Sync status sink for a run with no UI. [SyncStateNotifier] is a Riverpod
/// notifier and throws when used outside a provider container, so the
/// background run only logs the outcome.
class _LogOnlySyncNotifier implements SyncNotifier {
  @override
  void setSyncing() {}

  @override
  void setSuccess() => AppLogger().i('Background sync complete');

  @override
  void setError(String message) =>
      AppLogger().w('Background sync failed: $message');
}

/// Builds the API client the background sync talks to.
typedef BackgroundSyncApiFactory = TeamSyncApi Function(
    String baseUrl, String token);

TeamSyncApi _defaultApi(String baseUrl, String token) {
  final dio = Dio(BaseOptions(
    baseUrl: baseUrl,
    connectTimeout: const Duration(seconds: 15),
    receiveTimeout: const Duration(seconds: 15),
  ));
  dio.interceptors.add(InterceptorsWrapper(
    onRequest: (options, handler) {
      options.headers['Authorization'] = 'Bearer $token';
      handler.next(options);
    },
  ));
  return TeamSyncApi(dio);
}

/// One sync run outside the app (the Android WorkManager task in
/// `main.dart`), with no Riverpod: builds the repositories and a
/// [SyncService] on [db] and runs it with [token].
///
/// Does nothing when [token] is null or empty (signed out). Returns true
/// when a sync ran.
Future<bool> runBackgroundSync({
  required AppDatabase db,
  required String? token,
  BackgroundSyncApiFactory apiFactory = _defaultApi,
}) async {
  if (token == null || token.isEmpty) return false;

  final syncQueue = SyncQueueRepository(db);
  final baseUrl = await AppConfigRepository(db).getApiBaseUrl();

  await SyncService(
    syncQueue: syncQueue,
    folderRepo: TeamFolderRepository(db),
    teamRepo: TeamRepository(db),
    slotRepo: TeamSlotRepository(db, syncQueue),
    instanceRepo: PokemonInstanceRepository(db, syncQueue),
    tagRepo: TagRepository(db, syncQueue),
    metaRepo: MetaRepository(db),
    api: apiFactory(baseUrl, token),
    db: db,
    notifier: _LogOnlySyncNotifier(),
  // SyncService.run() skips the run without a token (f24d746): pass it, or
  // the background task silently never syncs (#479).
  ).run(token: token);
  return true;
}
