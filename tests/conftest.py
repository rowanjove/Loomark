import os
import tempfile
from pathlib import Path

_DATA = Path(tempfile.mkdtemp(prefix="loomark-pytest-"))
os.environ.setdefault("LOOMARK_DATA_DIR", str(_DATA))
os.environ.setdefault("LOOMARK_TOKEN", "test-token-pytest")
