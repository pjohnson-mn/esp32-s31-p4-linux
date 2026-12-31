"""Run host tests against the build in apps/s31-dashboard."""
import os
from pathlib import Path
import runpy

if __name__ == "__main__":
    app = Path(__file__).resolve().parents[3] / "apps" / "s31-dashboard"
    os.chdir(app)
    runpy.run_path(str(app / "smoke.py"), run_name="__main__")
