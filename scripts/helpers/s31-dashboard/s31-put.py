"""Compatibility entry point for the app in apps/s31-dashboard."""
from pathlib import Path
import runpy
import sys

app = Path(__file__).resolve().parents[3] / "apps" / "s31-dashboard"
sys.path.insert(0, str(app))
target = app / Path(__file__).name
if __name__ == "__main__":
    runpy.run_path(str(target), run_name="__main__")
else:
    globals().update({k: v for k, v in runpy.run_path(str(target)).items()
                      if not k.startswith("__")})
