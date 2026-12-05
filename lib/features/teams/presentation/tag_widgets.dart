import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:poke_team_dex/database/app_database.dart';
import 'package:poke_team_dex/database/tables/tags_table.dart';
import 'package:poke_team_dex/features/teams/providers/tags_provider.dart';

/// Tag colours to pick from (ARGB). A tag with no colour uses the theme's
/// neutral chip colour (#433).
const kTagPalette = <(int, String)>[
  (0xFFE53935, 'Red'),
  (0xFFFB8C00, 'Orange'),
  (0xFFFDD835, 'Yellow'),
  (0xFF43A047, 'Green'),
  (0xFF00ACC1, 'Cyan'),
  (0xFF1E88E5, 'Blue'),
  (0xFF8E24AA, 'Purple'),
  (0xFFD81B60, 'Pink'),
  (0xFF6D4C41, 'Brown'),
  (0xFF757575, 'Grey'),
];

/// The dot colour for a tag: its own, or the theme outline when unset.
Color tagDotColor(BuildContext context, int? color) =>
    color != null ? Color(color) : Theme.of(context).colorScheme.outline;

/// A small coloured dot standing for a tag.
class TagDot extends StatelessWidget {
  final int? color;
  final double size;
  const TagDot({super.key, required this.color, this.size = 8});

  @override
  Widget build(BuildContext context) => Container(
        width: size,
        height: size,
        decoration: BoxDecoration(
          color: tagDotColor(context, color),
          shape: BoxShape.circle,
        ),
      );
}

/// A compact read-only tag label: coloured dot plus name.
class TagChip extends StatelessWidget {
  final Tag tag;
  const TagChip({super.key, required this.tag});

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final base = tag.color != null ? Color(tag.color!) : colorScheme.outline;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
      decoration: BoxDecoration(
        color: base.withValues(alpha: 0.14),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: base.withValues(alpha: 0.5), width: 0.8),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          TagDot(color: tag.color, size: 6),
          const SizedBox(width: 4),
          Flexible(
            child: Text(
              tag.name,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 11, color: colorScheme.onSurface),
            ),
          ),
        ],
      ),
    );
  }
}

/// Up to [max] tag chips for [tagIds] (in tag-manager order) plus a "+N"
/// for the rest. Ids of deleted tags are skipped; renders nothing if none
/// are left.
class TagChipRow extends ConsumerWidget {
  final List<int> tagIds;
  final int max;
  const TagChipRow({super.key, required this.tagIds, this.max = 3});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (tagIds.isEmpty) return const SizedBox.shrink();
    final all = ref.watch(tagsProvider).asData?.value ?? const <Tag>[];
    final wanted = tagIds.toSet();
    final tags = [for (final t in all) if (wanted.contains(t.id)) t];
    if (tags.isEmpty) return const SizedBox.shrink();
    final extra = tags.length - max;
    return Padding(
      padding: const EdgeInsets.only(top: 2),
      child: Wrap(
        spacing: 4,
        runSpacing: 2,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          for (final t in tags.take(max)) TagChip(tag: t),
          if (extra > 0)
            Text(
              '+$extra',
              style: TextStyle(
                fontSize: 11,
                color: Theme.of(context).colorScheme.onSurfaceVariant,
              ),
            ),
        ],
      ),
    );
  }
}

/// Opens the tag picker for a team or folder. [onChanged] gets the new tag
/// id list on every toggle, so the change applies right away.
Future<void> showAssignTagsSheet(
  BuildContext context, {
  required String title,
  required List<int> selected,
  required Future<void> Function(List<int> tagIds) onChanged,
}) =>
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (_) => AssignTagsSheet(
        title: title,
        initial: selected,
        onChanged: onChanged,
      ),
    );

/// Multi-select tag list with an inline "New tag" field. A new tag is
/// created and ticked straight away.
class AssignTagsSheet extends ConsumerStatefulWidget {
  final String title;
  final List<int> initial;
  final Future<void> Function(List<int> tagIds) onChanged;

  const AssignTagsSheet({
    super.key,
    required this.title,
    required this.initial,
    required this.onChanged,
  });

