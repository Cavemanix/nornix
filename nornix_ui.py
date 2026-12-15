"""Nornix 1.5 visual foundations.

Centralized semantic colours keep the desktop interface consistent across
its navigation, search workspace and result cards. The module is deliberately
independent from Tkinter so it is safe to import in headless CI.
"""

_PALETTES = {
    "dark": {
        "canvas": "#10151e",
        "sidebar": "#141c29",
        "surface": "#1d2939",
        "surface_alt": "#243247",
        "surface_hover": "#29384f",
        "border": "#304056",
        "text": "#f1f5f9",
        "muted": "#a7b4c6",
        "quiet": "#8b9ab0",
        "accent": "#2866d3",
        "accent_hover": "#1f55b8",
        "accent_soft": "#203b63",
        "accent_text": "#8ab4ff",
        "on_accent": "#ffffff",
        "warning": "#fbbf24",
        "warning_surface": "#493819",
        "danger": "#fb7185",
        "danger_surface": "#4b2632",
        "success": "#4ade80",
        "success_surface": "#173b31",
    },
    "light": {
        "canvas": "#f3f6fb",
        "sidebar": "#ffffff",
        "surface": "#ffffff",
        "surface_alt": "#f7f9fc",
        "surface_hover": "#edf2f8",
        "border": "#dce4ee",
        "text": "#172033",
        "muted": "#526176",
        "quiet": "#64748b",
        "accent": "#2563eb",
        "accent_hover": "#1d4ed8",
        "accent_soft": "#eaf1ff",
        "accent_text": "#1d4ed8",
        "on_accent": "#ffffff",
        "warning": "#a16207",
        "warning_surface": "#fff4d6",
        "danger": "#be123c",
        "danger_surface": "#fff1f2",
        "success": "#15803d",
        "success_surface": "#ecfdf3",
    },
}


def palette_for(mode="dark"):
    """Return a fresh semantic palette for the requested appearance mode."""
    key = "light" if str(mode).lower() == "light" else "dark"
    return dict(_PALETTES[key])
