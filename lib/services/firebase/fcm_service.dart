import 'dart:io';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';
import 'package:poke_team_dex/firebase_options.dart';
import 'package:poke_team_dex/utils/app_logger.dart';

class FcmService {
  static bool _ready = false;

  /// True once Firebase is initialised and messaging works in this
  /// environment. Gate every `FirebaseMessaging` call on this, not on
  /// [isSupported]: a failed Firebase init, or a device where messaging is
  /// unavailable, leaves it false.
  static bool get isReady => _ready;

  /// Sets up push notifications. Never throws: notifications are optional,
  /// so a failure here is logged and must not stop the app from starting.
  static Future<void> init() async {
    if (!isSupported) return;

    try {
      await Firebase.initializeApp(
        options: DefaultFirebaseOptions.currentPlatform,
      );

      final messaging = FirebaseMessaging.instance;

      if (!await messaging.isSupported()) {
        AppLogger().i('Push notifications are not supported here; skipping');
        return;
      }
      _ready = true;

      await messaging.requestPermission(alert: true, badge: true, sound: true);

      // The backend sends app-update pushes to this topic (admin.py).
      await messaging.subscribeToTopic('app-updates');
    } catch (e, st) {
      AppLogger().w('Push notification setup failed', error: e, stackTrace: st);
    }
  }

  /// Push is used on Android, iOS and macOS. Windows and Linux poll the
  /// GitHub Releases API instead. Web doesn't use push (#443): a browser
  /// can't join a topic itself, and the web app is always the latest build
  /// after a reload (it checks GitHub Releases on startup too).
  static bool get isSupported {
    if (kIsWeb) return false;
    return Platform.isAndroid || Platform.isIOS || Platform.isMacOS;
  }
}
