"""Small, platform-neutral client for Nornix's first Android search source."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import requests

from .models import normalize_job_record


API_URL = "https://jobsearch.api.jobtechdev.se/search"
SOURCE_NAME = "Arbetsförmedlingen"
USER_AGENT = "Nornix-Android-Prototype/0.1"


def _text(value: Any) -> str:
    """Return a clean string for common JobTech API values."""
    if value is None:
        return ""
    if isinstance(value, dict):
        return _text(value.get("text") or value.get("label") or value.get("name"))
    return " ".join(str(value).split())


def display_title(value: Any) -> str:
    """Capitalize the first letter without changing the rest of the title."""
    title = _text(value)
    for index, character in enumerate(title):
        if character.isalpha():
            return title[:index] + character.upper() + title[index + 1 :]
    return title


def parse_search_queries(value: Any) -> list[str]:
    """Split a mobile search field into unique desktop-style job-title queries.

    Commas, semicolons and line breaks separate titles. Empty input returns an
    empty list so the caller can deliberately request a broad search.
    """
    # Do not use _text() here: it collapses newlines, which are meaningful
    # separators in the multi-title input field.
    raw = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    parts = []
    for line in raw.split("\n"):
        for candidate in line.replace(";", ",").split(","):
            title = " ".join(candidate.split())
            if title:
                parts.append(title)
    return list(dict.fromkeys(parts))


def _published_date(value: Any) -> str:
    raw = _text(value)
    if not raw:
        return ""
    try:
        normalized = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
        parsed = datetime.fromisoformat(normalized)
        return parsed.astimezone().strftime("%Y-%m-%d") if parsed.tzinfo else parsed.strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError):
        return raw[:10] if len(raw) >= 10 else raw


def normalize_job(hit: Any) -> dict[str, Any] | None:
    """Convert one JobTech search hit to the small mobile job model."""
    if not isinstance(hit, dict):
        return None

    title = display_title(hit.get("headline"))
    if not title:
        return None

    employer = hit.get("employer") if isinstance(hit.get("employer"), dict) else {}
    address = hit.get("workplace_address") if isinstance(hit.get("workplace_address"), dict) else {}
    description = hit.get("description") if isinstance(hit.get("description"), dict) else {}
    application = hit.get("application_details") if isinstance(hit.get("application_details"), dict) else {}

    company = _text(employer.get("name"))
    place = _text(address.get("municipality") or address.get("region") or address.get("country"))
    url = _text(hit.get("webpage_url") or application.get("url"))

    parsed_url = urlparse(url)
    if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
        url = ""

    publication = _published_date(hit.get("publication_date"))
    snippet = _text(description.get("text"))[:240]
    identifier = _text(hit.get("id")) or url or "|".join((title, company, place))

    return normalize_job_record({
        "id": identifier,
        "title": title,
        "company": company,
        "place": place,
        "date": publication,
        "url": url,
        "snippet": snippet,
        "det": {"description": _text(description.get("text")), "deadline": _text(hit.get("application_deadline"))},
        "source": SOURCE_NAME,
    })


def search_jobs(query: str, days: int = 14, limit: int = 50) -> list[dict[str, Any]]:
    """Search recent Swedish vacancies through the public JobTech JobSearch API.

    Search terms are sent directly to the public API. No Nornix server is involved.
    """
    days = max(1, min(int(days), 90))
    limit = max(1, min(int(limit), 100))
    cutoff = datetime.now() - timedelta(days=days)
    params: dict[str, Any] = {
        "published-after": cutoff.strftime("%Y-%m-%dT%H:%M:%S"),
        "limit": limit,
        "sort": "pubdate-desc",
    }
    query = _text(query)
    if query:
        params["q"] = query

    response = requests.get(
        API_URL,
        params=params,
        headers={"Accept": "application/json", "User-Agent": USER_AGENT},
        timeout=(8, 25),
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("Jobbsökningen gav ett oväntat svar från tjänsten.")

    hits = payload.get("hits")
    if not isinstance(hits, list):
        raise RuntimeError("Jobbsökningen saknar annonslistan i svaret.")

    jobs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for hit in hits:
        job = normalize_job(hit)
        if not job:
            continue
        key = job["id"] or job["url"]
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        job["query"] = query
        jobs.append(job)
    return jobs
