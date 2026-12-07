import 'package:cached_network_image/cached_network_image.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:poke_team_dex/features/items/providers/items_provider.dart';
import 'package:poke_team_dex/services/catalog/catalog_models.dart';
import 'package:poke_team_dex/shared/theme/pokemon_type_colors.dart';
import 'package:poke_team_dex/shared/widgets/async_value_states.dart';
import 'package:poke_team_dex/shared/widgets/connectivity_status_button.dart';
import 'package:poke_team_dex/shared/widgets/settings_button.dart';
import 'package:poke_team_dex/shared/widgets/sprite_cache_manager.dart';
import 'package:poke_team_dex/shared/widgets/type_badge.dart';


class ItemsScreen extends ConsumerStatefulWidget {
  const ItemsScreen({super.key});

  @override
  ConsumerState<ItemsScreen> createState() => _ItemsScreenState();
}

class _ItemsScreenState extends ConsumerState<ItemsScreen> {
  final _searchController = SearchController();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final saved = ref.read(itemsSearchProvider);
      if (saved.isNotEmpty) _searchController.text = saved;
    });
  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final filteredAsync = ref.watch(filteredItemsProvider);
    final pocket = ref.watch(itemPocketFilterProvider);
    final sort = ref.watch(itemSortProvider);
    final gen = ref.watch(itemsGenFilterProvider);
    final machineType = ref.watch(itemsMachineTypeFilterProvider);
    final search = ref.watch(itemsSearchProvider);
    // The machine type row shows under the Machines pocket only (#540).
    final showTypes = pocket == 'machines';

    // Persist filter/sort state across tab switches
    ref.listen(itemPocketFilterProvider, (_, _) {});
    ref.listen(itemSortProvider, (_, _) {});

    void setPocket(String? value) {
      ref.read(itemPocketFilterProvider.notifier).state = value;
      // The type filter belongs to the Machines pocket: leaving it clears it.
      if (value != 'machines') {
        ref.read(itemsMachineTypeFilterProvider.notifier).state = null;
      }
    }

    return Scaffold(
      appBar: AppBar(
        title: const Text('Items'),
        actions: [const ConnectivityStatusButton(), const SettingsButton()],
        bottom: PreferredSize(
          preferredSize: Size.fromHeight(showTypes ? 152 : 108),
          child: Column(
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(12, 4, 12, 4),
                child: SearchBar(
                  controller: _searchController,
                  hintText: 'Search items…',
                  leading: const Icon(Icons.search),
                  trailing: [
                    if (_searchController.text.isNotEmpty)
                      IconButton(
                        tooltip: 'Clear search',
                        icon: const Icon(Icons.clear),
                        onPressed: () {
                          _searchController.clear();
                          ref.read(itemsSearchProvider.notifier).state = '';
                        },
                      ),
                  ],
                  onChanged: (v) =>
                      ref.read(itemsSearchProvider.notifier).state = v,
                ),
              ),
              // Sort + category filter chips
              SizedBox(
                height: 44,
                child: ListView(
                  key: const ValueKey('items-filter-row'),
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsets.symmetric(
                      horizontal: 12, vertical: 4),
                  children: [
                    // Sort picker chip
                    _SortChip(current: sort),
                    const SizedBox(width: 6),
                    _GenChip(current: gen),
                    const SizedBox(width: 6),
                    // Pocket filter chips
                    for (final entry in kItemPockets.entries) ...[
                      FilterChip(
                        label: Text(entry.value),
                        selected: pocket == entry.key,
                        onSelected: (_) =>
                            setPocket(pocket == entry.key ? null : entry.key),
                      ),
                      const SizedBox(width: 6),
                    ],
                    // Clear filters
                    if (pocket != null || gen != null || machineType != null)
                      ActionChip(
                        avatar: const Icon(Icons.close, size: 16),
                        label: const Text('Clear'),
                        onPressed: () {
                          setPocket(null);
                          ref.read(itemsGenFilterProvider.notifier).state =
                              null;
                        },
                      ),
                  ],
                ),
              ),
              if (showTypes) _MachineTypeFilter(selected: machineType),
            ],
          ),
        ),
      ),
      body: filteredAsync.when(
        loading: () => LayoutBuilder(
          builder: (context, constraints) {
            if (constraints.maxWidth >= 600) {
              return SkeletonGridView(count: 12, mainAxisExtent: 76);
            }
            return const SkeletonListView(
              count: 12,
              itemExtent: 72,
              leading: SkeletonLeading.square,
            );
          },
        ),
        error: (e, _) => ErrorState(
          error: e,
          onRetry: () => ref.invalidate(itemsListProvider),
        ),
        data: (entries) {
          if (entries.isEmpty) {
            return const EmptyState(
              icon: Icons.search_off,
              title: 'No items found',
              subtitle: 'Try adjusting your search or filter.',
            );
          }
          return LayoutBuilder(
            builder: (context, constraints) {
              final isGrid = constraints.maxWidth >= 600;
              if (isGrid) {
                return GridView.builder(
                  padding: const EdgeInsets.all(8),
                  gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
                    crossAxisCount: 2,
                    mainAxisExtent: 76,
                    crossAxisSpacing: 8,
                    mainAxisSpacing: 8,
                  ),
                  itemCount: entries.length,
                  itemBuilder: (_, i) => _ItemGridCard(
                    item: entries[i],
                    machine: shownMachine(entries[i], search),
                  ),
                );
              }
              return ListView.builder(
                itemCount: entries.length,
                itemExtent: 72,
                itemBuilder: (_, i) => _ItemListItem(
                  item: entries[i],
                  machine: shownMachine(entries[i], search),
                ),
              );
            },
          );
        },
      ),
    );
  }
}

