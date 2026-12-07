# Dump and restore

Use the `postgres:18` Docker image so the client tools match the server's major
version (a local `pg_dump` may be older). `$SOURCE` and `$TARGET` are CLI
connection strings (`postgresql://…?sslmode=require`; see
[Neon](neon.md#connection-string)). Run from any folder; the dump lands in
`$PWD`.

```bash
# Dump only the app's tables
docker run --rm -v "$PWD":/dump postgres:18 \
  pg_dump -Fc -v -n public --no-owner --no-acl -d "$SOURCE" -f /dump/db.dump

# Restore
docker run --rm -v "$PWD":/dump postgres:18 \
  pg_restore -v --no-owner --no-acl -d "$TARGET" /dump/db.dump
```

| Flag | What it does |
|---|---|
| `-Fc` | Custom-format dump (compressed; what `pg_restore` reads) |
| `-n public` | Only the `public` schema, where the app's tables live |
| `--no-owner --no-acl` | Skip ownership and grants, so the dump restores under any user |

`schema "public" already exists` during a restore is expected and harmless. To
wipe a target first: `DROP SCHEMA public CASCADE; CREATE SCHEMA public;`.

## Verify

Compare exact row counts on both sides:

```bash
Q="SELECT table_name, (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM public.%I', table_name), false, true, '')))[1]::text::int FROM information_schema.tables WHERE table_schema='public' ORDER BY 1;"
docker run --rm postgres:18 psql -At -d "$SOURCE" -c "$Q" > a.txt
docker run --rm postgres:18 psql -At -d "$TARGET" -c "$Q" > b.txt
diff a.txt b.txt && echo MATCH
```

Delete dump files afterwards: they contain every user's data.
