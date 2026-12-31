#!/bin/sh
set -eu
here=$(CDPATH= cd "$(dirname "$0")" && pwd)
exec sh "$here/../../../apps/s31-control/discover.sh" "$@"
