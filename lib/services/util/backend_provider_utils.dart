import 'dart:async';
import 'dart:collection';
import 'dart:convert';

import 'package:connectivity_plus/connectivity_plus.dart';
import 'package:flutter/foundation.dart' show kIsWeb, visibleForTesting;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:hive_flutter/hive_flutter.dart';
import 'package:poke_team_dex/utils/app_logger.dart';

/// Hive box name for [withBackendFallback]'s cache. Opened once at app
/// startup (see `main.dart`) alongside the other Hive boxes.
const kBackendFallbackBoxName = 'backend_fallback_cache';

/// Bump whenever a cached payload's schema changes in a way that makes
/// existing Hive entries unreadable or stale (new fields, renamed keys,
/// etc.) — `main.dart` clears the box on the next app start when this
/// doesn't match the stored version.
const kBackendFallbackCacheVersion = 1;

/// Clears [kBackendFallbackBoxName] when [kBackendFallbackCacheVersion] has
/// been bumped since the last run. Call once at startup, after the box has
/// been opened.
Future<void> clearBackendFallbackCacheIfStale() async {
  final box = Hive.box(kBackendFallbackBoxName);
  const versionKey = '__version__';
  final storedVersion = box.get(versionKey) as int? ?? 0;
  if (storedVersion != kBackendFallbackCacheVersion) {
    await box.clear();
    await box.put(versionKey, kBackendFallbackCacheVersion);
  }
}

/// TTL applied when a backend call succeeds — matches the TTL used
/// elsewhere for backend-sourced data (e.g. [PokemonResolvedCache]).
const _kFreshTTL = Duration(days: 7);

/// How old a cache entry must be before an unchanged background refresh
/// rewrites it with a new [_kFreshTTL] expiry (#510): at most one write per
/// key per day, and only for keys the app actually showed.
const _kExtendAfter = Duration(days: 1);

/// TTL applied to a freshly-computed [offlineFallback] result, and the grace
/// window during which an expired cache entry is still accepted rather than
/// treated as a miss (step 2 of the contract below).
const _kStaleTTL = Duration(hours: 24);

/// Thrown when a backend call fails, no usable cache entry exists, and the
/// device has no internet connection to run [offlineFallback] with. Carries
/// a user-visible message — callers should surface it rather than swallow it.
class BackendUnavailableException implements Exception {
  const BackendUnavailableException(this.message);
  final String message;
  @override
  String toString() => message;
}

