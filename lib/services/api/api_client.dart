import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:poke_team_dex/database/database_providers.dart';
import 'package:poke_team_dex/database/repositories/app_config_repository.dart';
import 'package:poke_team_dex/features/auth/providers/auth_provider.dart';
import 'package:poke_team_dex/utils/app_logger.dart';

final apiClientProvider = Provider<ApiClient>((ref) {
  return ApiClient(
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
});

class ApiClient {
  ApiClient(
    AppConfigRepository configRepo, {
    required String? Function() getToken,
    void Function(String rejectedToken)? onUnauthorized,
  }) {
    _dio = Dio(BaseOptions(
      connectTimeout: const Duration(seconds: 10),
      receiveTimeout: const Duration(seconds: 10),
    ));
    _dio.interceptors.add(_AppInterceptor(configRepo, getToken, onUnauthorized));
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

  Dio get dio => _dio;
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
  _AppInterceptor(this._configRepo, this._getToken, this._onUnauthorized);
  final AppConfigRepository _configRepo;
  final String? Function() _getToken;
  final void Function(String rejectedToken)? _onUnauthorized;

  @override
  Future<void> onRequest(
    RequestOptions options,
    RequestInterceptorHandler handler,
  ) async {
    // Resolve base URL from config on every request.
    options.baseUrl = await _configRepo.getApiBaseUrl();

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
