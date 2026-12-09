"""Runtime configuration (all via environment variables)."""
import os
from pathlib import Path

DATA_DIR = Path(os.getenv("RR_DATA_DIR", "./data")).resolve()
SESSION_FILE = Path(os.getenv("RR_SESSION_FILE", str(DATA_DIR / "rocketreach_session.json"))).resolve()
DB_PATH = Path(os.getenv("RR_DB_PATH", str(DATA_DIR / "rocketreach.db"))).resolve()
EXPORT_DIR = DATA_DIR / "exports"
AUTH_TOKEN = os.getenv("MCP_AUTH_TOKEN", "")  # bearer token for the HTTP transport


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
