# App database

The app stores everything locally in SQLite through
[Drift](https://drift.simonbinder.eu). Tables live in `lib/database/tables/`,
and the schema version in `lib/database/app_database.dart` (`schemaVersion`).
On the web the database runs in the browser (WebAssembly SQLite).

## Changing the schema

Every schema change follows the same steps:

1. Add or change the column in the table class (`lib/database/tables/`).
2. Bump `schemaVersion` by 1.
3. Add an `if (from < N)` block for the new version in `onUpgrade`.
4. Wrap **every** statement in that block in `try/catch`.
5. Regenerate the code: `dart run build_runner build --delete-conflicting-outputs`.
6. Commit the generated `app_database.g.dart` with the migration.

```dart
onUpgrade: (m, from, to) async {
  if (from < 2) {
    try {
      await m.addColumn(teams, teams.formatLabel);
    } catch (_) {
      // Column may already exist on dev builds that were ahead of this migration.
    }
  }
  // … one `if (from < N)` block per version
},
```

## Rules

- **Step through versions in order.** Someone upgrading from 2 to 4 runs the
  `from < 3` and `from < 4` blocks in turn; never merge two versions.
- **`try/catch` every migration statement.** Dev builds often have the column
  already; a bare `addColumn` would crash them. Only migrations swallow errors.
- **Boolean columns** can't go through `m.addColumn()`: use
  `customStatement('ALTER TABLE … ADD COLUMN … INTEGER NOT NULL DEFAULT 0')`.
- **Never reuse or reset** a schema version.
- **Test both paths:** a fresh install (`onCreate`) and an upgrade from the
  previous version.
- A column that syncs also needs the server model, an Alembic migration, the
  sync schemas and the Flutter sync service updated; see
  [Conventions](../developing/conventions.md).
