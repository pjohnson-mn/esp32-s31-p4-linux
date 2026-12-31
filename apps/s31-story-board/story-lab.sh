#!/bin/sh
# Optional Control Center foreground launcher. Install s31story first.
set -eu
if [ ! -x /mnt/apps/s31story ]; then
    echo "Check /mnt/apps/s31story installation and directory traversal permissions."
    exit 1
fi
exec /mnt/apps/s31story
