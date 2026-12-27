"""Vercel Serverless Function entrypoint for Twiggy Genie.

Lives at the repository root (`api/index.py`) so Vercel sets `/var/task` to the
repo root rather than `backend/`. This keeps all sibling packages (`backend`,
`mcp_server`, `ai_agent`) and runtime dataset files (`data/*.json`) importable
with their canonical package names both locally and inside Vercel.
"""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from backend.main import app  # noqa: E402, F401
