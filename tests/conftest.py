import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
os.environ["CODETRACE_HOME"] = tempfile.mkdtemp(prefix="codetrace-tests-")