// ── Sort picker chip ──────────────────────────────────────────────────────────

class _SortChip extends ConsumerWidget {
  final ItemSort current;
  const _SortChip({required this.current});

  static const _options = [
    (ItemSort.idAscending,  'ID ↑',      'Lowest ID first'),
    (ItemSort.idDescending, 'ID ↓',      'Highest ID first'),
    (ItemSort.nameAZ,       'Name A → Z', 'Alphabetical'),
    (ItemSort.nameZA,       'Name Z → A', 'Reverse alphabetical'),
  ];

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final label = _options
        .firstWhere((o) => o.$1 == current,
            orElse: () => _options.first)
        .$2;

    return FilterChip(
      label: Text(label),
      avatar: const Icon(Icons.sort, size: 16),
      selected: current != ItemSort.idAscending,
      onSelected: (_) => _showPicker(context, ref),
    );
  }

  void _showPicker(BuildContext context, WidgetRef ref) {
    showModalBottomSheet<void>(
      context: context,
      builder: (_) => Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Padding(
            padding: EdgeInsets.all(16),
            child: Text('Sort by',
                style: TextStyle(
                    fontWeight: FontWeight.bold, fontSize: 16)),
          ),
          const Divider(height: 1),
          for (final (sort, label, subtitle) in _options)
            ListTile(
              title: Text(label),
              subtitle: Text(subtitle,
                  style: TextStyle(
                      fontSize: 12,
                      color: Theme.of(context)
                          .colorScheme
                          .onSurfaceVariant)),
              trailing: current == sort
                  ? const Icon(Icons.check)
                  : null,
              onTap: () {
                ref.read(itemSortProvider.notifier).state = sort;
                Navigator.pop(context);
              },
            ),
          const SizedBox(height: 8),
        ],
      ),
    );
  }
}

// ── Generation picker chip (#540) ────────────────────────────────────────────

class _GenChip extends ConsumerWidget {
  final int? current;
  const _GenChip({required this.current});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return FilterChip(
      key: const ValueKey('items-gen-chip'),
      label: Text(current == null ? 'Gen' : 'Gen $current'),
      avatar: const Icon(Icons.filter_list, size: 16),
      selected: current != null,
      onSelected: (_) => _showPicker(context, ref),
    );
  }

  void _showPicker(BuildContext context, WidgetRef ref) {
    void pick(int? gen) {
      ref.read(itemsGenFilterProvider.notifier).state = gen;
      Navigator.pop(context);
    }

    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (sheetContext) => ConstrainedBox(
        constraints: BoxConstraints(
          maxHeight: MediaQuery.of(sheetContext).size.height * 0.7,
        ),
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Padding(
                padding: EdgeInsets.all(16),
                child: Text('Introduced in',
                    style: TextStyle(
                        fontWeight: FontWeight.bold, fontSize: 16)),
              ),
              const Divider(height: 1),
              ListTile(
                title: const Text('All generations'),
                trailing: current == null ? const Icon(Icons.check) : null,
                onTap: () => pick(null),
              ),
              for (int g = 1; g <= 9; g++)
                ListTile(
                  key: ValueKey('items-gen-$g'),
                  title: Text('Generation $g'),
                  trailing: current == g ? const Icon(Icons.check) : null,
                  onTap: () => pick(g),
                ),
              const SizedBox(height: 8),
            ],
          ),
        ),
      ),
    );
  }
}

// ── Machine type chips (#540) ─────────────────────────────────────────────────

class _MachineTypeFilter extends ConsumerWidget {
  final String? selected;
  const _MachineTypeFilter({required this.selected});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final types = PokemonTypeColors.colors.keys
        .where((t) => t != 'unknown' && t != 'stellar')
        .toList()
      ..sort();

