#!/bin/sh
# Daily Neon → local Postgres backup (#323).
#
# Follows the API's active database (#562), read from its state file (the API's
# state folder, mounted read-only at /state):
#   - neon (or no state file): the steps below;
#   - local (the API runs on backup-db, #559): pg_dump backup-db to a dump file,
#     check it reads back, rotate, record success. No restore (backup-db is the
#     live database) and no connection to Neon.
#
# Each run in neon mode:
#   1. pg_dump the public schema from Neon (direct endpoint) to a timestamped file;
#      cache tables are dumped as schema only (#554)
#   2. restore it into the local backup Postgres (fresh public schema every time)
#   3. verify per-table row counts match exactly between Neon and the local copy
#      (cache tables excluded: the copy holds none of their rows)
#      (one retry after 60s on any failure)
#   4. rotate dump files, keeping the newest $KEEP_DUMPS
#   5. record success time (read by the container healthcheck)
#
# Runs once at container start, then daily at $BACKUP_HOUR_UTC.
# Usage inside the container: backup.sh          → scheduler loop
#                             backup.sh --once   → single run, exit code = result
set -u

: "${SOURCE_URL:?SOURCE_URL must be set (Neon direct endpoint, postgresql://...?sslmode=require)}"
: "${BACKUP_DB_PASSWORD:?BACKUP_DB_PASSWORD must be set}"
BACKUP_DIR="${BACKUP_DIR:-/backups}"
STATE_FILE="${STATE_FILE:-/state/database.json}"
RETRY_DELAY_S="${RETRY_DELAY_S:-60}"
KEEP_DUMPS="${KEEP_DUMPS:-14}"
BACKUP_HOUR_UTC="${BACKUP_HOUR_UTC:-8}"
LOKI_URL="${LOKI_URL:-}"
LOCAL_URL="${LOCAL_URL:-postgresql://backup:${BACKUP_DB_PASSWORD}@backup-db:5432/poketeamdex}"

# Cache tables (#554): the API rebuilds their rows from PokéAPI, Showdown and
# the sprite service, so only their schema is copied. Their data is most of
# the database, and Neon's free plan caps data transfer at 5 GB a month.
CACHE_TABLES="pokemon_resolved catalog_cache"
EXCLUDE_CACHE_DATA=""
for t in $CACHE_TABLES; do EXCLUDE_CACHE_DATA="$EXCLUDE_CACHE_DATA --exclude-table-data=public.$t"; done
CACHE_TABLES_SQL=$(printf "'%s'," $CACHE_TABLES | sed 's/,$//')

log() {
  level="$1"; shift
  line="ts=$(date -u +%Y-%m-%dT%H:%M:%SZ) level=$level job=neon-backup msg=\"$*\""
  echo "$line"
  if [ -n "$LOKI_URL" ]; then
    # Same label scheme as the API's direct Loki pushes (app/core/logging.py).
    esc=$(printf '%s' "$line" | sed 's/\\/\\\\/g; s/"/\\"/g')
    curl -s -m 5 -o /dev/null -H 'Content-Type: application/json' \
      -X POST "${LOKI_URL%/}/loki/api/v1/push" \
      -d "{\"streams\":[{\"stream\":{\"job\":\"server\",\"source\":\"direct\",\"app\":\"poketeamdex_backup\",\"level\":\"$level\"},\"values\":[[\"$(date +%s)000000000\",\"$esc\"]]}]}" \
      || true
  fi
}

COUNT_SQL="SELECT table_name, (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM public.%I', table_name), false, true, '')))[1]::text::int FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' AND table_name NOT IN ($CACHE_TABLES_SQL) ORDER BY 1;"

# The API's active database: "local", "neon", or "unknown" when the state file
# exists but can't be read (a run then fails rather than risk restoring over a
# live backup-db). No state file means Neon, as it does for the API.
active_database() {
  [ -e "$STATE_FILE" ] || { echo neon; return; }
  [ -r "$STATE_FILE" ] || { echo unknown; return; }
  active=$(tr -d '\n' < "$STATE_FILE" | sed -n 's/.*"active"[[:space:]]*:[[:space:]]*"\([a-z]*\)".*/\1/p')
  [ "$active" = local ] && echo local || echo neon
}

