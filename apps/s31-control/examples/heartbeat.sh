#!/bin/sh
echo "Hello from the S31"
id
while :; do
    read seconds rest < /proc/uptime
    echo "Uptime: $seconds seconds"
    sleep 5
done
