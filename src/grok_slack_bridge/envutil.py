from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv


def load_project_env() -> Path:
    """Load .env from cwd and project root. Returns project root."""
    load_dotenv()
    here = Path(__file__).resolve()
    project_root = here.parents[2]
    env_file = project_root / ".env"
    if env_file.exists():
        load_dotenv(env_file, override=False)
    return project_root
