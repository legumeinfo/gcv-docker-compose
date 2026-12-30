#!/bin/sh
# Puts the database at RDB_URL in /data/dump.rdb before Redis starts, or checks
# for a required local snapshot.
#
# The URL last fetched is kept in dump.rdb.url and its SHA-256 in dump.rdb.sha256, so a new
# RDB_URL or RDB_SHA256 fetches anew. RDB_SHA256, when set, must match the download. A
# download replaces dump.rdb only once it is complete and verified, and never replaces
# one this script didn't fetch, such as one loaded or put in place by hand.

set -eu

rdb=/data/dump.rdb
if [ -z "${RDB_URL:-}" ]; then
  if [ "${RDB_REQUIRE_EXISTING:-false}" = true ] && { [ ! -f "$rdb" ] || [ ! -s "$rdb" ]; }; then
    echo "Restore this instance's snapshot to $rdb before starting Redis." >&2
    exit 1
  fi
  exit 0
fi

digest() {
  sha256sum "$1" | cut -d' ' -f1
}

# Redis runs without saving, so the database in place is still the one recorded; a
# database fetched before digests were recorded is hashed instead.
digest_in_place() {
  if [ -f "$rdb.sha256" ]; then cat "$rdb.sha256"; else digest "$rdb"; fi
}

if [ -f "$rdb" ] && [ "$(cat "$rdb.url" 2>/dev/null)" = "$RDB_URL" ] &&
  { [ -z "${RDB_SHA256:-}" ] || [ "$(digest_in_place)" = "$RDB_SHA256" ]; }; then
  echo "$rdb is current with $RDB_URL"
  exit 0
fi

if [ -f "$rdb" ] && [ ! -f "$rdb.url" ]; then
  echo "$rdb wasn't fetched from a URL, so it isn't replaced; move it away to fetch $RDB_URL" >&2
  exit 1
fi

echo "fetching $RDB_URL"
curl -fsSL --retry 3 -o "$rdb.part" "$RDB_URL"
fetched=$(digest "$rdb.part")
if [ -n "${RDB_SHA256:-}" ] && [ "$fetched" != "$RDB_SHA256" ]; then
  rm -f "$rdb.part"
  echo "$RDB_URL does not match RDB_SHA256" >&2
  exit 1
fi
# Without a record, an interrupted swap leaves the new database to be hashed, not
# mistaken for the old one.
rm -f "$rdb.sha256"
mv "$rdb.part" "$rdb"
echo "$fetched" > "$rdb.sha256"
echo "$RDB_URL" > "$rdb.url"
echo "fetched $rdb"
