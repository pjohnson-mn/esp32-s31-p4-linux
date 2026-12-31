#!/bin/sh
set -eu
here=$(CDPATH= cd "$(dirname "$0")" && pwd)
exec bash "$here/../../../apps/s31-dashboard/build.sh" "$@"
