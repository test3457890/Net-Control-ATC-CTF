"""Run the tests from the project root.

Source lives in src/, configuration in config/, tests in tests/. The tests
resolve the example files relative to the project root, so this puts src/ on the
path and lets `python -m pytest` work from here.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
