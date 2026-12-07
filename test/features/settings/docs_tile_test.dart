import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:poke_team_dex/features/settings/presentation/docs_tile.dart';

void main() {
  testWidgets('shows Documentation and opens the docs URL (#403)', (tester) async {
    Uri? opened;
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: DocsTile(onOpen: (uri) async => opened = uri)),
    ));

    expect(find.text('Documentation'), findsOneWidget);
    expect(find.text('Guides and API reference'), findsOneWidget);

    await tester.tap(find.text('Documentation'));
    await tester.pump();
    expect(opened, Uri.parse(kDocsUrl));
  });

  test('docs URL is the GitHub Pages site over https', () {
    final uri = Uri.parse(kDocsUrl);
    expect(uri.scheme, 'https');
    expect(uri.host, 'kwasiasante.github.io');
    expect(uri.path, '/PokeTeamDex/');
  });
}
