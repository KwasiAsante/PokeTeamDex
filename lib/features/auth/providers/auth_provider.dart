import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/legacy.dart';
import 'package:poke_team_dex/services/api/auth_api.dart';
import 'package:poke_team_dex/services/sync/sync_providers.dart';
import 'package:poke_team_dex/services/sync/sync_status.dart';
import 'package:poke_team_dex/utils/app_logger.dart';
import 'package:shared_preferences/shared_preferences.dart';

const _tokenKey = 'auth_token';

// ── Token persistence ─────────────────────────────────────────────────────────

Future<String?> loadStoredToken() async {
  final prefs = await SharedPreferences.getInstance();
  return prefs.getString(_tokenKey);
}

Future<void> _saveToken(String token) async {
  final prefs = await SharedPreferences.getInstance();
  await prefs.setString(_tokenKey, token);
}

Future<void> _clearToken() async {
  final prefs = await SharedPreferences.getInstance();
  await prefs.remove(_tokenKey);
}

// ── Auth state ────────────────────────────────────────────────────────────────

/// null  = loading (checking stored token)
/// ''    = not logged in
/// token = logged in
final authTokenProvider = StateProvider<String?>((ref) => null);

final isLoggedInProvider = Provider<bool>((ref) {
  final token = ref.watch(authTokenProvider);
  return token != null && token.isNotEmpty;
});

// ── Auth actions ──────────────────────────────────────────────────────────────

Future<void> register(WidgetRef ref, String email, String password) async {
  final api = ref.read(authApiProvider);
  final token = await api.register(email, password);
  await _saveToken(token);
  ref.read(authTokenProvider.notifier).state = token;
  ref.read(sessionExpiredProvider.notifier).state = false;
  AppLogger.configureToken(token);
  ref.read(syncServiceProvider).run(token: token);
}

Future<void> login(WidgetRef ref, String email, String password) async {
  final api = ref.read(authApiProvider);
  final token = await api.login(email, password);
  await _saveToken(token);
  ref.read(authTokenProvider.notifier).state = token;
  ref.read(sessionExpiredProvider.notifier).state = false;
  AppLogger.configureToken(token);
  ref.read(syncServiceProvider).run(token: token);
}

/// True after the server rejected the saved token, until the next sign-in.
/// The sign-in screen shows [kSessionExpiredMessage] while it is set.
final sessionExpiredProvider = StateProvider<bool>((ref) => false);

/// Signs out because the server rejected [rejectedToken] with a 401 (#438).
///
/// Does nothing if the user has since signed in with a different token, so a
/// late 401 from an old request can't sign out a fresh session.
Future<void> expireSession(Ref ref, String rejectedToken) async {
  if (ref.read(authTokenProvider) != rejectedToken) return;
  AppLogger().w('Saved auth token rejected (401) — signing out');
  await _clearToken();
  ref.read(authTokenProvider.notifier).state = '';
  ref.read(sessionExpiredProvider.notifier).state = true;
  AppLogger.configureToken(null);
}

Future<void> logout(WidgetRef ref) async {
  await _clearToken();
  ref.read(authTokenProvider.notifier).state = '';
  AppLogger.configureToken(null);
}
