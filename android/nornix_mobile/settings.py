"""Desktop-compatible Nornix settings and search-profile defaults."""

from __future__ import annotations

from copy import deepcopy
from collections.abc import Mapping
from typing import Any

from .storage import load_json_document, save_json_document


SOURCE_NAMES = (
    "Arbetsförmedlingen",
    "JobAd Links",
    "Offentliga jobb",
    "Offentligajobb.se",
    "Ledigajobb",
    "Randstad",
    "Jobbsafari",
    "Academic Work",
    "StudentConsulting",
    "Lernia",
    "Manpower",
    "LinkedIn",
    "Indeed",
    "Jooble",
    "Egna sidor",
    "Distansjobb",
)

# Matches the desktop defaults: the four open/API-based core sources and
# Randstad are enabled; optional and experimental sources remain opt-in.
DEFAULT_ENABLED_SOURCES = {
    "Arbetsförmedlingen",
    "JobAd Links",
    "Offentliga jobb",
    "Ledigajobb",
    "Randstad",
}

DEFAULT_TITLES = (
    "HR-generalist",
    "HR-administratör",
    "HR-koordinator",
    "Administratör",
    "Rekryterare",
    "Handläggare",
    "Analytiker",
)

DEFAULT_FILTERS = {
    "dead": "Alla ansökningsdagar",
    "emp": "Alla anställningar",
    "hrs": "Alla omfattningar",
    "mt": "Alla matchningar",
    "dist": "Alla avstånd",
    "wm": "Alla arbetsplatser",
}

DEFAULT_MATCH_SETTINGS = {
    "want": [],
    "key": [],
    "excl": [],
    "hide_excl": True,
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "titles": {},
    "sources2": {name: name in DEFAULT_ENABLED_SOURCES for name in SOURCE_NAMES},
    "hours": "48",
    "strict": True,
    "undated": True,
    "kommuner": [],
    "general": False,
    "filters": DEFAULT_FILTERS,
    "match": DEFAULT_MATCH_SETTINGS,
    "follow": [],
    "home": None,
    "custom": [],
    "contact": "",
    "jooble_key": "",
    "auto": False,
    "transit": False,
    "remote_any": False,
    "update_check": True,
    "more_filters": False,
    "hide_toolbar": False,
    "appearance_mode": "dark",
    "lang": "sv",
    "welcomed": False,
    "profiles": {},
    "profile": "(ingen profil)",
}


def default_settings() -> dict[str, Any]:
    """Return a deep copy so callers cannot mutate module defaults."""
    return deepcopy(DEFAULT_SETTINGS)


def normalize_settings(value: Any) -> dict[str, Any]:
    """Merge a saved settings object with current desktop-compatible defaults.

    Unknown keys are preserved so a newer desktop version's settings are not
    silently discarded by an older Android build.
    """
    raw = dict(value) if isinstance(value, Mapping) else {}
    result = default_settings()
    result.update(raw)

    # Desktop currently writes this mapping as "sources2"; accept "sources"
    # too for profiles and older experimental builds.
    raw_sources = raw.get("sources2", raw.get("sources", {}))
    source_values = deepcopy(DEFAULT_SETTINGS["sources2"])
    if isinstance(raw_sources, Mapping):
        source_values.update({str(key): bool(enabled) for key, enabled in raw_sources.items()})
    result["sources2"] = source_values

    raw_titles = raw.get("titles", {})
    result["titles"] = (
        {str(title).strip(): bool(enabled) for title, enabled in raw_titles.items() if str(title).strip()}
        if isinstance(raw_titles, Mapping)
        else {}
    )

    hours = str(result.get("hours", "48"))
    result["hours"] = hours if hours in {"24", "48", "72", "168"} else "48"

    filters = default_settings()["filters"]
    raw_filters = raw.get("filters", {})
    if isinstance(raw_filters, Mapping):
        filters.update({str(key): item for key, item in raw_filters.items()})
    result["filters"] = filters

    match = default_settings()["match"]
    raw_match = raw.get("match", {})
    if isinstance(raw_match, Mapping):
        match.update(raw_match)
    for key in ("want", "key", "excl"):
        if not isinstance(match.get(key), list):
            match[key] = []
    match["hide_excl"] = bool(match.get("hide_excl", True))
    result["match"] = match

    for key in ("kommuner", "follow"):
        items = raw.get(key, [])
        result[key] = list(dict.fromkeys(str(item).strip() for item in items if str(item).strip())) if isinstance(items, list) else []

    for key in ("auto", "transit", "remote_any", "update_check", "more_filters",
                "hide_toolbar", "strict", "undated", "general", "welcomed"):
        result[key] = bool(result.get(key, DEFAULT_SETTINGS.get(key, False)))

    result["appearance_mode"] = result.get("appearance_mode") if result.get("appearance_mode") in {"dark", "light"} else "dark"
    result["lang"] = result.get("lang") if result.get("lang") in {"sv", "en"} else "sv"
    result["contact"] = str(result.get("contact") or "")
    result["jooble_key"] = str(result.get("jooble_key") or "")
    result["custom"] = result.get("custom") if isinstance(result.get("custom"), list) else []
    result["profiles"] = dict(result.get("profiles")) if isinstance(result.get("profiles"), Mapping) else {}
    result["profile"] = str(result.get("profile") or "(ingen profil)")
    result["home"] = result.get("home") if isinstance(result.get("home"), Mapping) else None

    return result


def load_settings(path: str) -> dict[str, Any]:
    return normalize_settings(load_json_document(path, {}))


def save_settings(path: str, value: Any) -> dict[str, Any]:
    normalized = normalize_settings(value)
    save_json_document(path, normalized)
    return normalized


def selected_sources(value: Any) -> list[str]:
    """Return enabled source names in desktop priority order."""
    settings = normalize_settings(value)
    return [name for name in SOURCE_NAMES if settings["sources2"].get(name, False)]