  @override
  ConsumerState<AssignTagsSheet> createState() => _AssignTagsSheetState();
}

class _AssignTagsSheetState extends ConsumerState<AssignTagsSheet> {
  late List<int> _selected = [...widget.initial];
  final _newTag = TextEditingController();

  @override
  void dispose() {
    _newTag.dispose();
    super.dispose();
  }

  Future<void> _set(List<int> next) async {
    setState(() => _selected = next);
    await widget.onChanged(next);
  }

  Future<void> _create() async {
    final name = _newTag.text.trim();
    if (name.isEmpty) return;
    final id = await createTag(ref, name);
    _newTag.clear();
    if (!_selected.contains(id)) await _set([..._selected, id]);
  }

  @override
  Widget build(BuildContext context) {
    final tags = ref.watch(tagsProvider).asData?.value ?? const <Tag>[];
    final selected = _selected.toSet();

    return Padding(
      // Keep the "New tag" field above the keyboard.
      padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
      child: SafeArea(
        child: ConstrainedBox(
          constraints: BoxConstraints(
            maxHeight: MediaQuery.sizeOf(context).height * 0.7,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 16, 8, 8),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        widget.title,
                        style: Theme.of(context)
                            .textTheme
                            .titleMedium
                            ?.copyWith(fontWeight: FontWeight.bold),
                      ),
                    ),
                    TextButton(
                      onPressed: _selected.isEmpty ? null : () => _set([]),
                      child: const Text('Clear'),
                    ),
                  ],
                ),
              ),
              const Divider(height: 1),
              Flexible(
                child: tags.isEmpty
                    ? const Padding(
                        padding: EdgeInsets.all(16),
                        child: Text('No tags yet. Create one below.'),
                      )
                    : ListView(
                        shrinkWrap: true,
                        children: [
                          for (final t in tags)
                            CheckboxListTile(
                              key: ValueKey(t.id),
                              value: selected.contains(t.id),
                              secondary: TagDot(color: t.color, size: 12),
                              title: Text(t.name),
                              onChanged: (checked) => _set(checked == true
                                  ? [..._selected, t.id]
                                  : [
                                      for (final id in _selected)
                                        if (id != t.id) id,
                                    ]),
                            ),
                        ],
                      ),
              ),
              const Divider(height: 1),
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 8, 8),
                child: Row(
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _newTag,
                        maxLength: kTagNameMaxLength,
                        textCapitalization: TextCapitalization.words,
                        decoration: const InputDecoration(
                          hintText: 'New tag',
                          counterText: '',
                          prefixIcon: Icon(Icons.sell_outlined),
                        ),
                        onSubmitted: (_) => _create(),
                      ),
                    ),
                    IconButton(
                      tooltip: 'Add tag',
                      icon: const Icon(Icons.add),
                      onPressed: _create,
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Picks a palette colour or "Default" (null). Pops the chosen value wrapped
/// in a record so "Default" is distinguishable from dismissing.
class TagColorPicker extends StatelessWidget {
  final int? current;
  const TagColorPicker({super.key, required this.current});

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    Widget swatch(int? color, String label) {
      final selected = color == current;
      return Tooltip(
        message: label,
        child: InkWell(
          customBorder: const CircleBorder(),
          onTap: () => Navigator.pop(context, (color: color)),
          child: Container(
            width: 36,
            height: 36,
            decoration: BoxDecoration(
              color: tagDotColor(context, color),
              shape: BoxShape.circle,
              border: Border.all(
                color: selected ? colorScheme.onSurface : Colors.transparent,
                width: 2.5,
              ),
            ),
            child: color == null
                ? Icon(Icons.format_color_reset,
                    size: 18, color: colorScheme.surface)
                : null,
          ),
        ),
      );
    }

    return AlertDialog(
      title: const Text('Tag colour'),
      content: Wrap(
        spacing: 10,
        runSpacing: 10,
        children: [
          swatch(null, 'Default'),
          for (final (c, name) in kTagPalette) swatch(c, name),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Cancel'),
        ),
      ],
    );
  }
}
