import 'package:drift/drift.dart';
import 'package:poke_team_dex/database/connection_native.dart'
    if (dart.library.html) 'package:poke_team_dex/database/connection_web.dart';
import 'package:poke_team_dex/database/ribbon_id_migration.dart';
import 'package:poke_team_dex/database/tables/app_config_table.dart';
import 'package:poke_team_dex/database/tables/favorites_table.dart';
import 'package:poke_team_dex/database/tables/int_list_converter.dart';
import 'package:poke_team_dex/database/tables/pokemon_instances_table.dart';
import 'package:poke_team_dex/database/tables/meta_table.dart';
import 'package:poke_team_dex/database/tables/pending_sync_ops_table.dart';
import 'package:poke_team_dex/database/tables/tags_table.dart';
import 'package:poke_team_dex/database/tables/team_folders_table.dart';
import 'package:poke_team_dex/database/tables/team_slots_table.dart';
import 'package:poke_team_dex/database/tables/teams_table.dart';

part 'app_database.g.dart';

@DriftDatabase(
  tables: [TeamFolders, Teams, TeamSlots, PendingSyncOps, Meta, AppConfigs, Favorites, PokemonInstances, Tags],
)
class AppDatabase extends _$AppDatabase {
  AppDatabase([QueryExecutor? executor])
      : super(executor ?? _openConnection());

  @override
  int get schemaVersion => 14;

  @override
  MigrationStrategy get migration => MigrationStrategy(
        onCreate: (m) => m.createAll(),
        onUpgrade: (m, from, to) async {
          if (from < 2) {
            await m.createTable(appConfigs);
          }
          if (from < 3) {
            // TeamFolders — sort order + soft-delete + sync status
            await m.addColumn(teamFolders, teamFolders.sortOrder);
            await m.addColumn(teamFolders, teamFolders.isDeleted);
            await m.addColumn(teamFolders, teamFolders.syncStatus);

            // Teams — format label + sort order + soft-delete + sync status
            await m.addColumn(teams, teams.formatLabel);
            await m.addColumn(teams, teams.sortOrder);
            await m.addColumn(teams, teams.isDeleted);
            await m.addColumn(teams, teams.syncStatus);

            // TeamSlots — all slot config fields + soft-delete + sync status
            await m.addColumn(teamSlots, teamSlots.formName);
            await m.addColumn(teamSlots, teamSlots.level);
            await m.addColumn(teamSlots, teamSlots.gender);
            await m.addColumn(teamSlots, teamSlots.isShiny);
            await m.addColumn(teamSlots, teamSlots.friendship);
            await m.addColumn(teamSlots, teamSlots.abilityName);
            await m.addColumn(teamSlots, teamSlots.natureName);
            await m.addColumn(teamSlots, teamSlots.heldItemName);
            await m.addColumn(teamSlots, teamSlots.move1);
            await m.addColumn(teamSlots, teamSlots.move2);
            await m.addColumn(teamSlots, teamSlots.move3);
            await m.addColumn(teamSlots, teamSlots.move4);
            await m.addColumn(teamSlots, teamSlots.evHp);
            await m.addColumn(teamSlots, teamSlots.evAtk);
            await m.addColumn(teamSlots, teamSlots.evDef);
            await m.addColumn(teamSlots, teamSlots.evSpa);
            await m.addColumn(teamSlots, teamSlots.evSpd);
            await m.addColumn(teamSlots, teamSlots.evSpe);
            await m.addColumn(teamSlots, teamSlots.ivHp);
            await m.addColumn(teamSlots, teamSlots.ivAtk);
            await m.addColumn(teamSlots, teamSlots.ivDef);
            await m.addColumn(teamSlots, teamSlots.ivSpa);
            await m.addColumn(teamSlots, teamSlots.ivSpd);
            await m.addColumn(teamSlots, teamSlots.ivSpe);
            await m.addColumn(teamSlots, teamSlots.isDeleted);
            await m.addColumn(teamSlots, teamSlots.syncStatus);
          }
          if (from < 4) {
            await m.createTable(favorites);
          }
          if (from < 5) {
            await m.addColumn(teamSlots, teamSlots.contestCool);
            await m.addColumn(teamSlots, teamSlots.contestBeautiful);
            await m.addColumn(teamSlots, teamSlots.contestCute);
            await m.addColumn(teamSlots, teamSlots.contestClever);
            await m.addColumn(teamSlots, teamSlots.contestTough);
            await m.addColumn(teamSlots, teamSlots.contestSheen);
          }
          if (from < 6) {
            await m.addColumn(teamSlots, teamSlots.ribbons);
          }
          if (from < 7) {
            await m.addColumn(teamSlots, teamSlots.isMegaEvolved);
          }
          if (from < 8) {
            await m.addColumn(teamSlots, teamSlots.hasGigantamax);
            await m.addColumn(teamSlots, teamSlots.gigantamaxEnabled);
            await m.addColumn(teamSlots, teamSlots.isAlpha);
          }
          if (from < 9) {
            await m.createTable(pokemonInstances);
            // Guard against duplicate column if this migration was partially
            // applied in a development build before the schema version was bumped.
            try {
              await m.addColumn(teamSlots, teamSlots.instanceId);
            } catch (_) {}
          }
          if (from < 10) {
            try {
              await m.addColumn(pokemonInstances, pokemonInstances.remoteId);
            } catch (_) {}
          }
          if (from < 11) {
            // BoolColumn variance prevents m.addColumn — use raw SQL.
            // Guard against duplicate column from dev builds (same as migrations 9 & 10).
            try {
              await customStatement(
                'ALTER TABLE teams ADD COLUMN is_box INTEGER NOT NULL DEFAULT 0',
              );
            } catch (_) {}
          }
          if (from < 12) {
            try {
              await m.addColumn(teamSlots, teamSlots.teraType);
            } catch (_) {}
          }
          if (from < 13) {
            // Tags (#463).
            try {
              await m.createTable(tags);
            } catch (_) {}
            try {
              await m.addColumn(teams, teams.tagIds);
            } catch (_) {}
            try {
              await m.addColumn(teamFolders, teamFolders.tagIds);
            } catch (_) {}
          }
          if (from < 14) {
            // Ribbon IDs (#491): pre-#490 IDs → today's, retired ones dropped.
            try {
              await migrateRibbonIdsV14(this);
            } catch (_) {}
          }
        },
      );
}

LazyDatabase _openConnection() {
  return LazyDatabase(openDatabaseConnection);
}
