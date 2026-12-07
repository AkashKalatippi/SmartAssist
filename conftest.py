"""
Ensures `backend/` is importable as the `app` package during tests,
regardless of the directory pytest is invoked from. backend/ is not
installed as a package (no setup.py/pyproject), so this is the
simplest reliable way to make `import app...` work from tests/.
"""

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