/// Single fallback contract for every Riverpod provider that reads from the
/// backend catalog/resolver endpoints. Replaces the ad-hoc inline try/catch
/// each provider used to write for itself.
///
/// 1. Try [backendCall]. On success, cache the result for 7 days and return it.
/// 2. On failure, check the Hive cache for [cacheKey]. An entry is accepted
///    even up to 24h past its own expiry (better slightly-stale data than a
///    failed load), matching [_kStaleTTL].
/// 3. If there is no usable cache entry and the device has internet access,
///    run [offlineFallback] — a full, non-degraded reconstruction of the data
///    from PokéAPI + bundled PS data — and cache the result for 24h.
/// 4. If there is no cache entry and no internet, or [offlineFallback] itself
///    fails, throw [BackendUnavailableException] with a user-visible message.
///    Callers must never fabricate an empty/sentinel result here.
///
/// [fromJson]/[toJson] convert between [T] and the `Map<String, dynamic>`
/// wire format stored in the cache — callers whose [T] is a `List` (the
/// common case for catalog providers) should wrap/unwrap it under a single
/// key, e.g. `{'items': [...]}`.
///
/// [box] and [isOnline] default to the real Hive box and a live connectivity
/// check — tests should override both to avoid touching platform channels
/// and to control the online/offline branch deterministically.
///
/// **Stale-while-revalidate** ([revalidate] `true`, #496): a cache entry that
/// hasn't expired is returned at once, without waiting for the backend. Once
/// per [cacheKey] per app session, [backendCall] then runs in the background
/// (at most [kMaxConcurrentRevalidations] at a time):
/// - a payload that differs from the cached one is written to the cache
///   (7 days) and [onRefreshed] is called — providers pass
///   `ref.invalidateSelf`, rebuild, and read the new entry from the cache;
/// - an unchanged payload doesn't call [onRefreshed]; an entry more than a day
///   old gets a new 7-day expiry (#510), so one the app keeps using never
///   lapses, while a newer one isn't written at all;
/// - a failure keeps the cached value.
/// The session set is what stops the rebuild after [onRefreshed] from
/// revalidating again. A missing or expired entry follows steps 1–4 above,
/// so a sprite admin change or backend cache flush still reaches the device
/// on its next screen load. Without [revalidate], [onRefreshed] is unused.
Future<T> withBackendFallback<T>({
  required String cacheKey,
  required Future<T> Function() backendCall,
  required Future<T> Function() offlineFallback,
  required T Function(Map<String, dynamic> json) fromJson,
  required Map<String, dynamic> Function(T value) toJson,
  Box? box,
  Future<bool> Function()? isOnline,
  bool revalidate = false,
  void Function()? onRefreshed,
}) async {
  final resolvedBox = box ?? Hive.box(kBackendFallbackBoxName);

  T? readCache() {
    try {
      final data = resolvedBox.get(cacheKey);
      if (data is! Map) return null;
      final payload = data['payload'];
      final expiresAt = data['expiresAt'] as int?;
      if (payload is! Map || expiresAt == null) return null;
      final graceDeadline = expiresAt + _kStaleTTL.inMilliseconds;
      if (DateTime.now().millisecondsSinceEpoch > graceDeadline) return null;
      // JSON round-trip guarantees nested maps are Map<String,dynamic> — Hive on
      // web (IndexedDB/MessagePack) deserialises them as Map<dynamic,dynamic>,
      // which crashes fromJson casts. Same pattern as PokemonResolvedCache.
      final normalized = jsonDecode(jsonEncode(payload)) as Map<String, dynamic>;
      return fromJson(normalized);
    } catch (e, st) {
      // A malformed/corrupted/schema-drifted entry must be treated as a
      // cache miss (falling through to offlineFallback below), not allowed
      // to propagate out of withBackendFallback entirely — that would skip
      // the offline-reconstruction step even though the device is online
      // and perfectly capable of rebuilding the data.
      AppLogger().w(
          '[withBackendFallback] cache read failed for "$cacheKey" (treating as miss)',
          error: e, stackTrace: st);
      return null;
    }
  }

  // Writing to the cache is a best-effort side-effect, never a condition for
  // success — a Hive write failure (closed box, disk full, serialization
  // error) must never discard an already-obtained result.
  void writeCache(T value, Duration ttl) {
    try {
      resolvedBox.put(cacheKey, {
        'payload': toJson(value),
        'expiresAt': DateTime.now().add(ttl).millisecondsSinceEpoch,
      });
    } catch (e, st) {
      AppLogger().w('[withBackendFallback] cache write failed for "$cacheKey"',
          error: e, stackTrace: st);
    }
  }

  if (revalidate) {
    final fresh = _readFresh(resolvedBox, cacheKey, fromJson);
    if (fresh != null) {
      if (_revalidatedKeys.add(cacheKey)) {
        unawaited(_revalidationQueue.run(() async {
          try {
            final result = await backendCall();
            final newPayload = jsonEncode(toJson(result));
            if (newPayload == fresh.encodedPayload) {
              // Unchanged: push the expiry out so an entry the app keeps
              // using never lapses into the wait-for-the-backend path every
              // 7 days (#510). Skipped for entries refreshed in the last day.
              final remaining = fresh.expiresAt -
                  DateTime.now().millisecondsSinceEpoch;
              if (remaining < (_kFreshTTL - _kExtendAfter).inMilliseconds) {
                writeCache(result, _kFreshTTL);
              }
              return;
            }
            writeCache(result, _kFreshTTL);
            AppLogger().d('[withBackendFallback] refreshed "$cacheKey"');
            onRefreshed?.call();
          } catch (e) {
            // Debug level: at startup every cached key revalidates, and an
            // offline device would log one warning per key.
            AppLogger().d(
                '[withBackendFallback] background refresh failed for "$cacheKey" (keeping cached data): $e');
          }
        }));
      }
      return fresh.value;
    }
  }

  try {
    final result = await backendCall();
    writeCache(result, _kFreshTTL);
    return result;
  } catch (e, st) {
    AppLogger().w('[withBackendFallback] backend call failed for "$cacheKey"',
        error: e, stackTrace: st);
  }

  final cached = readCache();
  if (cached != null) {
    AppLogger().d('[withBackendFallback] serving cached data for "$cacheKey"');
    return cached;
  }

  final online = await (isOnline ?? _defaultIsOnline)();
  if (online) {
    AppLogger().d('[withBackendFallback] running offline fallback for "$cacheKey"');
    try {
      final result = await offlineFallback();
      writeCache(result, _kStaleTTL);
      return result;
    } catch (e, st) {
      AppLogger().w('[withBackendFallback] offline fallback failed for "$cacheKey"',
          error: e, stackTrace: st);
      throw BackendUnavailableException(
        'Unable to load data — the server is unreachable and the offline data load failed.',
      );
    }
  }

  throw BackendUnavailableException(
    'Unable to load data — no internet connection and no cached data available.',
  );
}

