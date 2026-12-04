import 'package:flutter_test/flutter_test.dart';
import 'package:poke_team_dex/features/teams/services/ps_export_service.dart';

/// `FilePicker.pickDirectory()` on desktop returns
/// `Uri.directory(path, windows: ...)` built from the picked path; these
/// tests check that converting it back gives the same path the old
/// `getDirectoryPath()` stored.
void main() {
  String? windowsRoundTrip(String path) =>
      PsExportService.directoryPathFromUri(
        Uri.directory(path, windows: true),
        windows: true,
      );

  String? posixRoundTrip(String path) =>
      PsExportService.directoryPathFromUri(
        Uri.directory(path, windows: false),
        windows: false,
      );

  group('directoryPathFromUri (Windows)', () {
    for (final path in [
      r'C:\Users\Ash\Documents\Showdown Teams',
      r'D:\Pokémon\チーム',
      r'C:\a#b\100% c',
      r'\\server\share\teams',
    ]) {
      test('round-trips $path', () {
        expect(windowsRoundTrip(path), path);
      });
    }

    test('keeps the separator on a drive root', () {
      expect(windowsRoundTrip(r'C:\'), r'C:\');
    });
  });

  group('directoryPathFromUri (macOS / Linux)', () {
    test('round-trips a path with spaces and non-ASCII', () {
      expect(posixRoundTrip('/home/ash/Pokémon Teams'),
          '/home/ash/Pokémon Teams');
    });

    test('keeps the root', () {
      expect(posixRoundTrip('/'), '/');
    });
  });

  test('returns null for a non-file URI (Android content:// tree)', () {
    expect(
      PsExportService.directoryPathFromUri(Uri.parse(
          'content://com.android.externalstorage.documents/tree/primary%3ATeams')),
      isNull,
    );
  });
}
