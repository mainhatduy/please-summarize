"""Small JSON persistence helpers for the bot's local data files."""

import json
import logging
import os
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "database"

log = logging.getLogger("bot.storage")


def load_json_dict(path: Path) -> dict:
    """Load a JSON object from ``path``; return ``{}`` when missing or unreadable."""
    if not path.exists():
        return {}
    try:
        with path.open(encoding="utf-8") as file:
            data = json.load(file)
    except Exception as error:
        log.error("Lỗi khi đọc %s: %s", path, error)
        return {}
    return data if isinstance(data, dict) else {}


def save_json_dict(path: Path, data: dict) -> None:
    """Atomically write ``data`` to ``path`` as pretty-printed JSON."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as file:
            json.dump(data, file, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception as error:
        log.error("Lỗi khi ghi %s: %s", path, error)
