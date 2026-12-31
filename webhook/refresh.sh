#!/bin/sh
# Brings every instance up to date. gcvctl fetches a release-backed database again only
# when its digest changed, and restarts only that instance's Redis. One run at a time: a
# trigger during a run waits for it to finish.
set -eu
cd "$GCV_HOME"
exec flock /tmp/gcvctl.lock ./gcvctl up all
