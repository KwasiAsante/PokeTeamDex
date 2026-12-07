# lib/shared/

Cross-feature utilities, widgets, and theme definitions. Nothing in `shared/` imports from `features/` — dependencies only flow inward.

---

## theme/

| File | Contents |
|------|----------|
| `app_theme.dart` | `AppTheme.buildTheme(colorScheme, brightness)` — Material 3 theme builder; seeds `ColorScheme` from a user-selected accent colour |
| `pokemon_type_colors.dart` | `kTypeColors` — map of all 18 Pokémon type names to their hex colour; used by `TypeBadge`, slot card gradients, and detail page accents |

---

## widgets/

Reusable UI components used across multiple features.

| File | Widget | Purpose |
|------|--------|---------|
| `async_value_states.dart` | `LoadingState`, `ErrorState`, `EmptyState` | Standard loading / error / empty placeholders with consistent Material 3 styling; `EmptyState` takes an optional `action` widget (e.g. a "Clear filters" button) |
| `type_badge.dart` | `TypeBadge` | Coloured pill chip for a single Pokémon type (`labelSmall`, 11sp); uses `kTypeColors` |
| `fallback_network_image.dart` | `FallbackNetworkImage` | `CachedNetworkImage` that walks an ordered URL list, moving to the next on load error; used for Pokémon icons (source chain PokéSprite → bamq/pokemon-sprites → PokéAPI fallback, see the root README's Data Sources) with `iconUrlCandidates()` (no single PokeAPI icon folder covers every variety, #327). `scale:` picks how icons are sized — `IconScale.fill` crops the transparent padding and scales every Pokémon to fill the box (team-row slots, #231); `IconScale.relative` keeps box-icon relative scale and normalises PokéAPI fallbacks to it — Sword/Shield icons drawn at box-icon pixel scale, other images (front sprites, Scarlet/Violet renders) cropped and fitted to `kFallbackIconFill` (0.5) of the box (Pokédex compact list, move/item/ability cross-reference lists, #333); `IconScale.none` (default) is a plain `BoxFit`. koenig menu icons (sprite service, #358) drop their top 12 padding rows (`IconLayout.cropTop`) and are then drawn exactly like box icons. Every self-hosted sprite URL in the list is followed by its upstream copy (`withUpstreamFallbacks`, #358), so images keep loading when the sprite service is down. Images are cached on disk by `SpriteCacheManager` (#505). On web, `.gif` and `.webp` URLs (gen 2 Crystal / gen 5 Black-White GIFs; the sprite service's WebP copies of the gen 3 Emerald / gen 4 HGSS animated PNGs) load with `ImageRenderMethodForWeb.HttpGet` (`webRenderMethodFor`): the default `<img>`-element loader decodes a single still frame, so they wouldn't animate. HttpGet needs CORS, which every GIF/WebP host the app uses sends |
| `pokemon_sprite.dart` | `PokemonSprite` | Sprite or artwork with a shiny toggle; walks `defaultUrl` → `fallbackUrl` → `fallbackUrl2` (each followed by its upstream copy when self-hosted, #358) through `FallbackNetworkImage`; a null URL shows the Poké Ball placeholder. It takes URLs only: the client-built `pokemonHomeUrl`/`pokemonHomeShinyUrl` helpers were removed (#516, #360 rule) |
| `favorite_button.dart` | `FavoriteButton` | Star `IconButton` that reads/writes the `Favorites` Drift table |
| `connectivity_status_button.dart` | `ConnectivityStatusButton` | AppBar wifi icon + coloured dot (green/amber/red); tapping opens connectivity status bottom sheet |
| `settings_button.dart` | `SettingsButton` | AppBar settings `IconButton` that navigates to `/settings` |
| `update_banner.dart` | `UpdateBanner` | Persistent banner shown when `updateCheckProvider` returns a newer version; links to per-platform download URL |
| `sprite_cache_manager.dart` | `SpriteCacheManager` | Disk cache for every network image (#505): 5,000 images, dropped after 365 days unused. `flutter_cache_manager`'s default keeps only 200 and evicts the least recently used, so a team list (~300 icons, loaded in the same order each start) re-downloaded every image on every start. Sprite service URLs carry their revision and are `immutable`, so a large, long-lived cache is safe. Every `CachedNetworkImage` / `CachedNetworkImageProvider` passes `cacheManager: SpriteCacheManager.instance` (a test in `test/unit/sprite_cache_manager_test.dart` enforces it). `clearLegacyImageCache()`, called unawaited from `main()` on every non-web start, empties the old default cache (`DefaultCacheManager.emptyCache()`) and deletes its `<temp>/libCachedImageData` folder, orphaned files included; failures are logged, never fatal |
| `skeleton_box.dart` | `SkeletonBox` | Animated shimmer placeholder for loading states in list tiles and detail screens |
| `stat_bar.dart` | `StatBar` | Animated progress bar for base stat display; fill animates on first render via `AnimationController` |
| `move_type_chip.dart` | `MoveTypeChip` | Compact type-coloured chip for move list tiles |
| `machine_disc.dart` | `MachineDisc` | One game's TM/HM/TR disc (#525), from the backend catalog's `machines[].sprite` (the sprite service's choice); a disc icon while the URL is null (service down, no file). Used by the item and move detail machine cards |
| `shutdown_dialog.dart` | `ShutdownDialog` | Confirmation dialog shown on desktop when the window is closed while a sync is in progress |

---

## providers/

| File | Providers | Output |
|------|-----------|--------|
| `app_provider.dart` | `themeProvider`, `accentColourProvider` | Read from `AppConfigs` Drift table; apply instantly app-wide via `MaterialApp` rebuild |

---

## utils/

| File | Exports | Purpose |
|------|---------|---------|
| `stat_calculator.dart` | `StatCalculator` | Gen III+ stat formula for HP and non-HP stats; used by the slot config real-time stat preview |
| `version_groups.dart` | `versionGroupLabel()`, `kVersionGroupLabels`, `kVersionGroupOrder`, `machineLabel()`, `machineSortKey()` | Short labels for every PokéAPI version group (`scarlet-violet` → `Scarlet/Violet`, `legends-za` → `Legends: Z-A`), shared by the move, item, ability and Pokémon detail screens (#525; replaced three copies that missed the DLCs, Let's Go, Z-A and keyed BD/SP wrongly). Release order for the Moves tab's game chips, and machine labels (`tm24` → `TM24`) and their sort order (TMs, HMs, TRs by number) for its TM column (#526) |
| `snack_bar.dart` | `showAppSnackBar()`, `snackBarError()` | Floating `SnackBar` helpers with `SnackBarBehavior.floating` applied consistently |
