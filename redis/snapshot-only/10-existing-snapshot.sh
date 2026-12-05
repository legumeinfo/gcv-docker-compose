#!/bin/sh
echo "This instance requires its own snapshot. Restore dump.rdb before starting Redis." >&2
exit 1
