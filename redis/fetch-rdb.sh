#!/bin/sh
# Puts the database at RDB_URL in /data/dump.rdb before Redis starts, or checks
# for a required local snapshot.
#
# The URL last fetched is kept in dump.rdb.url and its SHA-256 in dump.rdb.sha256, so a new
# RDB_URL or RDB_SHA256 fetches anew. RDB_SHA256, when set, must match the download. A
# download replaces dump.rdb only once it is complete and verified, and never replaces
# one this script didn't fetch, such as one loaded or put in place by hand.
#
# For a switch without downtime, gcvctl runs it with RDB_STAGE=1 to download into
# dump.rdb.next instead, which redis-next loads while Redis serves dump.rdb. The next
# ordinary run moves that file into place rather than downloading it again, and removes
# one staged for anything else. RDB_STAGE=discard only removes it.

set -eu

rdb=/data/dump.rdb
next=$rdb.next

discard_staged() {
  rm -f "$next" "$next.url" "$next.sha256"
}

if [ "${RDB_STAGE:-}" = discard ]; then
  discard_staged
  exit 0
fi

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
  discard_staged
  exit 0
fi

if [ -f "$rdb" ] && [ ! -f "$rdb.url" ]; then
  echo "$rdb wasn't fetched from a URL, so it isn't replaced; move it away to fetch $RDB_URL" >&2
  exit 1
fi

# A staged database counts once its records are written, the URL's last.
staged() {
  [ -f "$next" ] && [ "$(cat "$next.url" 2>/dev/null)" = "$RDB_URL" ] &&
    [ -s "$next.sha256" ] &&
    { [ -z "${RDB_SHA256:-}" ] || [ "$(cat "$next.sha256")" = "$RDB_SHA256" ]; }
}

if staged; then
  if [ "${RDB_STAGE:-}" = 1 ]; then
    echo "$next is staged from $RDB_URL"
    exit 0
  fi
  fetched=$(cat "$next.sha256")
  source=$next
else
  discard_staged
  echo "fetching $RDB_URL"
  curl -fsSL --retry 3 -o "$rdb.part" "$RDB_URL"
  fetched=$(digest "$rdb.part")
  if [ -n "${RDB_SHA256:-}" ] && [ "$fetched" != "$RDB_SHA256" ]; then
    rm -f "$rdb.part"
    echo "$RDB_URL does not match RDB_SHA256" >&2
    exit 1
  fi
  if [ "${RDB_STAGE:-}" = 1 ]; then
    mv "$rdb.part" "$next"
    echo "$fetched" > "$next.sha256"
    echo "$RDB_URL" > "$next.url"
    echo "staged $next"
    exit 0
  fi
  source=$rdb.part
fi
# Without a record, an interrupted swap leaves the new database to be hashed, not
# mistaken for the old one.
rm -f "$rdb.sha256"
mv "$source" "$rdb"
echo "$fetched" > "$rdb.sha256"
echo "$RDB_URL" > "$rdb.url"
discard_staged
echo "fetched $rdb"
