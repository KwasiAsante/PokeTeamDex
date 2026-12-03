import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:tray_manager/tray_manager.dart';
import 'package:window_manager/window_manager.dart';

/// Manages the system-tray icon and "minimize to tray" behaviour on desktop.
///
/// Call [init] once after the first frame to register listeners, then call
/// [enable] or [disable] to show/hide the tray icon based on the user setting.
/// When enabled, closing the window hides it to the tray instead of
/// terminating the process so the 15-minute periodic sync timer keeps running.
///
/// Built on tray_manager's native API (0.7+, nativeapi). Every native wrapper
/// is kept in a field: a wrapper that is garbage-collected frees its native
/// handle, which would remove the icon or menu.
class TrayService with WindowListener {
  TrayService({required this.onSyncNow, required this.onQuit});

  final VoidCallback onSyncNow;
  final Future<void> Function() onQuit;

  bool _initialized = false;

  TrayIcon? _trayIcon;
  ListenerId? _trayListenerId;
  Image? _icon;
  Menu? _menu;
  final List<(MenuItem, ListenerId)> _menuItems = [];

  static bool get isSupported =>
      !kIsWeb &&
      (Platform.isWindows || Platform.isMacOS || Platform.isLinux);

  bool get _trayEnabled => _trayIcon != null;

  /// Bundled asset for the tray icon (declared in pubspec.yaml). Windows takes
  /// PNG since tray_manager 0.7; macOS keeps its 16 px menu-bar size.
  static String get _iconAsset => Platform.isMacOS
      ? 'macos/Runner/Assets.xcassets/AppIcon.appiconset/app_icon_16.png'
      : 'assets/images/app_icon.png';

  /// Registers the window listener. Must be called once after the first
  /// frame. Does not show the tray icon — call [enable] for that.
  Future<void> init() async {
    if (!isSupported || _initialized) return;
    windowManager.addListener(this);
    _initialized = true;
  }

  /// Shows the tray icon and intercepts window-close to hide instead of quit.
  Future<void> enable() async {
    if (!_initialized || _trayEnabled) return;
    try {
      final trayIcon = TrayIcon.create();
      if (trayIcon == null) return;
      _trayIcon = trayIcon;

      final icon = ImageAsset.fromAsset(_iconAsset);
      if (icon != null) {
        trayIcon.icon = icon;
        _icon = icon;
      }
      trayIcon.setTooltip('PokeTeamDex');

      final menu = _buildContextMenu();
      if (menu != null) {
        trayIcon.setContextMenu(menu);
        // The default trigger is none. Linux panels also need a trigger set
        // before they show the exported menu.
        trayIcon.setContextMenuTrigger(ContextMenuTrigger.rightClicked);
      }

      // Left click shows the window (macOS/Windows; Linux panels report no
      // icon clicks and open the menu themselves).
      _trayListenerId = trayIcon.addListener((event) {
        if (event is TrayIconClickedEvent) _showWindow();
      });

      trayIcon.setVisible(true);
      await windowManager.setPreventClose(true);
    } catch (_) {
      // Tray not available in this environment; minimize-to-tray is silently
      // disabled rather than crashing the app.
      _disposeTray();
    }
  }

  /// Removes the tray icon and lets window-close exit the app normally.
  Future<void> disable() async {
    if (!_initialized || !_trayEnabled) return;
    _disposeTray();
    await windowManager.setPreventClose(false);
  }

  Menu? _buildContextMenu() {
    final menu = Menu.create();
    if (menu == null) return null;
    _menu = menu;

    void addItem(String label, void Function() onClick) {
      final item = MenuItem.createWithLabelAndType(label, MenuItemType.normal);
      if (item == null) return;
      final id = item.addListener((event) {
        if (event is MenuItemClickedEvent) onClick();
      });
      _menuItems.add((item, id));
      menu.addItem(item);
    }

    addItem('Show PokeTeamDex', _showWindow);
    menu.addSeparator();
    addItem('Sync Now', onSyncNow);
    menu.addSeparator();
    addItem('Quit', () => onQuit());
    return menu;
  }

  void _disposeTray() {
    final trayIcon = _trayIcon;
    final listenerId = _trayListenerId;
    if (trayIcon != null && listenerId != null) {
      trayIcon.removeListener(listenerId);
    }
    trayIcon?.dispose();
    _trayIcon = null;
    _trayListenerId = null;
    _icon?.dispose();
    _icon = null;

    // "Quit" disposes the tray from inside its own menu item's click
    // callback, so the menu and its items are freed on a later turn.
    final menu = _menu;
    final items = List.of(_menuItems);
    _menu = null;
    _menuItems.clear();
    Timer.run(() {
      for (final (item, id) in items) {
        item.removeListener(id);
        item.dispose();
      }
      menu?.dispose();
    });
  }

  Future<void> _showWindow() async {
    await windowManager.show();
    await windowManager.focus();
  }

  void dispose() {
    if (!_initialized) return;
    _disposeTray();
    windowManager.removeListener(this);
    _initialized = false;
  }

  // ── WindowListener ──────────────────────────────────────────────────────────

  @override
  void onWindowClose() async {
    // Only called when preventClose=true (i.e. tray is enabled).
    await windowManager.hide();
  }
}
