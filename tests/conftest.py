import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import os

os.environ.setdefault("PRE_AQUECER", "0")
