import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:poke_team_dex/services/update/update_info.dart';
import 'package:poke_team_dex/services/update/update_service.dart';

/// The newer release to offer, or null when up to date. Always null on web:
/// every deploy is live after a reload, so there is nothing to download.
final updateCheckProvider = FutureProvider<UpdateInfo?>((ref) async {
  if (kIsWeb) return null;
  return UpdateService().checkForUpdate();
});
