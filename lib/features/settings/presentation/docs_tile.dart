import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

/// The docs site (#403): guides for the app, self-hosting, and the API reference.
const String kDocsUrl = 'https://kwasiasante.github.io/PokeTeamDex/';

/// Settings → About entry that opens the docs site in the browser.
class DocsTile extends StatelessWidget {
  const DocsTile({super.key, this.onOpen});

  /// Opens the URL; defaults to the platform browser. Tests pass their own.
  final Future<void> Function(Uri)? onOpen;

  static Future<void> _launch(Uri uri) async {
    if (await canLaunchUrl(uri)) await launchUrl(uri);
  }

  @override
  Widget build(BuildContext context) {
    return ListTile(
      contentPadding: EdgeInsets.zero,
      leading: const Icon(Icons.menu_book_outlined),
      title: const Text('Documentation'),
      subtitle: const Text('Guides and API reference'),
      trailing: const Icon(Icons.open_in_new),
      onTap: () => (onOpen ?? _launch)(Uri.parse(kDocsUrl)),
    );
  }
}
