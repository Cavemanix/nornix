"""Small, atomic JSON storage helpers for private on-device Nornix data."""

from __future__ import annotations

import json
import os
import tempfile
from typing import Any


def load_json_document(path: str, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError, TypeError):
        return default


def save_json_document(path: str, value: Any) -> None:
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    file_descriptor, temporary_path = tempfile.mkstemp(
        prefix=".nornix-",
        suffix=".tmp",
        dir=folder,
    )
    try:
        with os.fdopen(file_descriptor, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    except Exception:
        try:
            os.unlink(temporary_path)
        except OSError:
            pass
        raise


def job_key(job: dict[str, Any]) -> str:
    return str(job.get("id") or job.get("url") or "|".join(
        str(job.get(key) or "") for key in ("title", "company", "place")
    ))


def load_saved_jobs(path: str) -> list[dict[str, Any]]:
    value = load_json_document(path, [])
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def save_saved_jobs(path: str, jobs: list[dict[str, Any]]) -> None:
    save_json_document(path, jobs)
