# S31 telemetry dashboard

The [source, offline preview and instructions](../../../apps/s31-dashboard/) moved to `apps/s31-dashboard`. Keep the full checkout. The existing build, deployment, uploader and smoke test commands here forward to that folder.

Your running server needs no update. Check `--action status` before using `--action start`. For a new installation, rebuild from source. The build now writes to `apps/s31-dashboard/dist` or `apps/s31-dashboard/host-test`. Local builds from the old directory stay where they are.