rotate_and_record() {
  ls -1t "$BACKUP_DIR"/poketeamdex-*.dump | tail -n +"$((KEEP_DUMPS + 1))" | xargs -r rm --
  rm -f "$BACKUP_DIR"/*.partial
  date +%s > "$BACKUP_DIR/.last_success" || return 1
}

# The API runs on backup-db: dump it (same flags), don't touch it, skip Neon.
run_local() {
  ts=$(date -u +%Y%m%dT%H%M%SZ)
  dump="$BACKUP_DIR/poketeamdex-$ts.dump"
  log INFO "backup started mode=local (the API runs on backup-db: dump only, no restore)"
  # shellcheck disable=SC2086
  pg_dump -Fc -n public --no-owner --no-acl $EXCLUDE_CACHE_DATA -d "$LOCAL_URL" -f "$dump.partial" || { log ERROR "pg_dump from local Postgres failed"; return 1; }
  pg_restore -l "$dump.partial" > /dev/null || { log ERROR "dump from local Postgres is unreadable"; return 1; }
  mv "$dump.partial" "$dump" || return 1
  psql -At -v ON_ERROR_STOP=1 -d "$LOCAL_URL" -c "$COUNT_SQL" > /tmp/dst_counts || { log ERROR "row count on local failed"; return 1; }
  rotate_and_record || return 1
  size=$(du -h "$dump" | cut -f1)
  log INFO "backup succeeded mode=local file=$(basename "$dump") size=$size tables=[$(tr '\n' ' ' < /tmp/dst_counts)]"
}

run_once() {
  case "$(active_database)" in
    local) run_local; return $? ;;
    unknown) log ERROR "can't read the API's state file $STATE_FILE: not backing up"; return 1 ;;
  esac
  started=$(date +%s)
  ts=$(date -u +%Y%m%dT%H%M%SZ)
  dump="$BACKUP_DIR/poketeamdex-$ts.dump"
  log INFO "backup started mode=neon"

  # 1. Dump. Write to .partial first so a failed dump never counts as a backup.
  # shellcheck disable=SC2086 # EXCLUDE_CACHE_DATA is a list of options
  pg_dump -Fc -n public --no-owner --no-acl $EXCLUDE_CACHE_DATA -d "$SOURCE_URL" -f "$dump.partial" || { log ERROR "pg_dump from Neon failed"; return 1; }
  mv "$dump.partial" "$dump" || return 1

  # The API may have switched to backup-db while the dump ran: then it is the
  # live database and must not be replaced. Keep the dump, skip the rest.
  if [ "$(active_database)" != neon ]; then
    log WARN "the API switched to backup-db during the run (or its state became unreadable): kept the dump, not restoring"
    rotate_and_record
    return $?
  fi

  # 2. Restore into a fresh public schema (the dump recreates it).
  PGOPTIONS='-c client_min_messages=warning' psql -q -v ON_ERROR_STOP=1 -d "$LOCAL_URL" -c 'DROP SCHEMA IF EXISTS public CASCADE;' || { log ERROR "could not reset local schema"; return 1; }
  pg_restore --no-owner --no-acl --exit-on-error -d "$LOCAL_URL" "$dump" || { log ERROR "pg_restore into local Postgres failed"; return 1; }

  # 3. Verify: per-table row counts must match exactly. A write to Neon between the
  #    dump and the count can cause a one-off mismatch; attempt() retries once.
  psql -At -v ON_ERROR_STOP=1 -d "$SOURCE_URL" -c "$COUNT_SQL" > /tmp/src_counts || { log ERROR "row count on Neon failed"; return 1; }
  psql -At -v ON_ERROR_STOP=1 -d "$LOCAL_URL" -c "$COUNT_SQL" > /tmp/dst_counts || { log ERROR "row count on local failed"; return 1; }
  if [ ! -s /tmp/src_counts ] || [ "$(cat /tmp/src_counts)" != "$(cat /tmp/dst_counts)" ]; then
    log ERROR "verification failed: neon=[$(tr '\n' ' ' < /tmp/src_counts)] local=[$(tr '\n' ' ' < /tmp/dst_counts)]"
    return 1
  fi

  # 4. Rotate. 5. Record success, and when the restored data dates from (the
  #    dump's start): the API's stale_since after an emergency switch (#569).
  rotate_and_record || return 1
  echo "$started" > "$BACKUP_DIR/.last_copy_started" || return 1
  size=$(du -h "$dump" | cut -f1)
  log INFO "backup succeeded mode=neon file=$(basename "$dump") size=$size tables=[$(tr '\n' ' ' < /tmp/dst_counts)]"
}

seconds_until_next_run() {
  now=$(date -u +%s)
  target=$(date -u -d "today ${BACKUP_HOUR_UTC}:00" +%s)
  [ "$target" -le "$now" ] && target=$((target + 86400))
  echo $((target - now))
}

attempt() {
  # Every step in run_once checks its own exit status: `set -e` is ignored inside
  # functions called from `||`/`if`, so it can't be relied on here.
  run_once && return 0
  log WARN "backup attempt failed; retrying in ${RETRY_DELAY_S}s"
  sleep "$RETRY_DELAY_S"
  run_once || { log ERROR "backup failed after retry"; return 1; }
}

if [ "${1:-}" = "--once" ]; then
  attempt
  exit $?
fi

while true; do
  attempt || true
  wait_s=$(seconds_until_next_run)
  log INFO "next backup in ${wait_s}s (daily at ${BACKUP_HOUR_UTC}:00 UTC)"
  sleep "$wait_s"
done
