"""Canonical job and application-tracking records for Nornix mobile.

The shape intentionally mirrors the desktop app's JSON records so that
cross-platform import/export can be added without another data migration.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from urllib.parse import urlparse


TRACKING_STAGES = (
    "Intressant",
    "Ansökt",
    "Intervju",
    "Erbjudande",
    "Avslag",
    "Ej aktuell",
)


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        value = value.get("text") or value.get("label") or value.get("name") or ""
    return " ".join(str(value).split())


def _date(value: Any) -> str:
    return _text(value)


def display_title(value: Any) -> str:
    title = _text(value)
    for index, character in enumerate(title):
        if character.isalpha():
            return title[:index] + character.upper() + title[index + 1 :]
    return title


def normalize_job_record(value: Any) -> dict[str, Any] | None:
    """Return a desktop-compatible job record, or None for invalid input."""
    if not isinstance(value, dict):
        return None

    title = display_title(value.get("title") or value.get("headline"))
    if not title:
        return None

    company = _text(value.get("company"))
    place = _text(value.get("place"))
    raw_url = _text(value.get("url") or value.get("webpage_url"))
    parsed_url = urlparse(raw_url)
    url = raw_url if parsed_url.scheme in ("http", "https") and parsed_url.netloc else ""
    published = _date(value.get("date") or value.get("published") or value.get("publication_date"))

    record: dict[str, Any] = {
        "id": _text(value.get("id")) or url or "|".join((title, company, place)),
        "title": title,
        "company": company,
        "place": place,
        "date": published,
        # Keep this alias for the first Android UI while the rest of the app
        # moves to the desktop field name, "date".
        "published": published,
        "url": url,
        "source": _text(value.get("source")) or "Okänd källa",
        "snippet": _text(value.get("snippet")),
        "note": _text(value.get("note")),
        "tags": _text(value.get("tags")),
        "lan": _text(value.get("lan")),
        "date_only": bool(value.get("date_only", False)),
        "public": bool(value.get("public", False)),
        "det": dict(value.get("det")) if isinstance(value.get("det"), dict) else {},
        "geo": value.get("geo") if isinstance(value.get("geo"), (dict, list, tuple)) else None,
        "km": value.get("km") if isinstance(value.get("km"), (int, float)) else None,
        "query": _text(value.get("query")),
        "match": dict(value.get("match")) if isinstance(value.get("match"), dict) else {},
        "wm": _text(value.get("wm")),
        "fav": bool(value.get("fav", False)),
        "new": bool(value.get("new", False)),
    }
    return record


def create_tracker_entry(
    job: dict[str, Any],
    status: str = "Intressant",
    today: str | None = None,
) -> dict[str, Any]:
    """Create the same application-tracker record shape used by desktop Nornix."""
    normalized = normalize_job_record(job) or {}
    day = today or date.today().isoformat()
    key = normalized.get("url") or normalized.get("id") or (
        f"{normalized.get('title', '')}|{normalized.get('company', '')}"
    )
    if status not in TRACKING_STAGES:
        status = "Intressant"

    deadline = (normalized.get("det") or {}).get("deadline")
    if isinstance(deadline, (date, datetime)):
        deadline = deadline.date().isoformat() if isinstance(deadline, datetime) else deadline.isoformat()
    else:
        deadline = _text(deadline) or None

    return {
        "id": key,
        "url": normalized.get("url", ""),
        "title": normalized.get("title", ""),
        "company": normalized.get("company", ""),
        "place": normalized.get("place", ""),
        "source": normalized.get("source", ""),
        "status": status,
        "added": day,
        "applied": None,
        "follow": None,
        "deadline": deadline,
        "notes": "",
        "contact": "",
        "log": [[day, status]],
    }


def normalize_tracker_entry(value: Any) -> dict[str, Any] | None:
    """Validate a saved tracker entry while preserving its desktop data fields."""
    if not isinstance(value, dict):
        return None
    title = _text(value.get("title"))
    if not title:
        return None
    status = _text(value.get("status"))
    if status not in TRACKING_STAGES:
        status = "Intressant"
    day = _text(value.get("added")) or date.today().isoformat()
    url = _text(value.get("url"))
    identifier = _text(value.get("id")) or url or f"{title}|{_text(value.get('company'))}"
    log = value.get("log") if isinstance(value.get("log"), list) else []
    clean_log = [
        [_text(item[0]), _text(item[1])]
        for item in log
        if isinstance(item, (list, tuple)) and len(item) >= 2
    ]
    return {
        **value,
        "id": identifier,
        "url": url,
        "title": title,
        "company": _text(value.get("company")),
        "place": _text(value.get("place")),
        "source": _text(value.get("source")),
        "status": status,
        "added": day,
        "applied": _text(value.get("applied")) or None,
        "follow": _text(value.get("follow")) or None,
        "deadline": _text(value.get("deadline")) or None,
        "notes": str(value.get("notes") or ""),
        "contact": str(value.get("contact") or ""),
        "log": clean_log,
    }
