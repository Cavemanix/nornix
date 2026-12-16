"""Nornix 1.5 visual foundations.

The 1.5 identity uses a graphite foundation with a restrained sea-glass accent.
Semantic tokens are shared by navigation, workspaces, result rows and dialogs.
This module is deliberately independent from Tkinter for headless CI.
"""

_PALETTES = {
    "dark": {
        "canvas": "#0b1117",
        "sidebar": "#101922",
        "surface": "#141f29",
        "surface_alt": "#1a2833",
        "surface_hover": "#223541",
        "border": "#2a3b47",
        "text": "#edf4f6",
        "muted": "#a7b7bf",
        "quiet": "#788d98",
        "accent": "#3d8993",
        "accent_hover": "#347680",
        "accent_soft": "#18363c",
        "accent_text": "#91cbd0",
        "on_accent": "#f8ffff",
        "warning": "#d8b36c",
        "warning_surface": "#3b3222",
        "danger": "#e1848b",
        "danger_surface": "#42272e",
        "success": "#75c7a6",
        "success_surface": "#193a32",
    },
    "light": {
        "canvas": "#f2f5f6",
        "sidebar": "#e9eff1",
        "surface": "#ffffff",
        "surface_alt": "#f6f9fa",
        "surface_hover": "#eaf0f2",
        "border": "#d8e2e5",
        "text": "#17252c",
        "muted": "#52666f",
        "quiet": "#6d818a",
        "accent": "#167785",
        "accent_hover": "#126673",
        "accent_soft": "#dceff0",
        "accent_text": "#126673",
        "on_accent": "#ffffff",
        "warning": "#95651a",
        "warning_surface": "#fbf1dc",
        "danger": "#b84758",
        "danger_surface": "#fae9ec",
        "success": "#267a59",
        "success_surface": "#e3f3eb",
    },
}


def palette_for(mode="dark"):
    """Return a fresh semantic palette for the requested appearance mode."""
    key = "light" if str(mode).lower() == "light" else "dark"
    return dict(_PALETTES[key])
