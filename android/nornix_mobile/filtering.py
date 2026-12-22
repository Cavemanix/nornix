"""Desktop-compatible result filtering and sorting for Nornix Android."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from typing import Any


DEADLINE_OPTIONS = (
    "Alla ansökningsdagar",
    "Går ut inom 3 dagar",
    "Går ut inom 7 dagar",
    "Går ut inom 14 dagar",
    "Har sista ansökningsdag",
)
EMPLOYMENT_OPTIONS = (
    "Alla anställningar",
    "Utan vikariat",
    "Bara tillsvidare",
    "Bara tidsbegränsat",
    "Bara vikariat",
)
HOURS_OPTIONS = ("Alla omfattningar", "Bara heltid", "Bara deltid")
MATCH_OPTIONS = (
    "Alla matchningar",
    "Match ≥ 30 %",
    "Match ≥ 50 %",
    "Match ≥ 70 %",
)
WORKPLACE_OPTIONS = (
    "Alla arbetsplatser",
    "Distans",
    "Hybrid",
    "Distans eller hybrid",
)
SOURCE_OPTIONS = ("Alla källor", "🏛 Offentliga")
SORT_OPTIONS = (
    "Nyast först",
    "Bäst match",
    "Favoriter först",
    "Sista ansökningsdag",
    "Arbetsgivare",
    "Titel",
    "Plats",
)

FILTER_DEFAULTS: dict[str, Any] = {
    "dead": DEADLINE_OPTIONS[0],
    "emp": EMPLOYMENT_OPTIONS[0],
    "hrs": HOURS_OPTIONS[0],
    "mt": MATCH_OPTIONS[0],
    "wm": WORKPLACE_OPTIONS[0],
    "source": SOURCE_OPTIONS[0],
    "new": False,
    "favorites": False,
    # Reserved for the distance/commute phase; preserved when loading old profiles.
    "dist": "Alla avstånd",
}
SORT_DEFAULT = SORT_OPTIONS[0]


def normalize_filter_settings(value: Any, source_names: tuple[str, ...] | list[str] | None = None) -> dict[str, Any]:
    """Merge filter settings with safe desktop-compatible defaults.

    Callers that know the installed source list can pass it for strict source
    validation. Other callers preserve non-empty source names for forward
    compatibility with profiles created by a newer build.
    """
    raw = dict(value) if isinstance(value, Mapping) else {}
    result = dict(FILTER_DEFAULTS)
    result.update(raw)

    allowed = {
        "dead": DEADLINE_OPTIONS,
        "emp": EMPLOYMENT_OPTIONS,
        "hrs": HOURS_OPTIONS,
        "mt": MATCH_OPTIONS,
        "wm": WORKPLACE_OPTIONS,
    }
    for key, options in allowed.items():
        if result.get(key) not in options:
            result[key] = FILTER_DEFAULTS[key]

    source = result.get("source")
    if source_names is not None:
        valid_sources = set(SOURCE_OPTIONS) | set(source_names)
        if not isinstance(source, str) or source not in valid_sources:
            result["source"] = SOURCE_OPTIONS[0]
    elif not isinstance(source, str) or not source.strip():
        result["source"] = SOURCE_OPTIONS[0]

    result["new"] = bool(result.get("new", False))
    result["favorites"] = bool(result.get("favorites", False))
    return result


def normalize_sort(value: Any) -> str:
    return value if value in SORT_OPTIONS else SORT_DEFAULT


def parse_job_datetime(value: Any) -> datetime | None:
    """Parse common ISO date values into local naive datetimes."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        return datetime.combine(value, datetime.min.time())
    else:
        raw = str(value).strip()
        if not raw:
            return None
        if raw.endswith(("Z", "z")):
            raw = raw[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(raw)
        except (TypeError, ValueError, OverflowError):
            try:
                parsed = datetime.combine(date.fromisoformat(raw[:10]), datetime.min.time())
            except (TypeError, ValueError, OverflowError):
                return None
    if parsed.tzinfo is not None:
        try:
            parsed = parsed.astimezone().replace(tzinfo=None)
        except (ValueError, OverflowError):
            return None
    return parsed


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def employment_kind(job: Mapping[str, Any]) -> str | None:
    """Mirror desktop Nornix employment classification, including unknown data."""
    details = job.get("det") or {}
    if not isinstance(details, Mapping):
        details = {}
    employment = _norm(details.get("emp") or details.get("employment_type"))
    duration = _norm(details.get("duration"))
    title = _norm(job.get("title"))

    if "vikariat" in employment or "vikariat" in title:
        return "Vikariat"
    if (
        "behov" in employment
        or "timanställ" in employment
        or "timanställ" in title
    ):
        return "Behov"
    if (
        "sommar" in employment
        or "feriejobb" in employment
        or "sommarjobb" in title
    ):
        return "Sommar"
    if "tillsvidare" in duration:
        return "Tillsvidare"
    return "Tidsbegränsad" if duration else None


def hours_kind(job: Mapping[str, Any]) -> str | None:
    """Mirror desktop Nornix full-time/part-time inference."""
    details = job.get("det") or {}
    if not isinstance(details, Mapping):
        details = {}
    hours = _norm(details.get("hours"))
    if "heltid" in hours or "full-time" in hours or "full time" in hours:
        return "Heltid"
    if "deltid" in hours or "part-time" in hours or "part time" in hours:
        return "Deltid"

    scope = details.get("scope")
    maximum = None
    if isinstance(scope, (list, tuple)) and len(scope) >= 2:
        maximum = scope[1]
    elif isinstance(scope, Mapping):
        maximum = scope.get("max")
    try:
        if maximum is not None:
            return "Heltid" if float(maximum) >= 100 else "Deltid"
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def deadline_days(job: Mapping[str, Any], today: date | None = None) -> int | None:
    details = job.get("det") or {}
    if not isinstance(details, Mapping):
        return None
    deadline = parse_job_datetime(details.get("deadline"))
    if deadline is None:
        return None
    return (deadline.date() - (today or date.today())).days


def _matches_deadline(job: Mapping[str, Any], selected: str, today: date) -> tuple[bool, bool]:
    if selected == DEADLINE_OPTIONS[0]:
        return True, False
    days = deadline_days(job, today)
    if days is None:
        return False, True
    if days < 0:
        return False, False
    limit = {
        DEADLINE_OPTIONS[1]: 3,
        DEADLINE_OPTIONS[2]: 7,
        DEADLINE_OPTIONS[3]: 14,
    }.get(selected)
    return (days <= limit if limit is not None else True), False


def filter_and_sort_jobs(
    jobs: list[dict[str, Any]],
    filters: Mapping[str, Any] | None = None,
    *,
    query: str = "",
    hidden_urls: set[str] | None = None,
    hide_excluded: bool = True,
    sort_by: str = SORT_DEFAULT,
    today: date | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Apply the same result filters and sort choices as desktop Nornix 1.5.

    Returns the visible jobs and counters for ads excluded because a requested
    field was missing. Distance/commute filtering is intentionally left for
    the later location phase.
    """
    selected = normalize_filter_settings(filters)
    hidden = hidden_urls or set()
    term = _norm(query)
    current_day = today or date.today()
    visible: list[dict[str, Any]] = []
    missing = 0
    excluded = 0

    employment_filter = selected["emp"]
    required_employment = {
        "Bara tillsvidare": "Tillsvidare",
        "Bara tidsbegränsat": "Tidsbegränsad",
        "Bara vikariat": "Vikariat",
    }.get(employment_filter)
    match_threshold = {
        "Match ≥ 30 %": 30,
        "Match ≥ 50 %": 50,
        "Match ≥ 70 %": 70,
    }.get(selected["mt"])

    for job in jobs:
        url = str(job.get("url") or "")
        if url and url in hidden:
            continue
        if selected["new"] and not job.get("new"):
            continue
        if selected["source"] == "🏛 Offentliga":
            if not job.get("public"):
                continue
        elif selected["source"] != "Alla källor" and job.get("source") != selected["source"]:
            continue
        if term and term not in _norm(" ".join(
            str(job.get(key) or "") for key in ("title", "company", "place", "snippet")
        )):
            continue

        match = job.get("match") or {}
        if not isinstance(match, Mapping):
            match = {}
        if selected["favorites"] and not job.get("fav"):
            continue
        if hide_excluded and match.get("excl"):
            excluded += 1
            continue

        workplace = str(job.get("wm") or "")
        if selected["wm"] == "Distans" and workplace != "Distans":
            continue
        if selected["wm"] == "Hybrid" and workplace != "Hybrid":
            continue
        if selected["wm"] == "Distans eller hybrid" and workplace not in {"Distans", "Hybrid"}:
            continue

        if match_threshold is not None:
            score = match.get("pct")
            if score is None:
                missing += 1
                continue
            try:
                if float(score) < match_threshold:
                    continue
            except (TypeError, ValueError):
                missing += 1
                continue

        if selected["dead"] != DEADLINE_OPTIONS[0]:
            matches, unknown = _matches_deadline(job, selected["dead"], current_day)
            if not matches:
                missing += int(unknown)
                continue

        if employment_filter == "Utan vikariat":
            kind = employment_kind(job)
            if kind == "Vikariat":
                continue
        elif required_employment:
            kind = employment_kind(job)
            if kind != required_employment:
                missing += int(kind is None)
                continue

        if selected["hrs"] != HOURS_OPTIONS[0]:
            kind = hours_kind(job)
            required_hours = "Heltid" if selected["hrs"] == "Bara heltid" else "Deltid"
            if kind != required_hours:
                missing += int(kind is None)
                continue

        visible.append(job)

    selected_sort = normalize_sort(sort_by)
    if selected_sort == "Bäst match":
        visible.sort(
            key=lambda job: (job.get("match") or {}).get("pct")
            if (job.get("match") or {}).get("pct") is not None else -1,
            reverse=True,
        )
    elif selected_sort == "Favoriter först":
        # Stable sorts preserve newest-first order inside each favourite group.
        visible.sort(
            key=lambda job: parse_job_datetime(job.get("date")) or datetime.min,
            reverse=True,
        )
        visible.sort(key=lambda job: not bool(job.get("fav")))
    elif selected_sort == "Sista ansökningsdag":
        visible.sort(
            key=lambda job: (
                (days := deadline_days(job, current_day)) is None,
                days is not None and days < 0,
                days if days is not None else 0,
            )
        )
    elif selected_sort == "Arbetsgivare":
        visible.sort(key=lambda job: _norm(job.get("company")))
    elif selected_sort == "Titel":
        visible.sort(key=lambda job: _norm(job.get("title")))
    elif selected_sort == "Plats":
        visible.sort(key=lambda job: _norm(job.get("place")))
    else:
        visible.sort(
            key=lambda job: parse_job_datetime(job.get("date")) or datetime.min,
            reverse=True,
        )

    return visible, {"missing_details": missing, "excluded_terms": excluded}


__all__ = [
    "DEADLINE_OPTIONS",
    "EMPLOYMENT_OPTIONS",
    "FILTER_DEFAULTS",
    "HOURS_OPTIONS",
    "MATCH_OPTIONS",
    "SORT_DEFAULT",
    "SORT_OPTIONS",
    "SOURCE_OPTIONS",
    "WORKPLACE_OPTIONS",
    "deadline_days",
    "employment_kind",
    "filter_and_sort_jobs",
    "hours_kind",
    "normalize_filter_settings",
    "normalize_sort",
    "parse_job_datetime",
]