/// How many background refreshes ([withBackendFallback] `revalidate`) run at
/// once. Low on purpose: they never block the UI, and a team list starts
/// hundreds of them at once.
const kMaxConcurrentRevalidations = 4;

/// Cache keys already refreshed in the background this app session.
final Set<String> _revalidatedKeys = <String>{};

final _revalidationQueue = _TaskQueue(kMaxConcurrentRevalidations);

/// Forgets which keys were refreshed this session. Tests only: in the app the
/// set lives for the whole session.
@visibleForTesting
void resetBackendRevalidation() => _revalidatedKeys.clear();

/// A cache entry that hasn't expired yet, with its payload as stored (JSON
/// text) for comparing against a refreshed result, and its expiry (epoch ms).
/// Null for a missing, expired or unreadable entry.
({T value, String encodedPayload, int expiresAt})? _readFresh<T>(
  Box box,
  String cacheKey,
  T Function(Map<String, dynamic> json) fromJson,
) {
  try {
    final data = box.get(cacheKey);
    if (data is! Map) return null;
    final payload = data['payload'];
    final expiresAt = data['expiresAt'] as int?;
    if (payload is! Map || expiresAt == null) return null;
    if (DateTime.now().millisecondsSinceEpoch > expiresAt) return null;
    final encoded = jsonEncode(payload);
    // Decoding the encoded text gives Map<String, dynamic> all the way down
    // (Hive on web hands back Map<dynamic, dynamic>).
    return (
      value: fromJson(jsonDecode(encoded) as Map<String, dynamic>),
      encodedPayload: encoded,
      expiresAt: expiresAt,
    );
  } catch (e, st) {
    AppLogger().w(
        '[withBackendFallback] cache read failed for "$cacheKey" (treating as miss)',
        error: e, stackTrace: st);
    return null;
  }
}

/// Runs at most [maxConcurrent] tasks at once, the rest in arrival order.
class _TaskQueue {
  _TaskQueue(this.maxConcurrent);
  final int maxConcurrent;
  int _running = 0;
  final Queue<Completer<void>> _waiting = Queue();

  Future<void> run(Future<void> Function() task) async {
    if (_running >= maxConcurrent) {
      final slot = Completer<void>();
      _waiting.add(slot);
      await slot.future;
    }
    _running++;
    try {
      await task();
    } finally {
      _running--;
      if (_waiting.isNotEmpty) _waiting.removeFirst().complete();
    }
  }
}

Future<bool> _defaultIsOnline() async {
  if (kIsWeb) return true; // connectivity_plus is unreliable on web.
  final results = await Connectivity().checkConnectivity();
  return results.any((r) => r != ConnectivityResult.none);
}

/// The real Hive box for [withBackendFallback]'s cache — a provider so tests
/// can override it with a fake/mock instead of touching real Hive storage.
final backendFallbackBoxProvider = Provider<Box>((ref) => Hive.box(kBackendFallbackBoxName));

/// One-shot connectivity check for [withBackendFallback] — a provider so
/// tests can override it and avoid the `connectivity_plus` platform channel.
final backendFallbackIsOnlineProvider =
    Provider<Future<bool> Function()>((ref) => _defaultIsOnline);
