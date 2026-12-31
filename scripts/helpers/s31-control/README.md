# Control Center has moved

The [app, examples and setup instructions](../../../apps/s31-control/) now live in `apps/s31-control`. Keep the full checkout together. The existing PowerShell launcher, Python commands and shell entry points here forward to the app. Reconnect as usual. No reinstall, reflash or boot change is required.

Builds now write to `apps/s31-control/dist` or `apps/s31-control/host-test`. Select files from [examples](../../../apps/s31-control/examples/) when importing an app. For a standalone inventory over SSH, run [discovery.py](../../../apps/s31-control/discovery.py) or stream the [original shell probe](../../../apps/s31-control/discover.sh) from its new path.

## Update an existing installation to fix high idle CPU

Follow the [supervisor upgrade steps](../../../apps/s31-control/README.md#update-an-existing-installation-to-fix-high-idle-cpu) if you have the older build.
