import 'dart:io';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';
import 'package:poke_team_dex/firebase_options.dart';
import 'package:poke_team_dex/utils/app_logger.dart';

// VAPID key from Firebase Console → Project Settings → Cloud Messaging
// → Web Push certificates → Generate key pair.
// Replace this placeholder before shipping.
const _vapidKey = 'BFO-cOPo8-ZOFk95-_PDxiXcQt-Epz8fVhjbc3QnyQrERTutZ4wGNl7BX8PhIbkfvcTFckYU4zrqZ0aU6idtk1w';

class FcmService {
  static bool _ready = false;

  /// True once Firebase is initialised and messaging works in this
  /// environment. Gate every `FirebaseMessaging` call on this, not on
  /// [isSupported]: a browser without the Notification / Push APIs, or a
  /// failed Firebase init, leaves it false.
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

      // On web this checks for the Notification, Push and Service Worker
      // APIs; some browsers or browser profiles lack them.
      if (!await messaging.isSupported()) {
        AppLogger().i('Push notifications are not supported here; skipping');
        return;
      }
      _ready = true;

      await messaging.requestPermission(alert: true, badge: true, sound: true);

      // Topic subscriptions work on Android, iOS and macOS.
      // Web does not support client-side topic subscriptions via the SDK.
      if (!kIsWeb) {
        await messaging.subscribeToTopic('app-updates');
      }

      // For web: get the registration token so it can be used for
      // direct messaging in the future (topic subscription requires
      // the backend to call Admin SDK subscribe_to_topic).
      if (kIsWeb) {
        await messaging.getToken(vapidKey: _vapidKey);
      }
    } catch (e, st) {
      AppLogger().w('Push notification setup failed', error: e, stackTrace: st);
    }
  }

  // FCM is supported on Android, iOS, macOS and Web.
  // Windows uses polling via the GitHub Releases API instead.
  static bool get isSupported {
    if (kIsWeb) return true;
    return Platform.isAndroid || Platform.isIOS || Platform.isMacOS;
  }
}
