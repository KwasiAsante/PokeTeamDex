// Regression tests for withBackendFallback's cache-layer robustness.
//
// Both bugs here were found by a full audit and had zero prior test coverage
// — that gap is exactly why they went undetected: a Hive write/read failure
// silently corrupted the fallback contract instead of degrading gracefully.

import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:hive_flutter/hive_flutter.dart';
import 'package:mocktail/mocktail.dart';
import 'package:poke_team_dex/services/util/backend_provider_utils.dart';

class _MockBox extends Mock implements Box {}

void main() {
  group('withBackendFallback cache-layer robustness', () {
    test('cache-write failure does not discard a successful backendCall result', () async {
      final box = _MockBox();
      when(() => box.get(any())).thenReturn(null);
      when(() => box.put(any(), any())).thenThrow(Exception('box closed'));

      final result = await withBackendFallback<String>(
        cacheKey: 'k1',
        box: box,
        isOnline: () async => true,
        backendCall: () async => 'GOOD_BACKEND_RESULT',
        offlineFallback: () async => throw Exception('should never run'),
        fromJson: (j) => j['v'] as String,
        toJson: (v) => {'v': v},
      );

      expect(result, 'GOOD_BACKEND_RESULT');
    });

    test('cache-write failure does not discard a successful offlineFallback result', () async {
      final box = _MockBox();
      when(() => box.get(any())).thenReturn(null);
      when(() => box.put(any(), any())).thenThrow(Exception('box closed'));

      final result = await withBackendFallback<String>(
        cacheKey: 'k2',
        box: box,
        isOnline: () async => true,
        backendCall: () async => throw Exception('backend down'),
        offlineFallback: () async => 'GOOD_OFFLINE_RESULT',
        fromJson: (j) => j['v'] as String,
        toJson: (v) => {'v': v},
      );

      expect(result, 'GOOD_OFFLINE_RESULT');
    });

    test('malformed cache entry is treated as a miss, not a crash, and offlineFallback still runs', () async {
      final box = _MockBox();
      // Malformed: payload IS a Map (passes the `is! Map` guard) but is
      // missing the key fromJson expects, so `j['v'] as String` throws a
      // cast error — the case the existing type guard alone doesn't catch.
      when(() => box.get(any())).thenReturn({
        'payload': {'wrong_key': 'x'},
        'expiresAt': DateTime.now().add(const Duration(days: 1)).millisecondsSinceEpoch,
      });
      when(() => box.put(any(), any())).thenAnswer((_) async {});

      var offlineCalled = false;
      final result = await withBackendFallback<String>(
        cacheKey: 'k3',
        box: box,
        isOnline: () async => true,
        backendCall: () async => throw Exception('backend down'),
        offlineFallback: () async {
          offlineCalled = true;
          return 'RECONSTRUCTED_OFFLINE';
        },
        fromJson: (j) => j['v'] as String,
        toJson: (v) => {'v': v},
      );

      expect(offlineCalled, isTrue);
      expect(result, 'RECONSTRUCTED_OFFLINE');
    });

    test('backend call still fails through to cache when backendCall throws and cache is valid', () async {
      final box = _MockBox();
      when(() => box.get(any())).thenReturn({
        'payload': {'v': 'CACHED_VALUE'},
        'expiresAt': DateTime.now().add(const Duration(days: 1)).millisecondsSinceEpoch,
      });
      when(() => box.put(any(), any())).thenAnswer((_) async {});

      final result = await withBackendFallback<String>(
        cacheKey: 'k4',
        box: box,
        isOnline: () async => true,
        backendCall: () async => throw Exception('backend down'),
        offlineFallback: () async => throw Exception('should never run — cache should win'),
        fromJson: (j) => j['v'] as String,
        toJson: (v) => {'v': v},
      );

      expect(result, 'CACHED_VALUE');
    });

    test('no cache, no internet, backend down -> BackendUnavailableException', () async {
      final box = _MockBox();
      when(() => box.get(any())).thenReturn(null);
      when(() => box.put(any(), any())).thenAnswer((_) async {});

      expect(
        () => withBackendFallback<String>(
          cacheKey: 'k5',
          box: box,
          isOnline: () async => false,
          backendCall: () async => throw Exception('backend down'),
          offlineFallback: () async => throw Exception('should never run — no internet'),
          fromJson: (j) => j['v'] as String,
          toJson: (v) => {'v': v},
        ),
        throwsA(isA<BackendUnavailableException>()),
      );
    });
  });

  // #496: a fresh cache entry is served at once and refreshed in the
  // background once per session, instead of every start waiting on the
  // backend for every Pokémon.
  group('withBackendFallback stale-while-revalidate', () {
    late _MockBox box;
    late Map<dynamic, dynamic> store;

    setUp(() {
      resetBackendRevalidation();
      box = _MockBox();
      store = {};
      when(() => box.get(any())).thenAnswer((i) => store[i.positionalArguments[0]]);
      when(() => box.put(any(), any())).thenAnswer((i) async {
        store[i.positionalArguments[0]] = i.positionalArguments[1];
      });
    });

    void seed(String key, String v, {Duration expiresIn = const Duration(days: 3)}) {
      store[key] = {
        'payload': {'v': v},
        'expiresAt': DateTime.now().add(expiresIn).millisecondsSinceEpoch,
      };
    }

    Future<String> load(
      String key,
      Future<String> Function() backendCall, {
      void Function()? onRefreshed,
      bool revalidate = true,
    }) =>
        withBackendFallback<String>(
          cacheKey: key,
          box: box,
          isOnline: () async => true,
          backendCall: backendCall,
          offlineFallback: () async => throw Exception('should never run'),
          fromJson: (j) => j['v'] as String,
          toJson: (v) => {'v': v},
          revalidate: revalidate,
          onRefreshed: onRefreshed,
        );

    // Lets queued background refreshes run.
    Future<void> settle() => Future<void>.delayed(Duration.zero);

    test('a fresh entry is returned without waiting for the backend', () async {
      seed('a', 'CACHED');
      final backend = Completer<String>();

      final result = await load('a', () => backend.future);

      expect(result, 'CACHED');
      expect(backend.isCompleted, isFalse);
      backend.complete('CACHED');
      await settle();
    });

    test('a changed payload is cached and calls onRefreshed', () async {
      seed('a', 'OLD');
      var refreshed = 0;

      await load('a', () async => 'NEW', onRefreshed: () => refreshed++);
      await settle();

      expect(refreshed, 1);
      expect((store['a'] as Map)['payload'], {'v': 'NEW'});
      // The rebuild onRefreshed triggers reads the new entry, without
      // another backend call.
      var calls = 0;
      final second = await load('a', () async {
        calls++;
        return 'NEWER';
      });
      await settle();
      expect(second, 'NEW');
      expect(calls, 0);
    });

    test('an unchanged payload on an entry written in the last day writes '
        'nothing and does not call onRefreshed', () async {
      seed('a', 'SAME', expiresIn: const Duration(days: 6, hours: 12));
      var refreshed = 0;

      await load('a', () async => 'SAME', onRefreshed: () => refreshed++);
      await settle();

      expect(refreshed, 0);
      verifyNever(() => box.put(any(), any()));
    });

    // #510: without this an entry lapsed 7 days after it was first cached,
    // and the next start waited on the backend for every slot.
    test('an unchanged payload on an older entry gets a new 7-day expiry, '
        'same payload, no onRefreshed', () async {
      seed('a', 'SAME', expiresIn: const Duration(hours: 2));
      final before = (store['a'] as Map)['expiresAt'] as int;
      var refreshed = 0;

      await load('a', () async => 'SAME', onRefreshed: () => refreshed++);
      await settle();

      expect(refreshed, 0);
      final entry = store['a'] as Map;
      expect(entry['payload'], {'v': 'SAME'});
      final expiresIn = Duration(
          milliseconds: (entry['expiresAt'] as int) -
              DateTime.now().millisecondsSinceEpoch);
      expect(expiresIn, greaterThan(const Duration(days: 6, hours: 23)));
      expect(entry['expiresAt'] as int, greaterThan(before));
    });

    test('an extended entry is still served from the cache next session',
        () async {
      seed('a', 'SAME', expiresIn: const Duration(hours: 2));
      await load('a', () async => 'SAME');
      await settle();

      resetBackendRevalidation();
      final backend = Completer<String>();
      final result = await load('a', () => backend.future);

      expect(result, 'SAME');
      expect(backend.isCompleted, isFalse);
      backend.complete('SAME');
      await settle();
    });

    test('each key is refreshed once per session', () async {
      seed('a', 'CACHED');
      var calls = 0;
      Future<String> backend() async {
        calls++;
        return 'CACHED';
      }

      await load('a', backend);
      await load('a', backend);
      await load('a', backend);
      await settle();

      expect(calls, 1);
    });

    test('a failed refresh keeps the cached value', () async {
      seed('a', 'CACHED');
      var refreshed = 0;

      final result = await load('a', () async => throw Exception('offline'),
          onRefreshed: () => refreshed++);
      await settle();

      expect(result, 'CACHED');
      expect(refreshed, 0);
      expect((store['a'] as Map)['payload'], {'v': 'CACHED'});
    });

    test('an expired entry waits for the backend, as before', () async {
      seed('a', 'OLD', expiresIn: const Duration(hours: -1));

      final result = await load('a', () async => 'NEW');

      expect(result, 'NEW');
    });

    test('without revalidate a fresh entry still waits for the backend', () async {
      seed('a', 'OLD');

      final result = await load('a', () async => 'NEW', revalidate: false);

      expect(result, 'NEW');
    });

    test('background refreshes run at most $kMaxConcurrentRevalidations at once',
        () async {
      final pending = <Completer<String>>[];
      var running = 0;
      var maxRunning = 0;
      for (var i = 0; i < 10; i++) {
        seed('k$i', 'CACHED');
        await load('k$i', () async {
          running++;
          if (running > maxRunning) maxRunning = running;
          final c = Completer<String>();
          pending.add(c);
          final v = await c.future;
          running--;
          return v;
        });
      }
      await settle();
      expect(maxRunning, kMaxConcurrentRevalidations);

      // Finishing them lets the rest through, still within the limit.
      while (pending.isNotEmpty) {
        pending.removeAt(0).complete('CACHED');
        await settle();
        await settle();
      }
      expect(maxRunning, kMaxConcurrentRevalidations);
      expect(running, 0);
    });
  });
}
