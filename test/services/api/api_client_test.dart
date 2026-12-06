import 'dart:async';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:poke_team_dex/database/repositories/app_config_repository.dart';
import 'package:poke_team_dex/services/api/api_client.dart';

class _MockConfigRepo extends Mock implements AppConfigRepository {}

/// Answers every request with `{}`, either at once or when the test releases
/// it, and records what it saw.
class _FakeAdapter implements HttpClientAdapter {
  _FakeAdapter({this.hold = false});
  final bool hold;
  final requests = <RequestOptions>[];
  final pending = <Completer<void>>[];
  int inFlight = 0;
  int maxInFlight = 0;
  int failNext = 0;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    requests.add(options);
    inFlight++;
    if (inFlight > maxInFlight) maxInFlight = inFlight;
    try {
      if (hold) {
        final c = Completer<void>();
        pending.add(c);
        await c.future;
      }
      if (failNext > 0) {
        failNext--;
        return ResponseBody.fromString('{}', 500);
      }
      return ResponseBody.fromString('{}', 200, headers: {
        Headers.contentTypeHeader: ['application/json'],
      });
    } finally {
      inFlight--;
    }
  }

  /// Lets the oldest held request finish.
  void releaseOne() => pending.removeAt(0).complete();

  @override
  void close({bool force = false}) {}
}

/// Lets queued interceptors and adapter calls run.
Future<void> settle() async {
  // Dio takes several async hops (interceptors, adapter) per request.
  for (var i = 0; i < 50; i++) {
    await Future<void>.delayed(Duration.zero);
  }
}

void main() {
  late _MockConfigRepo repo;
  late StreamController<String> urls;

  setUp(() {
    repo = _MockConfigRepo();
    urls = StreamController<String>();
    when(() => repo.getApiBaseUrl()).thenAnswer((_) async => 'https://a.test');
    when(() => repo.watchApiBaseUrl()).thenAnswer((_) => urls.stream);
  });

  tearDown(() => urls.close());

  ApiClient client(_FakeAdapter adapter) {
    final c = ApiClient(repo, getToken: () => null, adapter: adapter);
    addTearDown(c.dispose);
    return c;
  }

  // #498: the URL used to be a Drift query on every request.
  group('API base URL', () {
    test('is read from the database once, then kept in memory', () async {
      final adapter = _FakeAdapter();
      final dio = client(adapter).dio;

      for (var i = 0; i < 5; i++) {
        await dio.get<dynamic>('/sync/pull');
      }

      verify(() => repo.getApiBaseUrl()).called(1);
      expect(adapter.requests.map((r) => r.uri.host).toSet(), {'a.test'});
    });

    test('follows a change to the setting', () async {
      final adapter = _FakeAdapter();
      final dio = client(adapter).dio;
      await dio.get<dynamic>('/sync/pull');

      urls.add('https://b.test');
      await settle();
      await dio.get<dynamic>('/sync/pull');

      expect(adapter.requests.last.uri.host, 'b.test');
    });
  });

  // #498: a team list starts ~370 /pokemon/* requests; unlimited, ~130 ran at
  // once and each waited ~2 s on the server.
  group('/pokemon/* request limit', () {
    test('at most $kMaxConcurrentPokemonRequests run at once; the rest follow',
        () async {
      final adapter = _FakeAdapter(hold: true);
      final dio = client(adapter).dio;

      final calls = [
        for (var i = 1; i <= 15; i++) dio.get<dynamic>('/pokemon/$i/resolved'),
      ];
      await settle();
      expect(adapter.inFlight, kMaxConcurrentPokemonRequests);

      while (adapter.pending.isNotEmpty) {
        adapter.releaseOne();
        await settle();
      }
      await Future.wait(calls);

      expect(adapter.requests, hasLength(15));
      expect(adapter.maxInFlight, kMaxConcurrentPokemonRequests);
    });

    test('a failed request frees its slot', () async {
      final adapter = _FakeAdapter()..failNext = kMaxConcurrentPokemonRequests;
      final dio = client(adapter).dio;

      final failures = [
        for (var i = 1; i <= kMaxConcurrentPokemonRequests; i++)
          dio
              .get<dynamic>('/pokemon/$i/resolved')
              .then<Object?>((_) => null, onError: (Object e) => e),
      ];
      expect(await Future.wait(failures), everyElement(isA<DioException>()));

      // All slots are free again: this one doesn't wait.
      await dio
          .get<dynamic>('/pokemon/99/resolved')
          .timeout(const Duration(seconds: 1));
    });

    test('other requests are not held behind /pokemon/*', () async {
      final adapter = _FakeAdapter(hold: true);
      final dio = client(adapter).dio;

      for (var i = 1; i <= 10; i++) {
        unawaited(dio.get<dynamic>('/pokemon/$i/resolved'));
      }
      unawaited(dio.get<dynamic>('/sync/pull'));
      unawaited(dio.post<dynamic>('/pokemon/batch'));
      await settle();

      expect(adapter.inFlight, kMaxConcurrentPokemonRequests + 2);
      final paths = adapter.requests.map((r) => r.path);
      expect(paths, containsAll(['/sync/pull', '/pokemon/batch']));

      while (adapter.pending.isNotEmpty) {
        adapter.releaseOne();
        await settle();
      }
    });
  });
}