    return SizedBox(
      height: 44,
      child: ListView(
        key: const ValueKey('items-machine-types'),
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
        children: [
          for (final type in types) ...[
            FilterChip(
              key: ValueKey('items-machine-type-$type'),
              label: Text('${type[0].toUpperCase()}${type.substring(1)}'),
              selected: selected == type,
              selectedColor: (PokemonTypeColors.colors[type] ??
                      Theme.of(context).colorScheme.primary)
                  .withValues(alpha: 0.3),
              onSelected: (_) =>
                  ref.read(itemsMachineTypeFilterProvider.notifier).state =
                      selected == type ? null : type,
              padding: const EdgeInsets.symmetric(horizontal: 2),
              visualDensity: VisualDensity.compact,
            ),
            const SizedBox(width: 6),
          ],
        ],
      ),
    );
  }
}

String _fmtMove(String move) => move
    .split('-')
    .map((w) => w.isEmpty ? w : '${w[0].toUpperCase()}${w.substring(1)}')
    .join(' ');

/// A TM/HM/TR row's subtitle: its move's type and name (#540).
class _MachineMove extends StatelessWidget {
  final String item;
  final BackendItemMachine machine;
  const _MachineMove({required this.item, required this.machine});

  @override
  Widget build(BuildContext context) {
    return Row(
      key: ValueKey('item-row-machine-$item'),
      children: [
        TypeBadge(type: machine.type == 'unknown' ? '???' : machine.type),
        const SizedBox(width: 6),
        Flexible(
          child: Text(
            _fmtMove(machine.move),
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ),
      ],
    );
  }
}

class _ItemListItem extends StatelessWidget {
  final BackendItemEntry item;
  final BackendItemMachine? machine;
  const _ItemListItem({required this.item, this.machine});

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;

    return ListTile(
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
      leading: SizedBox(
        width: 40,
        height: 40,
        child: item.sprite != null
            ? CachedNetworkImage(
                imageUrl: item.sprite!,
                cacheManager: SpriteCacheManager.instance,
                fit: BoxFit.contain,
                errorWidget: (_, _, _) => Icon(
                  Icons.inventory_2_outlined,
                  color: colorScheme.onSurfaceVariant,
                ),
              )
            : Icon(
                Icons.inventory_2_outlined,
                color: colorScheme.onSurfaceVariant,
              ),
      ),
      title: Text(item.displayName, style: textTheme.bodyLarge),
      subtitle: machine != null
          ? _MachineMove(item: item.name, machine: machine!)
          : item.categoryLabel.isNotEmpty
              ? _CategoryChip(label: item.categoryLabel)
              : null,
      onTap: () => context.push('/items/${item.name}'),
    );
  }
}

// ── Item grid card ────────────────────────────────────────────────────────────

class _ItemGridCard extends StatelessWidget {
  final BackendItemEntry item;
  final BackendItemMachine? machine;
  const _ItemGridCard({required this.item, this.machine});

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;

    return Card(
      margin: EdgeInsets.zero,
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: () => context.push('/items/${item.name}'),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          child: Row(
            children: [
              SizedBox(
                width: 36,
                height: 36,
                child: item.sprite != null
                    ? CachedNetworkImage(
                        imageUrl: item.sprite!,
                        cacheManager: SpriteCacheManager.instance,
                        fit: BoxFit.contain,
                        errorWidget: (_, _, _) => Icon(
                          Icons.inventory_2_outlined,
                          color: colorScheme.onSurfaceVariant,
                          size: 20,
                        ),
                      )
                    : Icon(Icons.inventory_2_outlined,
                        color: colorScheme.onSurfaceVariant, size: 20),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Text(
                      item.displayName,
                      style: textTheme.bodyMedium
                          ?.copyWith(fontWeight: FontWeight.w600),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                    if (machine != null) ...[
                      const SizedBox(height: 2),
                      _MachineMove(item: item.name, machine: machine!),
                    ] else if (item.categoryLabel.isNotEmpty) ...[
                      const SizedBox(height: 2),
                      _CategoryChip(label: item.categoryLabel),
                    ],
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

class _CategoryChip extends StatelessWidget {
  final String label;
  const _CategoryChip({required this.label});

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 1),
      decoration: BoxDecoration(
        color: colorScheme.tertiaryContainer,
        borderRadius: BorderRadius.circular(4),
      ),
      child: Text(
        label,
        style: Theme.of(context).textTheme.labelSmall?.copyWith(
              color: colorScheme.onTertiaryContainer,
            ),
      ),
    );
  }
}

