import 'dart:async';
import 'dart:collection';

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:poke_team_dex/database/database_providers.dart';
import 'package:poke_team_dex/database/repositories/app_config_repository.dart';
import 'package:poke_team_dex/features/auth/providers/auth_provider.dart';
import 'package:poke_team_dex/utils/app_logger.dart';

final apiClientProvider = Provider<ApiClient>((ref) {
  final client = ApiClient(
    ref.read(appConfigRepositoryProvider),
    // Closure reads the in-memory provider state on every request so the
    // token is always current even immediately after login or logout without
    // relying on SharedPreferences flush timing.
    getToken: () => ref.read(authTokenProvider),
    // A 401 on an authenticated request means the saved token is dead
    // (expired, or signed with another key): sign out instead of retrying
    // it forever (#438).
    onUnauthorized: (token) => expireSession(ref, token),
  );
  ref.onDispose(client.dispose);
  return client;
});

/// Most `/pokemon/*` GETs in flight at once (#498). A team list starts one
/// per slot (~370 for a 44-team account); unlimited, ~130 ran at once, each
/// queued ~2 s on the server and opened its own TLS connection. With a small
/// cap they take ~150 ms each and reuse a handful of connections (#495, #508).
/// Stale-while-revalidate refreshes (`kMaxConcurrentRevalidations` = 4) share
/// this cap, leaving room for requests a screen is waiting on.
const kMaxConcurrentPokemonRequests = 6;

class ApiClient {
  ApiClient(
    AppConfigRepository configRepo, {
    required String? Function() getToken,
    void Function(String rejectedToken)? onUnauthorized,
    @visibleForTesting HttpClientAdapter? adapter,
  }) {
    _dio = Dio(BaseOptions(
      connectTimeout: const Duration(seconds: 10),
      receiveTimeout: const Duration(seconds: 10),
    ));
    if (adapter != null) _dio.httpClientAdapter = adapter;
    _appInterceptor = _AppInterceptor(configRepo, getToken, onUnauthorized);
    // First, so a queued request hasn't started anything else yet.
    _dio.interceptors.add(_PokemonRequestLimiter(kMaxConcurrentPokemonRequests));
    _dio.interceptors.add(_appInterceptor);
    _dio.interceptors.add(_ErrorLogInterceptor());
    if (kDebugMode) {
      _dio.interceptors.add(LogInterceptor(
        requestHeader: true,
        responseHeader: false,
        requestBody: false,
        responseBody: true,
        logPrint: (o) => debugPrint('[Dio] $o'),
      ));
    }
  }

  late final Dio _dio;
  late final _AppInterceptor _appInterceptor;

  Dio get dio => _dio;

  /// Stops following the API URL setting.
  void dispose() => _appInterceptor.dispose();
}

/// Holds `GET /pokemon/*` requests beyond [maxConcurrent] until one in flight
/// finishes (response, error or cancel). Other requests pass straight
/// through: sync and auth are few and shouldn't wait behind a team list.
class _PokemonRequestLimiter extends Interceptor {
  _PokemonRequestLimiter(this.maxConcurrent);
  final int maxConcurrent;
  int _inFlight = 0;
  final Queue<Completer<void>> _waiting = Queue();
  static const _slotKey = '_pokemonRequestSlot';

  bool _limited(RequestOptions o) =>
      o.method == 'GET' && o.path.startsWith('/pokemon/');

  @override
  Future<void> onRequest(
    RequestOptions options,
    RequestInterceptorHandler handler,
  ) async {
    if (!_limited(options)) return handler.next(options);
    if (_inFlight >= maxConcurrent) {
      final slot = Completer<void>();
      _waiting.add(slot);
      await slot.future;
    }
    _inFlight++;
    options.extra[_slotKey] = true;
    handler.next(options);
  }

  void _release(RequestOptions options) {
    if (options.extra.remove(_slotKey) != true) return;
    _inFlight--;
    if (_waiting.isNotEmpty) _waiting.removeFirst().complete();
  }

  @override
  void onResponse(Response response, ResponseInterceptorHandler handler) {
    _release(response.requestOptions);
    handler.next(response);
  }

  @override
  void onError(DioException err, ErrorInterceptorHandler handler) {
    _release(err.requestOptions);
    handler.next(err);
  }
}

class _ErrorLogInterceptor extends Interceptor {
  @override
  void onError(DioException err, ErrorInterceptorHandler handler) {
    final req = err.requestOptions;
    AppLogger().w(
      'API error: ${req.method} ${req.path} → ${err.response?.statusCode ?? err.type.name}',
      error: err,
    );
    handler.next(err);
  }
}

class _AppInterceptor extends Interceptor {
  _AppInterceptor(this._configRepo, this._getToken, this._onUnauthorized) {
    // Keep the API URL in memory and follow the setting (#498): reading it
    // from Drift on every request was one SQLite query per request.
    _urlSub = _configRepo.watchApiBaseUrl().listen(
      (url) => _baseUrl = url,
      onError: (Object e, StackTrace st) => AppLogger()
          .w('[ApiClient] watching the API URL failed', error: e, stackTrace: st),
    );
  }
  final AppConfigRepository _configRepo;
  final String? Function() _getToken;
  final void Function(String rejectedToken)? _onUnauthorized;
  late final StreamSubscription<String> _urlSub;
  String? _baseUrl;

  void dispose() => _urlSub.cancel();

  @override
  Future<void> onRequest(
    RequestOptions options,
    RequestInterceptorHandler handler,
  ) async {
    // Read from Drift only until the watch stream has delivered the URL.
    options.baseUrl = _baseUrl ??= await _configRepo.getApiBaseUrl();

    // Attach auth token from the in-memory provider state.
    final token = _getToken();
    if (kDebugMode) {
      debugPrint('[Auth] token state: ${token == null ? "null" : (token.isEmpty ? "empty-string" : "present (${token.length} chars)")}');
    }
    if (token != null && token.isNotEmpty) {
      options.headers['Authorization'] = 'Bearer $token';
    }

    handler.next(options);
  }

  @override
  void onError(DioException err, ErrorInterceptorHandler handler) {
    // Only requests that carried a token can expire a session; a 401 from
    // /auth/login (wrong password) has no Authorization header.
    final auth = err.requestOptions.headers['Authorization'];
    if (err.response?.statusCode == 401 &&
        auth is String &&
        auth.startsWith('Bearer ')) {
      _onUnauthorized?.call(auth.substring('Bearer '.length));
    }
    handler.next(err);
  }
}
