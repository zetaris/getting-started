"""The read-only statement check, shared with the object store viewer's server.

check_statement is the one piece of that server worth not writing twice, and it is a pure function. It is loaded
from the object store kit by path, so a fix there reaches this viewer too.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "object_stores" / "scripts" / "serve_viewer.py"
_spec = importlib.util.spec_from_file_location("object_store_serve_viewer", _SRC)
_mod = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _mod
_spec.loader.exec_module(_mod)  # runs only the module's imports and constants; main() is not called

check_statement = _mod.check_statement
strip_literals = _mod.strip_literals
