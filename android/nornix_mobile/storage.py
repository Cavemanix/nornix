"""Small local JSON store for saved Android prototype jobs."""

from __future__ import annotations

import json
import os
from typing import Any


def job_key(job: dict[str, Any]) -> str:
    return str(job.get("id") or job.get("url") or "|".join(
        str(job.get(key) or "") for key in ("title", "company", "place")
    ))


def load_saved_jobs(path: str) -> list[dict[str, Any]]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            value = json.load(handle)
        if not isinstance(value, list):
            return []
        return [item for item in value if isinstance(item, dict)]
    except (OSError, ValueError, TypeError):
        return []


def save_saved_jobs(path: str, jobs: list[dict[str, Any]]) -> None:
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    temporary_path = path + ".tmp"
    with open(temporary_path, "w", encoding="utf-8") as handle:
        json.dump(jobs, handle, ensure_ascii=False, indent=2)
    os.replace(temporary_path, path)
