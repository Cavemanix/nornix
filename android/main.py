"""Nornix for Android — mobile-first companion to desktop Nornix 1.5."""
from __future__ import annotations

APP_VERSION = "0.5.0"

from nornix_mobile.diagnostics import (
    initialize_diagnostics, set_startup_stage, configure_app_data_dir, write_crash_report,
    mark_clean_shutdown,
)
initialize_diagnostics(APP_VERSION)
set_startup_stage("Importerar Kivy-moduler")

import os
import re
import threading
import traceback
from collections import Counter
import webbrowser
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode

from kivy.app import App
from kivy.clock import Clock
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.logger import Logger
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.checkbox import CheckBox
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.utils import platform

set_startup_stage("Kivy-modulerna har importerats.")

from nornix_mobile.api import parse_search_queries
from nornix_mobile.locations import COUNTY_NAMES, COUNTIES, ALL_MUNICIPALITIES, matches_selected_location
from nornix_mobile.models import (
    normalize_job_record, create_tracker_entry, normalize_tracker_entry, TRACKING_STAGES,
)
from nornix_mobile.settings import SOURCE_NAMES, load_settings, save_settings
from nornix_mobile.filtering import (
    DEADLINE_OPTIONS, EMPLOYMENT_OPTIONS, FILTER_DEFAULTS, HOURS_OPTIONS, MATCH_OPTIONS,
    SORT_DEFAULT, SORT_OPTIONS, SOURCE_OPTIONS, WORKPLACE_OPTIONS,
    filter_and_sort_jobs, normalize_filter_settings, normalize_sort,
)
from nornix_mobile.source_metadata import SOURCE_NOTICES
from nornix_mobile.storage import (
    job_key, load_saved_jobs, save_saved_jobs, load_json_document, save_json_document,
)

set_startup_stage("Nornix-modulerna har importerats.")
BG = (0.055, 0.067, 0.09, 1)
SURFACE = (0.085, 0.105, 0.15, 1)
CARD = (0.105, 0.13, 0.18, 1)
ACCENT = (0.16, 0.38, 0.88, 1)
TEXT = (0.94, 0.96, 1, 1)
MUTED = (0.66, 0.71, 0.80, 1)
GREEN = (0.12, 0.48, 0.34, 1)
WARN = (0.58, 0.34, 0.10, 1)


def label(text: str, size: float = 13, color: tuple = TEXT, height: float = 34, bold: bool = False) -> Label:
    widget = Label(text=str(text), color=color, font_size=sp(size), bold=bold,
                   halign="left", valign="middle", size_hint_y=None, height=dp(height))
    widget.bind(size=lambda obj, value: setattr(obj, "text_size", (obj.width, None)))
    return widget


def button(text: str, background: tuple = SURFACE, size: int = 12) -> Button:
    return Button(text=text, font_size=sp(size), color=TEXT, background_normal="",
                  background_down="", background_color=background, border=(0, 0, 0, 0))


def card_box(height: float = 120) -> BoxLayout:
    box = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(height),
                    padding=(dp(12), dp(9), dp(12), dp(9)), spacing=dp(4))
    with box.canvas.before:
        Color(*CARD)
        box._bg = RoundedRectangle(pos=box.pos, size=box.size, radius=[dp(12)])
    box.bind(pos=lambda obj, v: setattr(obj._bg, "pos", v),
             size=lambda obj, v: setattr(obj._bg, "size", v))
    return box


def make_scroll() -> tuple[BoxLayout, ScrollView]:
    content = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(9), padding=(0, dp(4), 0, dp(12)))
    content.bind(minimum_height=content.setter("height"))
    scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
    scroll.add_widget(content)
    return content, scroll


def norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").casefold().replace("-", " ").replace("/", " ")).strip()


def parse_when(value: Any) -> datetime | None:
    try:
        raw = str(value or "").strip()
        if not raw:
            return None
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return parsed.astimezone().replace(tzinfo=None) if parsed.tzinfo else parsed
    except (TypeError, ValueError, OverflowError):
        return None


def dedupe_key(job: dict[str, Any]) -> str:
    url = str(job.get("url") or "").strip()
    if url:
        try:
            parsed = urlparse(url)
            blocked = {"fbclid", "gclid", "dclid", "msclkid", "trk", "trackingid"}
            params = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)
                      if not k.lower().startswith("utm_") and k.lower() not in blocked]
            url = urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/") or "/",
                              "", urlencode(sorted(params)), ""))
        except Exception:
            url = url.split("#", 1)[0].rstrip("/")
        return "url:" + url
    return "job:" + "|".join(norm(job.get(k)) for k in ("title", "company", "place"))


def work_mode(job: dict[str, Any]) -> str:
    text = " ".join((str(job.get(k) or "") for k in ("title", "snippet", "tags"))) + " " + str((job.get("det") or {}).get("description") or "")
    if re.search(r"helt på distans|100\s*%\s*remote|fully remote|remote work|distansjobb|arbeta helt hemifrån|\bremote\b", text, re.I):
        return "Distans"
    if re.search(r"hybrid|delvis distans|distansarbete|på distans|hemifrån", text, re.I):
        return "Hybrid"
    return ""


def match_score(job: dict[str, Any], config: dict[str, Any]) -> tuple[int | None, list[str]]:
    text = norm(" ".join(str(job.get(k) or "") for k in ("title", "company", "place", "snippet", "tags"))
                + " " + str((job.get("det") or {}).get("description") or ""))
    wanted = [norm(x) for x in config.get("want", []) if norm(x)]
    important = [norm(x) for x in config.get("key", []) if norm(x)]
    excluded = [norm(x) for x in config.get("excl", []) if norm(x)]
    if not (wanted or important or excluded):
        return None, []
    hits = sum(1 for word in wanted if word in text)
    key_hits = sum(1 for word in important if word in text)
    total = len(wanted) + len(important) * 2
    score = round((hits + key_hits * 2) / total * 100) if total else None
    return score, [word for word in excluded if word in text]


class NornixApp(App):
    title = "Nornix"

    def build(self):
        set_startup_stage("NornixApp.build() startar.")
        try:
            return self._build_app()
        except Exception as exc:
            detail = traceback.format_exc()
            Logger.error("Nornix startup failed: " + detail)
            try:
                configure_app_data_dir(self.user_data_dir)
                os.makedirs(self.user_data_dir, exist_ok=True)
                with open(os.path.join(self.user_data_dir, "startup_error.txt"), "w", encoding="utf-8") as handle:
                    handle.write(detail)
            except Exception:
                pass
            report_path = write_crash_report(detail, APP_VERSION)
            report_message = (
                "Felrapport sparad i " + report_path
                if report_path else "Felrapport kunde inte exporteras. Se appens privata data om den är åtkomlig."
            )
            fallback = BoxLayout(orientation="vertical", padding=dp(18), spacing=dp(12))
            fallback.add_widget(Label(
                text="Nornix kunde inte starta.\n\n"
                     + exc.__class__.__name__ + ": " + str(exc)[:500]
                     + "\n\n" + report_message,
                color=TEXT, font_size=sp(14), halign="left", valign="middle"
            ))
            return fallback

    def _record_startup_error(self, detail: str):
        set_startup_stage("Fel när en vy skulle byggas.")
        Logger.error("Nornix page error: " + detail)
        try:
            configure_app_data_dir(self.user_data_dir)
            os.makedirs(self.user_data_dir, exist_ok=True)
            with open(os.path.join(self.user_data_dir, "startup_error.txt"), "a", encoding="utf-8") as handle:
                handle.write("\n\n" + detail)
        except Exception:
            pass
        write_crash_report(detail, APP_VERSION)

    def _build_app(self):
        configure_app_data_dir(self.user_data_dir)
        set_startup_stage("Läser inställningar och lokala jobbdata.")
        self.saved_path = os.path.join(self.user_data_dir, "saved_jobs.json")
        self.settings_path = os.path.join(self.user_data_dir, "settings.json")
        self.tracker_path = os.path.join(self.user_data_dir, "tracker.json")
        self.state_path = os.path.join(self.user_data_dir, "state.json")
        self.settings = load_settings(self.settings_path)
        self.jobs: list[dict[str, Any]] = []
        self.saved_jobs = [j for x in load_saved_jobs(self.saved_path) if (j := normalize_job_record(x))]
        raw_tracker = load_json_document(self.tracker_path, [])
        self.tracker = [j for x in raw_tracker if (j := normalize_tracker_entry(x))] if isinstance(raw_tracker, list) else []
        self.state = load_json_document(self.state_path, {})
        if not isinstance(self.state, dict):
            self.state = {}
        raw_hidden = self.state.get("hidden", [])
        raw_seen = self.state.get("seen", {})
        self.hidden = set(str(item) for item in raw_hidden if item) if isinstance(raw_hidden, (list, tuple, set)) else set()
        self.seen = dict(raw_seen) if isinstance(raw_seen, dict) else {}
        self.searching = False
        self.cancel_event = threading.Event()
        self.active_page = "search"
        self.filtered_jobs: list[dict[str, Any]] = []

        root = BoxLayout(orientation="vertical", padding=(dp(12), dp(10), dp(12), dp(8)), spacing=dp(8))
        with root.canvas.before:
            Color(*BG)
            self.root_bg = RoundedRectangle(pos=root.pos, size=root.size, radius=[0])
        root.bind(pos=lambda obj, v: setattr(self.root_bg, "pos", v),
                  size=lambda obj, v: setattr(self.root_bg, "size", v))

        top = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        top.add_widget(label("NORNIX", 23, (0.64, 0.76, 1, 1), 42, True))
        top.add_widget(label("Jobbsökning • v" + APP_VERSION, 10, MUTED, 42))
        root.add_widget(top)

        nav = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(5))
        self.nav_buttons = {}
        for page, title in (("search", "Sök"), ("saved", "Sparade"), ("tracker", "Ansök"), ("match", "Match"), ("radar", "Radar"), ("settings", "Mer")):
            b = button(title, SURFACE, 11)
            b.bind(on_release=lambda _b, p=page: self.show_page(p))
            nav.add_widget(b)
            self.nav_buttons[page] = b
        root.add_widget(nav)

        self.content = BoxLayout(orientation="vertical")
        root.add_widget(self.content)
        self.page_builders = {
            "search": self._build_search_page,
            "saved": self._build_saved_page,
            "tracker": self._build_tracker_page,
            "match": self._build_match_page,
            "radar": self._build_radar_page,
            "settings": self._build_settings_page,
        }
        self.pages = {}
        # Build only the first screen at startup. Other views are created when
        # opened, reducing startup memory and isolating optional widgets.
        set_startup_stage("Bygger appens första söksida.")
        self._build_search_page()
        self.show_page("search")
        set_startup_stage("Nornix-gränssnittet är färdigbyggt.")
        return root

    def on_start(self):
        set_startup_stage("Kivy har startat Nornix-gränssnittet.")

    def _page(self, heading: str, intro: str = ""):
        page = BoxLayout(orientation="vertical", spacing=dp(8))
        content, scroll = make_scroll()
        content.add_widget(label(heading, 21, TEXT, 38, True))
        if intro:
            content.add_widget(label(intro, 11, MUTED, 44))
        page.add_widget(scroll)
        return page, content

    def _build_search_page(self):
        self.search_page, body = self._page("Hitta nästa jobb", "Flera källor. En sökning. Alla dina annonser samlade i Nornix.")
        profile_row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        self.profile_spinner = Spinner(text=self.settings.get("profile", "(ingen profil)"),
                                       values=["(ingen profil)"] + sorted(self.settings.get("profiles", {}).keys()),
                                       size_hint_x=0.68, background_normal="", background_color=SURFACE, color=TEXT)
        self.profile_spinner.bind(text=lambda _w, value: self.apply_profile(value))
        save_profile = button("Spara profil", SURFACE, 10)
        save_profile.bind(on_release=lambda *_: self.save_profile_popup())
        profile_row.add_widget(self.profile_spinner)
        profile_row.add_widget(save_profile)
        body.add_widget(profile_row)

        self.query_input = TextInput(
            text="\n".join(k for k, enabled in self.settings.get("titles", {}).items() if enabled),
            hint_text="Jobbtitlar – en per rad eller separerade med komma",
            multiline=True, size_hint_y=None, height=dp(92), font_size=sp(14),
            foreground_color=TEXT, hint_text_color=MUTED, cursor_color=ACCENT,
            background_normal="", background_active="", background_color=SURFACE,
            padding=(dp(12), dp(10)),
        )
        body.add_widget(self.query_input)

        options = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        self.hours_spinner = Spinner(text=str(self.settings.get("hours", "48")) + " timmar",
                                     values=["24 timmar", "48 timmar", "72 timmar", "168 timmar"],
                                     background_normal="", background_color=SURFACE, color=TEXT)
        self.hours_spinner.bind(text=lambda _w, value: self._set("hours", value.split()[0]))
        place = button("📍 " + self._location_label(), SURFACE, 10)
        place.bind(on_release=lambda *_: self.open_locations())
        options.add_widget(self.hours_spinner)
        options.add_widget(place)
        self.location_button = place
        body.add_widget(options)

        toggles = BoxLayout(size_hint_y=None, height=dp(82), spacing=dp(4))
        left = BoxLayout(orientation="vertical", spacing=dp(2))
        right = BoxLayout(orientation="vertical", spacing=dp(2))
        self.general_check = self._check_row("Sök alla jobb", "general", left)
        self.strict_check = self._check_row("Titeln måste matcha", "strict", right)
        self.undated_check = self._check_row("Tillåt okänt datum", "undated", left)
        self.remote_check = self._check_row("Ta med distansjobb", "remote_any", right)
        toggles.add_widget(left)
        toggles.add_widget(right)
        body.add_widget(toggles)

        source_row = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(6))
        source_info = label(f'{len(self._enabled_sources())} källor valda', 11, MUTED, 34)
        self.source_summary = source_info
        source_button = button("Välj källor", SURFACE, 11)
        source_button.bind(on_release=lambda *_: self.show_page("settings"))
        source_row.add_widget(source_info)
        source_row.add_widget(source_button)
        body.add_widget(source_row)

        self.search_button = button("SÖK JOBB", ACCENT, 15)
        self.search_button.size_hint_y = None
        self.search_button.height = dp(48)
        self.search_button.bind(on_release=lambda *_: self.start_search())
        body.add_widget(self.search_button)
        self.search_status = label("Redo när du är det. Dina sökningar och inställningar sparas på mobilen.", 11, MUTED, 44)
        body.add_widget(self.search_status)

        body.add_widget(label("RESULTAT", 11, (0.58, 0.67, 0.84, 1), 26, True))
        filter_settings = normalize_filter_settings(self.settings.get("filters", {}))
        self.settings["filters"] = filter_settings

        filter_row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(5))
        self.result_filter = TextInput(hint_text="Filtrera titel, företag, ort…", multiline=False,
                                       font_size=sp(12), foreground_color=TEXT, hint_text_color=MUTED,
                                       background_normal="", background_active="", background_color=SURFACE,
                                       padding=(dp(8), dp(9)))
        self.result_filter.bind(text=lambda *_: self.refresh_results())
        self.sort_spinner = Spinner(
            text=normalize_sort(self.settings.get("sort", SORT_DEFAULT)),
            values=list(SORT_OPTIONS), size_hint_x=0.40,
            background_normal="", background_color=SURFACE, color=TEXT, font_size=sp(9),
        )
        self.sort_spinner.bind(text=lambda _w, value: self._set_sort_choice(value))
        filter_row.add_widget(self.result_filter)
        filter_row.add_widget(self.sort_spinner)
        body.add_widget(filter_row)

        source_filter_row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(5))
        self.source_filter = Spinner(
            text=filter_settings.get("source", "Alla källor"),
            values=list(SOURCE_OPTIONS) + list(SOURCE_NAMES),
            background_normal="", background_color=SURFACE, color=TEXT, font_size=sp(10),
        )
        self.source_filter.bind(text=lambda _w, value: self._set_result_filter("source", value))
        source_filter_row.add_widget(self.source_filter)
        body.add_widget(source_filter_row)

        quick_filters = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(8))
        fav_group = BoxLayout(size_hint_x=0.5, spacing=dp(3))
        self.fav_only = CheckBox(active=bool(filter_settings.get("favorites")), size_hint_x=None, width=dp(30))
        self.fav_only.bind(active=lambda _w, value: self._set_result_filter("favorites", bool(value)))
        fav_group.add_widget(self.fav_only)
        fav_group.add_widget(label("Följda arbetsgivare", 10, MUTED, 32))
        new_group = BoxLayout(size_hint_x=0.5, spacing=dp(3))
        self.new_only = CheckBox(active=bool(filter_settings.get("new")), size_hint_x=None, width=dp(30))
        self.new_only.bind(active=lambda _w, value: self._set_result_filter("new", bool(value)))
        new_group.add_widget(self.new_only)
        new_group.add_widget(label("Bara nya", 10, MUTED, 32))
        quick_filters.add_widget(fav_group)
        quick_filters.add_widget(new_group)
        body.add_widget(quick_filters)

        self.filter_toggle_button = button("Fler filter ▾", SURFACE, 10)
        self.filter_toggle_button.size_hint_y = None
        self.filter_toggle_button.height = dp(36)
        self.filter_toggle_button.bind(on_release=lambda *_: self._toggle_filter_panel())
        body.add_widget(self.filter_toggle_button)

        self.advanced_filter_panel = BoxLayout(
            orientation="vertical", size_hint_y=None, height=0, opacity=0, disabled=True,
        )
        self.advanced_filter_grid = GridLayout(
            cols=2, spacing=dp(5), padding=(dp(2), dp(3)), size_hint_y=None,
        )
        self.advanced_filter_grid.bind(
            minimum_height=self.advanced_filter_grid.setter("height")
        )
        self.filter_spinners = {}
        for key, options_list in (
            ("dead", DEADLINE_OPTIONS),
            ("emp", EMPLOYMENT_OPTIONS),
            ("hrs", HOURS_OPTIONS),
            ("mt", MATCH_OPTIONS),
            ("wm", WORKPLACE_OPTIONS),
        ):
            spinner = Spinner(
                text=filter_settings.get(key, FILTER_DEFAULTS[key]),
                values=list(options_list), size_hint_y=None, height=dp(40),
                background_normal="", background_color=SURFACE, color=TEXT, font_size=sp(9),
            )
            spinner.bind(text=lambda _w, value, k=key: self._set_result_filter(k, value))
            self.filter_spinners[key] = spinner
            self.advanced_filter_grid.add_widget(spinner)
        reset_filters = button("Återställ filter", SURFACE, 10)
        reset_filters.size_hint_y = None
        reset_filters.height = dp(40)
        reset_filters.bind(on_release=lambda *_: self._reset_result_filters())
        self.advanced_filter_grid.add_widget(reset_filters)
        self.advanced_filter_panel.add_widget(self.advanced_filter_grid)
        body.add_widget(self.advanced_filter_panel)

        self.filter_panel_open = bool(self.settings.get("more_filters", False))
        self._set_filter_panel_open(self.filter_panel_open, persist=False)
        self._update_filter_toggle_label()

        self.results_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8))
        self.results_box.bind(minimum_height=self.results_box.setter("height"))
        body.add_widget(self.results_box)
        self.results_box.add_widget(label("Dina sökresultat visas här.", 12, MUTED, 58))
        self.search_scroll = self.search_page.children[0]
        self.pages = {"search": self.search_page}

    def _set_result_filter(self, key: str, value: Any):
        if getattr(self, "_loading_filter_controls", False):
            return
        current = normalize_filter_settings(self.settings.get("filters", {}))
        current[key] = value
        self.settings["filters"] = normalize_filter_settings(current)
        self._save_settings()
        self._update_filter_toggle_label()
        self.refresh_results()

    def _set_sort_choice(self, value: str):
        if getattr(self, "_loading_filter_controls", False):
            return
        self.settings["sort"] = normalize_sort(value)
        self._save_settings()
        self.refresh_results()

    def _advanced_filter_count(self) -> int:
        filters = normalize_filter_settings(self.settings.get("filters", {}))
        return sum(
            filters[key] != FILTER_DEFAULTS[key]
            for key in ("dead", "emp", "hrs", "mt", "wm")
        )

    def _update_filter_toggle_label(self):
        if not hasattr(self, "filter_toggle_button"):
            return
        count = self._advanced_filter_count()
        suffix = f" ({count})" if count else ""
        self.filter_toggle_button.text = (
            f"Färre filter{suffix} ▴" if self.filter_panel_open
            else f"Fler filter{suffix} ▾"
        )

    def _set_filter_panel_open(self, opened: bool, persist: bool = True):
        self.filter_panel_open = bool(opened)
        if hasattr(self, "advanced_filter_panel"):
            self.advanced_filter_panel.disabled = not self.filter_panel_open
            self.advanced_filter_panel.opacity = 1 if self.filter_panel_open else 0
            self.advanced_filter_panel.height = (
                self.advanced_filter_grid.height if self.filter_panel_open else 0
            )
        if persist:
            self.settings["more_filters"] = self.filter_panel_open
            self._save_settings()
        self._update_filter_toggle_label()

    def _toggle_filter_panel(self):
        self._set_filter_panel_open(not self.filter_panel_open)

    def _sync_result_filter_controls(self):
        if not hasattr(self, "source_filter"):
            return
        self._loading_filter_controls = True
        try:
            filters = normalize_filter_settings(self.settings.get("filters", {}))
            self.settings["filters"] = filters
            self.source_filter.text = filters["source"]
            self.fav_only.active = bool(filters["favorites"])
            self.new_only.active = bool(filters["new"])
            self.sort_spinner.text = normalize_sort(self.settings.get("sort", SORT_DEFAULT))
            for key, spinner in self.filter_spinners.items():
                spinner.text = filters[key]
        finally:
            self._loading_filter_controls = False
        self._update_filter_toggle_label()
        self._set_filter_panel_open(bool(self.settings.get("more_filters", False)), persist=False)

    def _reset_result_filters(self):
        self.settings["filters"] = normalize_filter_settings({})
        self.settings["sort"] = SORT_DEFAULT
        self._sync_result_filter_controls()
        self._save_settings()
        self.refresh_results()

    def _check_row(self, text: str, key: str, parent: BoxLayout):
        row = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(3))
        check = CheckBox(active=bool(self.settings.get(key, False)), size_hint_x=None, width=dp(34))
        check.bind(active=lambda _w, value, k=key: self._set(k, bool(value)))
        row.add_widget(check)
        row.add_widget(label(text, 10, MUTED, 32))
        parent.add_widget(row)
        return check

    def _build_saved_page(self):
        self.saved_page, body = self._page("Sparade jobb", "Annonser du vill kunna återvända till.")
        self.saved_status = label("", 11, MUTED, 28)
        body.add_widget(self.saved_status)
        self.saved_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8))
        self.saved_box.bind(minimum_height=self.saved_box.setter("height"))
        body.add_widget(self.saved_box)
        self.pages["saved"] = self.saved_page

    def _build_tracker_page(self):
        self.tracker_page, body = self._page("Mina ansökningar", "Håll koll på processen från intresse till erbjudande.")
        self.tracker_status = label("", 11, MUTED, 28)
        body.add_widget(self.tracker_status)
        self.tracker_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8))
        self.tracker_box.bind(minimum_height=self.tracker_box.setter("height"))
        body.add_widget(self.tracker_box)
        self.pages["tracker"] = self.tracker_page

    def _build_match_page(self):
        self.match_page, body = self._page("Matchning & arbetsgivare", "Låt Nornix jämföra annonser mot det du faktiskt söker.")
        self.want_input = self._text_area("Önskade kompetenser / ord", self.settings.get("match", {}).get("want", []))
        self.key_input = self._text_area("Extra viktiga ord", self.settings.get("match", {}).get("key", []))
        self.exclude_input = self._text_area("Uteslutna ord", self.settings.get("match", {}).get("excl", []))
        for title, field in (("Önskade ord", self.want_input), ("Viktiga ord (dubbel vikt)", self.key_input), ("Uteslutna ord", self.exclude_input)):
            body.add_widget(label(title, 12, TEXT, 26, True))
            body.add_widget(field)
        body.add_widget(label("Följ arbetsgivare", 12, TEXT, 26, True))
        self.follow_input = self._text_area("Ett arbetsgivarnamn per rad", self.settings.get("follow", []))
        body.add_widget(self.follow_input)
        body.add_widget(label("CV-nyckelordsanalys", 12, TEXT, 28, True))
        body.add_widget(label("Klistra in CV-texten för att jämföra den med dina annonser. Texten sparas inte.", 10, MUTED, 42))
        self.cv_input = self._text_area("Klistra in CV-text här…", "")
        self.cv_input.height = dp(108)
        body.add_widget(self.cv_input)
        suggest = button("Föreslå nyckelord från annonserna", SURFACE, 11)
        suggest.size_hint_y = None
        suggest.height = dp(40)
        suggest.bind(on_release=lambda *_: self.suggest_cv_terms())
        body.add_widget(suggest)
        self.cv_suggestions = label("Förslag visas här efter en sökning.", 10, MUTED, 64)
        body.add_widget(self.cv_suggestions)
        add_suggested = button("Lägg till förslag i önskade ord", SURFACE, 10)
        add_suggested.size_hint_y = None
        add_suggested.height = dp(38)
        add_suggested.bind(on_release=lambda *_: self.add_cv_suggestions())
        body.add_widget(add_suggested)
        save = button("Spara matchning", ACCENT, 13)
        save.size_hint_y = None
        save.height = dp(44)
        save.bind(on_release=lambda *_: self.save_match_settings())
        body.add_widget(save)
        self.match_status = label("", 11, MUTED, 32)
        body.add_widget(self.match_status)
        self.pages["match"] = self.match_page

    def _build_radar_page(self):
        self.radar_page, body = self._page("Marknadsradar", "En överblick över annonserna från din senaste Nornix-sökning.")
        self.radar_status = label("", 11, MUTED, 34)
        body.add_widget(self.radar_status)
        refresh = button("Uppdatera radar", ACCENT, 11)
        refresh.size_hint_y = None
        refresh.height = dp(40)
        refresh.bind(on_release=lambda *_: self.refresh_radar())
        body.add_widget(refresh)
        self.radar_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8))
        self.radar_box.bind(minimum_height=self.radar_box.setter("height"))
        body.add_widget(self.radar_box)
        self.pages["radar"] = self.radar_page

    def _text_area(self, hint: str, values: Any):
        text = "\n".join(str(x) for x in values) if isinstance(values, list) else str(values or "")
        return TextInput(text=text, hint_text=hint, multiline=True, size_hint_y=None, height=dp(76),
                         font_size=sp(12), foreground_color=TEXT, hint_text_color=MUTED,
                         background_normal="", background_active="", background_color=SURFACE,
                         padding=(dp(10), dp(8)))

    def _build_settings_page(self):
        self.settings_page, body = self._page("Inställningar", "Välj sökkällor och lägg till arbetsgivares egna karriärsidor.")
        body.add_widget(label("SÖKKÄLLOR", 11, (0.58, 0.67, 0.84, 1), 28, True))
        self.source_checks = {}
        for source in SOURCE_NAMES:
            row = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(55), spacing=dp(1))
            top = BoxLayout(size_hint_y=None, height=dp(30))
            check = CheckBox(active=bool(self.settings.get("sources2", {}).get(source, False)),
                             size_hint_x=None, width=dp(38))
            check.bind(active=lambda _w, value, s=source: self.set_source(s, value))
            top.add_widget(check)
            top.add_widget(label(source, 12, TEXT, 28, True))
            row.add_widget(top)
            notice = SOURCE_NOTICES.get(source, self._source_info(source))
            row.add_widget(label(notice, 9, MUTED, 26))
            body.add_widget(row)
            self.source_checks[source] = check

        body.add_widget(label("JOOBLE API-NYCKEL", 11, (0.58, 0.67, 0.84, 1), 30, True))
        self.jooble_key_input = TextInput(text=self.settings.get("jooble_key", ""), hint_text="Valfri nyckel från Jooble", password=True,
                                          multiline=False, size_hint_y=None, height=dp(42), font_size=sp(12),
                                          foreground_color=TEXT, background_normal="", background_color=SURFACE)
        body.add_widget(self.jooble_key_input)
        key_save = button("Spara API-nyckel", SURFACE, 10)
        key_save.size_hint_y = None; key_save.height = dp(38)
        key_save.bind(on_release=lambda *_: self._save_jooble_key())
        body.add_widget(key_save)

        body.add_widget(label("EGNA JOBBSIDOR", 11, (0.58, 0.67, 0.84, 1), 30, True))
        self.custom_status = label(self._custom_label(), 10, MUTED, 38)
        body.add_widget(self.custom_status)
        custom_buttons = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(6))
        add_custom = button("＋ Lägg till sida", ACCENT, 11)
        add_custom.bind(on_release=lambda *_: self.add_custom_page())
        custom_buttons.add_widget(add_custom)
        body.add_widget(custom_buttons)

        hide_btn = button("Visa / återställ dolda annonser", SURFACE, 11)
        hide_btn.size_hint_y = None
        hide_btn.height = dp(42)
        hide_btn.bind(on_release=lambda *_: self.show_hidden())
        body.add_widget(hide_btn)
        source_notes = (
            "Källor som använder öppna API:er prioriteras. Webblistor hämtas försiktigt och cachas. "
            "Nornix loggar inte in på jobbsajter. Jobbsafari och LinkedIn hämtas inte automatiskt i mobilversionen."
        )
        body.add_widget(label(source_notes, 10, MUTED, 72))
        self.pages["settings"] = self.settings_page

    def _source_info(self, source: str) -> str:
        if source in {"Arbetsförmedlingen", "JobAd Links"}:
            return "Öppet API – ingen inloggning behövs."
        if source == "Offentliga jobb":
            return "Offentliga arbetsgivare via Arbetsförmedlingens öppna API."
        if source == "Distansjobb":
            return "Publika distansflöden från RemoteOK, Arbeitnow, Jobicy och We Work Remotely."
        if source == "Egna sidor":
            return "Egna publika karriärsidor, RSS och stödda rekryteringssystem."
        if source == "Ledigajobb":
            return "Publik jobblista. Måttlig hämtning och cache används."
        if source in {"Randstad", "Academic Work", "StudentConsulting", "Lernia", "Manpower", "Offentligajobb.se"}:
            return "Publik webblista. Resultat kan vara begränsade eller kräva JavaScript."
        return "Extra källa. Kan vara begränsad eller kräva en nyckel."

    def _custom_label(self):
        pages = self.settings.get("custom", [])
        return f"{len(pages)} egna sidor sparade. Stöd finns för publika ATS-flöden, RSS och JobPosting-data."

    def _enabled_sources(self):
        return [s for s in SOURCE_NAMES if self.settings.get("sources2", {}).get(s, False)]

    def _location_label(self):
        selected = self.settings.get("kommuner", [])
        if not selected:
            return "Hela Sverige"
        if len(selected) == 1:
            return selected[0]
        return f"{len(selected)} kommuner"

    def _set(self, key: str, value: Any):
        self.settings[key] = value
        self._save_settings()

    def _save_settings(self):
        if hasattr(self, "jooble_key_input"):
            self.settings["jooble_key"] = self.jooble_key_input.text.strip()
        self.settings = save_settings(self.settings_path, self.settings)
        if hasattr(self, "source_summary"):
            self.source_summary.text = f'{len(self._enabled_sources())} källor valda'
        if hasattr(self, "location_button"):
            self.location_button.text = "📍 " + self._location_label()

    def _save_jooble_key(self):
        self.settings["jooble_key"] = self.jooble_key_input.text.strip()
        self._save_settings()
        self._notice_popup("Jooble", "Nyckeln sparas i appens privata lokala data på den här enheten.")

    def set_source(self, source: str, enabled: bool):
        sources = dict(self.settings.get("sources2", {}))
        sources[source] = bool(enabled)
        self.settings["sources2"] = sources
        self._save_settings()
        if source == "Jobbsafari" and enabled:
            self._notice_popup("Jobbsafari", SOURCE_NOTICES["Jobbsafari"])
        elif source in {"LinkedIn", "Indeed", "Jooble"} and enabled:
            self._notice_popup(source, SOURCE_NOTICES[source])

    def show_page(self, page: str):
        set_startup_stage("Öppnar vyn: " + str(page))
        if page not in self.pages:
            builder = self.page_builders.get(page)
            if builder is None:
                return
            try:
                builder()
            except Exception:
                self._record_startup_error(traceback.format_exc())
                self._notice_popup("Kunde inte öppna sidan", "Sidan kunde inte laddas. En fellogg har sparats i appens data.")
                return
        self.active_page = page
        self.content.clear_widgets()
        self.content.add_widget(self.pages[page])
        for key, nav in self.nav_buttons.items():
            nav.background_color = ACCENT if key == page else SURFACE
        if page == "saved":
            self.refresh_saved()
        elif page == "tracker":
            self.refresh_tracker()
        elif page == "settings":
            self.custom_status.text = self._custom_label()
        elif page == "match":
            cfg = self.settings.get("match", {})
            self.match_status.text = f'{len(cfg.get("want", []))} önskade · {len(cfg.get("key", []))} viktiga · {len(cfg.get("excl", []))} uteslutna ord'
        elif page == "radar":
            self.refresh_radar()
        elif page == "search":
            self.refresh_results()

    def start_search(self):
        if self.searching:
            self.cancel_event.set()
            self.search_status.text = "Avbryter efter pågående källanrop…"
            return
        queries = parse_search_queries(self.query_input.text)
        if self.settings.get("general"):
            queries = [""]
        if not queries:
            queries = [""]
        sources = self._enabled_sources()
        if not sources:
            self.search_status.text = "Välj minst en sökkälla under Mer → Inställningar."
            return
        self.settings["titles"] = {q: True for q in queries if q}
        self._save_settings()
        self.searching = True
        self.cancel_event.clear()
        self.search_button.text = "AVBRYT SÖKNING"
        self.search_button.background_color = WARN
        self.search_status.text = f"Söker {len(queries)} sökord på {len(sources)} källor…"
        self.results_box.clear_widgets()
        self.results_box.add_widget(label("Hämtar annonser. Källor med långsamma svar kan ta lite längre tid.", 12, MUTED, 54))
        snapshot = dict(self.settings)
        threading.Thread(target=self._search_worker, args=(queries, sources, snapshot), daemon=True).start()

    def _search_worker(self, queries, sources, settings):
        try:
            # Load the HTML/API adapters only when the user actually searches.
            # This keeps third-party parsers off the critical startup path.
            from nornix_mobile.sources import search_source
        except Exception as exc:
            detail = traceback.format_exc()
            self._record_startup_error(detail)
            message = f"Källmodulen kunde inte laddas: {exc.__class__.__name__}: {exc}"
            Clock.schedule_once(lambda _dt, msg=message: self._finish_search([], [msg], 0, 0), 0)
            return
        jobs, errors = [], []
        tasks = [(source, query) for source in sources for query in queries]
        total = len(tasks)
        done = 0
        # A small worker pool avoids hammering any one host with many parallel
        # requests while still allowing several different sources to respond.
        with ThreadPoolExecutor(max_workers=4) as pool:
            future_map = {
                pool.submit(search_source, source, query, settings): (source, query)
                for source, query in tasks if source not in {"Jobbsafari", "LinkedIn", "Indeed"}
            }
            skipped = [source for source, query in tasks if source in {"Jobbsafari", "LinkedIn", "Indeed"}]
            for source in sorted(set(skipped)):
                if source in settings.get("sources2", {}) and settings["sources2"].get(source):
                    errors.append(f"{source}: {SOURCE_NOTICES[source]}")
            for future in as_completed(future_map):
                if self.cancel_event.is_set():
                    break
                source, query = future_map[future]
                try:
                    for item in future.result():
                        item["query"] = query
                        jobs.append(item)
                except Exception as exc:
                    errors.append(f"{source}: {str(exc)[:180]}")
                done += 1
                Clock.schedule_once(lambda _dt, d=done, n=total, s=source:
                                    self._set_search_progress(d, n, s), 0)
        if self.cancel_event.is_set():
            errors.append("Sökningen avbröts. Resultat som redan hämtats visas.")
        # Keep desktop Nornix source priority before removing duplicate ads.
        priority = {name: index for index, name in enumerate(SOURCE_NAMES)}
        jobs.sort(key=lambda item: priority.get(item.get("source"), len(priority)))
        unique, seen = [], set()
        for item in jobs:
            key = dedupe_key(item)
            if key in seen:
                continue
            seen.add(key)
            unique.append(item)
        cutoff = datetime.now().astimezone() - timedelta(hours=int(settings.get("hours", 48)))
        filtered = []
        for item in unique:
            if settings.get("strict") and not settings.get("general"):
                query = item.get("query") or ""
                # Search API already narrows results. Keep non-API results when
                # at least one query token appears in title/tags/snippet.
                if query:
                    stems = {
                        "rekryterare": "rekryter",
                        "hr generalist": "hr generalist",
                        "hr administratör": "hr administratör",
                        "hr koordinator": "hr koordinator",
                    }
                    needle = stems.get(norm(query), norm(query))
                    hay = norm(" ".join((str(item.get("title") or ""), str(item.get("tags") or ""))))
                    if needle and needle not in hay:
                        continue
            if not matches_selected_location(item, settings.get("kommuner", [])):
                if not (settings.get("remote_any") and work_mode(item) == "Distans"):
                    continue
            published = parse_when(item.get("date"))
            if not published and not settings.get("undated"):
                continue
            if published and published < cutoff.replace(tzinfo=None):
                # HTML lists often publish day-only dates; compare calendar day.
                if not item.get("date_only") or published.date() < cutoff.date():
                    continue
            item["wm"] = work_mode(item)
            score, excluded = match_score(item, settings.get("match", {}))
            item["match"] = {"pct": score, "excl": excluded}
            company = norm(item.get("company"))
            item["fav"] = bool(company and any(norm(x) and norm(x) in company for x in settings.get("follow", [])))
            url = item.get("url") or dedupe_key(item)
            previously_seen = url in self.seen
            item["new"] = bool(self.seen) and not previously_seen
            self.seen[url] = datetime.now().astimezone().isoformat(timespec="seconds")
            filtered.append(item)
        filtered.sort(key=lambda j: parse_when(j.get("date")) or datetime.min, reverse=True)
        self.jobs = filtered
        self.state["seen"] = dict(list(self.seen.items())[-6000:])
        self._save_state()
        Clock.schedule_once(lambda _dt, data=filtered, errs=errors, done=done, total=total:
                            self._finish_search(data, errs, done, total), 0)

    def _set_search_progress(self, done, total, source):
        if self.searching:
            self.search_status.text = f"Hämtar annonser… {done}/{total} sökningar klara (senast: {source})."

    def _finish_search(self, jobs, errors, done, total):
        self.searching = False
        self.search_button.text = "SÖK JOBB"
        self.search_button.background_color = ACCENT
        self.search_status.text = f"{len(jobs)} unika annonser hittades från {len({x.get('source') for x in jobs})} källor."
        if errors:
            self.search_status.text += f" {len(errors)} källvarningar. Se detaljer."
            self._notice_popup("Källstatus", "\n\n".join(errors[:10]))
        self.refresh_results()

    def refresh_results(self):
        if not hasattr(self, "results_box"):
            return
        self.results_box.clear_widgets()
        visible, info = filter_and_sort_jobs(
            self.jobs,
            self.settings.get("filters", {}),
            query=self.result_filter.text if hasattr(self, "result_filter") else "",
            hidden_urls=self.hidden,
            hide_excluded=bool(self.settings.get("match", {}).get("hide_excl", True)),
            sort_by=self.sort_spinner.text if hasattr(self, "sort_spinner") else SORT_DEFAULT,
        )
        self.filtered_jobs = visible
        summary = f"{len(visible)} av {len(self.jobs)} annonser visas"
        if info.get("missing_details"):
            summary += f" · {info['missing_details']} kunde inte bedömas på grund av saknade uppgifter"
        self.results_box.add_widget(label(summary, 10, MUTED, 32))
        if not visible:
            self.results_box.add_widget(label(
                "Inga annonser matchar filtren. Prova att lätta på något filter eller välj Återställ filter.",
                12, MUTED, 70
            ))
        for job in visible:
            self.results_box.add_widget(self._job_card(job, "search"))

    def _job_card(self, job: dict[str, Any], context: str):
        card = card_box(174)
        card.add_widget(label(job.get("title") or "Jobbannons", 14, TEXT, 34, True))
        meta = " · ".join(x for x in (job.get("company"), job.get("place"), job.get("date") or "Datum okänt") if x)
        card.add_widget(label(meta, 9, MUTED, 26))
        chips = [job.get("source") or "Okänd källa"]
        if job.get("new"): chips.append("NY")
        if job.get("public"): chips.append("Offentlig")
        if job.get("wm"): chips.append(job["wm"])
        if job.get("fav"): chips.append("★ Följer")
        match = (job.get("match") or {}).get("pct")
        if match is not None: chips.append(f"Match {match}%")
        if (job.get("match") or {}).get("excl"): chips.append("Uteslutet ord")
        card.add_widget(label("  ·  ".join(chips), 9, (0.63, 0.75, 0.95, 1), 23))
        card.add_widget(label((job.get("snippet") or "Öppna annonsen för mer information.")[:180], 9, MUTED, 30))
        actions = BoxLayout(size_hint_y=None, height=dp(34), spacing=dp(5))
        save = button("Sparad" if any(dedupe_key(x) == dedupe_key(job) for x in self.saved_jobs) else "Spara", SURFACE, 9)
        save.bind(on_release=lambda *_: self.toggle_saved(job))
        details = button("Läs mer", ACCENT, 10)
        details.bind(on_release=lambda *_: self.show_details(job))
        follow = button("★" if job.get("fav") else "☆", SURFACE, 12)
        follow.bind(on_release=lambda *_: self.toggle_follow(job.get("company") or ""))
        hide = button("Dölj", SURFACE, 9)
        hide.bind(on_release=lambda *_: self.hide_job(job))
        actions.add_widget(save); actions.add_widget(details); actions.add_widget(follow); actions.add_widget(hide)
        card.add_widget(actions)
        return card

    def show_details(self, job):
        body = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(7))
        body.add_widget(label(job.get("title") or "Jobbannons", 17, TEXT, 48, True))
        body.add_widget(label(" · ".join(x for x in (job.get("company"), job.get("place"), job.get("source")) if x), 10, MUTED, 40))
        details = job.get("det") or {}
        facts = []
        for title, key in (("Publicerad", "date"), ("Sista ansökningsdag", "deadline"),
                           ("Anställningsform", "emp"), ("Anställningstid", "duration"),
                           ("Omfattning", "hours"), ("Lön", "salary"), ("Yrke", "occupation")):
            value = job.get(key) if key == "date" else details.get(key)
            if value:
                facts.append(f"{title}: {value}")
        scope = details.get("scope")
        if isinstance(scope, (list, tuple)) and len(scope) >= 2 and any(value is not None for value in scope[:2]):
            low = scope[0] if scope[0] is not None else "?"
            high = scope[1] if scope[1] is not None else "?"
            facts.append(f"Tjänstgöringsgrad: {low}–{high} %")
        if details.get("source_credit"):
            facts.append(f"Källhänvisning: {details['source_credit']}")
        if facts:
            body.add_widget(label("\n".join(facts), 10, MUTED, min(150, 22 * len(facts))))
        full_text = details.get("description") or job.get("snippet") or "Originalannonsen innehåller mer information."
        scroll = ScrollView(do_scroll_x=False)
        text = Label(text=str(full_text), color=TEXT, font_size=sp(12), size_hint_y=None,
                     halign="left", valign="top")
        text.bind(width=lambda widget, value: setattr(widget, "text_size", (value, None)))
        text.bind(texture_size=lambda widget, value: setattr(widget, "height", value[1] + dp(18)))
        scroll.add_widget(text)
        body.add_widget(scroll)
        popup = Popup(title="Annonsdetaljer", content=body, size_hint=(0.94, 0.9))
        buttons = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(5))
        track = button("Följ ansökan", SURFACE, 10)
        track.bind(on_release=lambda *_: self.add_tracker(job, popup))
        save = button("Spara", SURFACE, 10)
        save.bind(on_release=lambda *_: self.toggle_saved(job))
        open_ad = button("Öppna annons", ACCENT, 10)
        open_ad.bind(on_release=lambda *_: self.open_job(job.get("url") or ""))
        buttons.add_widget(track); buttons.add_widget(save)
        apply_url = details.get("apply_url")
        if apply_url:
            apply_button = button("Ansök", GREEN, 10)
            apply_button.bind(on_release=lambda *_: self.open_job(apply_url))
            buttons.add_widget(apply_button)
        buttons.add_widget(open_ad)
        body.add_widget(buttons)
        popup.open()

    def toggle_saved(self, job):
        key = dedupe_key(job)
        existing = next((x for x in self.saved_jobs if dedupe_key(x) == key), None)
        if existing:
            self.saved_jobs = [x for x in self.saved_jobs if dedupe_key(x) != key]
            message = "Annonsen togs bort från sparade."
        else:
            self.saved_jobs.append(dict(job))
            message = "Annonsen sparades."
        save_saved_jobs(self.saved_path, self.saved_jobs)
        if hasattr(self, "search_status") and self.active_page == "search":
            self.search_status.text = message
        self.refresh_results()
        if self.active_page == "saved":
            self.refresh_saved()

    def refresh_saved(self):
        self.saved_box.clear_widgets()
        self.saved_status.text = f"{len(self.saved_jobs)} sparade annonser."
        if not self.saved_jobs:
            self.saved_box.add_widget(label("Inga sparade annonser ännu. Tryck på Spara på en annons.", 12, MUTED, 60))
        for job in reversed(self.saved_jobs):
            self.saved_box.add_widget(self._job_card(job, "saved"))

    def add_tracker(self, job, popup=None):
        key = job.get("url") or job.get("id") or f"{job.get('title')}|{job.get('company')}"
        if not any(x.get("id") == key for x in self.tracker):
            entry = create_tracker_entry(job)
            entry["id"] = key
            self.tracker.append(entry)
            self._save_tracker()
        if popup:
            popup.dismiss()
        self.show_page("tracker")

    def refresh_tracker(self):
        self.tracker_box.clear_widgets()
        self.tracker_status.text = f"{len(self.tracker)} registrerade ansökningar."
        if not self.tracker:
            self.tracker_box.add_widget(label("Lägg till en annons från dess detaljvy för att följa ansökan.", 12, MUTED, 60))
        for entry in reversed(self.tracker):
            card = card_box(114)
            card.add_widget(label(entry.get("title"), 13, TEXT, 30, True))
            card.add_widget(label(" · ".join(x for x in (entry.get("company"), entry.get("place"), entry.get("status")) if x), 10, MUTED, 24))
            row = BoxLayout(size_hint_y=None, height=dp(34), spacing=dp(5))
            change = button("Ändra status / anteckning", ACCENT, 10)
            change.bind(on_release=lambda *_ , item=entry: self.edit_tracker(item))
            row.add_widget(change)
            if entry.get("url"):
                open_b = button("Öppna", SURFACE, 10)
                open_b.bind(on_release=lambda *_ , url=entry["url"]: self.open_job(url))
                row.add_widget(open_b)
            card.add_widget(row)
            self.tracker_box.add_widget(card)

    def edit_tracker(self, entry):
        body = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        status = Spinner(text=entry.get("status", "Intressant"), values=TRACKING_STAGES,
                         size_hint_y=None, height=dp(44), background_normal="", background_color=SURFACE, color=TEXT)
        notes = TextInput(text=entry.get("notes", ""), hint_text="Anteckningar", multiline=True,
                          font_size=sp(13), foreground_color=TEXT, background_normal="",
                          background_color=SURFACE, size_hint_y=None, height=dp(110))
        body.add_widget(label(entry.get("title"), 14, TEXT, 44, True))
        body.add_widget(status); body.add_widget(notes)
        popup = Popup(title="Ansökan", content=body, size_hint=(0.92, 0.62))
        save = button("Spara", ACCENT, 13)
        save.size_hint_y = None; save.height = dp(42)
        def commit(*_):
            if status.text != entry.get("status"):
                entry["status"] = status.text
                entry.setdefault("log", []).append([date.today().isoformat(), status.text])
                if status.text == "Ansökt" and not entry.get("applied"):
                    entry["applied"] = date.today().isoformat()
            entry["notes"] = notes.text
            self._save_tracker(); popup.dismiss(); self.refresh_tracker()
        save.bind(on_release=commit)
        body.add_widget(save)
        popup.open()

    def _save_tracker(self):
        save_json_document(self.tracker_path, self.tracker)

    def toggle_follow(self, company):
        company = str(company or "").strip()
        if not company:
            return
        follow = list(self.settings.get("follow", []))
        current = next((x for x in follow if norm(x) == norm(company)), None)
        if current:
            follow.remove(current)
        else:
            follow.append(company)
        self.settings["follow"] = follow
        self._save_settings()
        for item in self.jobs:
            item["fav"] = any(norm(x) in norm(item.get("company")) for x in follow if norm(x))
        self.refresh_results()

    def hide_job(self, job):
        url = job.get("url")
        if url:
            self.hidden.add(url)
            self.state["hidden"] = sorted(self.hidden)
            self._save_state()
            self.refresh_results()
            self.search_status.text = "Annonsen döljs. Du kan återställa den under Mer."

    def show_hidden(self):
        hidden = sorted(self.hidden)
        body = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(6))
        body.add_widget(label(f"{len(hidden)} dolda annonser", 15, TEXT, 32, True))
        content, scroll = make_scroll()
        for url in hidden:
            row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
            row.add_widget(label(url[:48], 9, MUTED, 38))
            restore = button("Återställ", ACCENT, 9)
            restore.bind(on_release=lambda _b, link=url: self.restore_hidden(link))
            row.add_widget(restore)
            content.add_widget(row)
        if not hidden:
            content.add_widget(label("Inga dolda annonser.", 12, MUTED, 50))
        body.add_widget(scroll)
        popup = Popup(title="Dolda annonser", content=body, size_hint=(0.94, 0.85))
        self.hidden_popup = popup
        popup.open()

    def restore_hidden(self, url):
        self.hidden.discard(url)
        self.state["hidden"] = sorted(self.hidden)
        self._save_state()
        self.show_hidden_refresh()

    def show_hidden_refresh(self):
        if hasattr(self, "hidden_popup"):
            self.hidden_popup.dismiss()
        self.show_hidden()

    def suggest_cv_terms(self):
        if not self.jobs:
            self.cv_suggestions.text = "Gör först en sökning så att Nornix har annonser att jämföra med."
            return
        cv = norm(self.cv_input.text)
        stop = {
            "och", "eller", "som", "med", "för", "att", "den", "det", "har", "kan", "till",
            "the", "and", "for", "with", "you", "your", "from", "that", "this", "will",
            "jobb", "jobba", "arbete", "arbetet", "erfarenhet", "erfarenheter", "ansökan",
            "rollen", "roll", "tjänst", "företag", "arbetsgivare", "vi", "oss", "din", "dina",
            "vara", "inom", "samt", "genom", "alla", "nya", "mer",
        }
        frequencies = Counter()
        for job in self.jobs:
            detail = (job.get("det") or {}).get("description") or ""
            text = " ".join(str(job.get(key) or "") for key in ("title", "tags", "snippet")) + " " + str(detail)
            words = {norm(word) for word in re.findall(r"[\wåäöÅÄÖ-]{3,}", text, re.I)}
            for word in words:
                if word not in stop and word not in cv and len(word) >= 3:
                    frequencies[word] += 1
        self.cv_suggested_terms = [word for word, count in frequencies.most_common(12) if count >= 2]
        if self.cv_suggested_terms:
            self.cv_suggestions.text = "Återkommande annonsord som inte hittades i CV-texten:\n" + " · ".join(self.cv_suggested_terms)
        else:
            self.cv_suggestions.text = "Inga tydliga återkommande nyckelord saknas i den inklistrade CV-texten."

    def add_cv_suggestions(self):
        suggestions = getattr(self, "cv_suggested_terms", [])
        if not suggestions:
            self.cv_suggestions.text = "Det finns inga förslag att lägga till ännu."
            return
        current = self._split_lines(self.want_input.text)
        self.want_input.text = "\n".join(dict.fromkeys(current + suggestions))
        self.cv_suggestions.text = "Förslagen har lagts till. Spara matchningen för att använda dem."

    def refresh_radar(self):
        self.radar_box.clear_widgets()
        total = len(self.jobs)
        sources = Counter(job.get("source") or "Okänd källa" for job in self.jobs)
        employers = Counter(job.get("company") or "Okänd arbetsgivare" for job in self.jobs)
        titles = Counter(job.get("title") or "Okänd titel" for job in self.jobs)
        places = Counter(job.get("place") or "Ort ej angiven" for job in self.jobs)
        remote = sum(1 for job in self.jobs if job.get("wm") == "Distans")
        hybrid = sum(1 for job in self.jobs if job.get("wm") == "Hybrid")
        public = sum(1 for job in self.jobs if job.get("public"))
        self.radar_status.text = f"{total} annonser i senaste sökningen · {len(sources)} källor"
        if not total:
            self.radar_box.add_widget(label("Ingen sökdata ännu. Kör en sökning för att fylla Marknadsradarn.", 12, MUTED, 64))
            return
        summary = card_box(108)
        summary.add_widget(label("ÖVERBLICK", 10, MUTED, 22, True))
        summary.add_widget(label(f"{total} annonser  ·  {public} offentliga", 15, TEXT, 30, True))
        summary.add_widget(label(f"{remote} distans  ·  {hybrid} hybrid  ·  {len(self.tracker)} följda ansökningar", 10, MUTED, 25))
        self.radar_box.add_widget(summary)
        for heading, counts in (("Vanligaste arbetsgivarna", employers), ("Vanligaste jobbtitlarna", titles),
                                ("Vanligaste orterna", places), ("Källfördelning", sources)):
            panel = card_box(38 + min(6, len(counts)) * 27)
            panel.add_widget(label(heading, 12, TEXT, 28, True))
            for name, count in counts.most_common(6):
                panel.add_widget(label(f"{count:>3}  ·  {name}", 10, MUTED, 24))
            self.radar_box.add_widget(panel)

    def save_match_settings(self):
        match = {
            "want": self._split_lines(self.want_input.text),
            "key": self._split_lines(self.key_input.text),
            "excl": self._split_lines(self.exclude_input.text),
            "hide_excl": True,
        }
        self.settings["match"] = match
        self.settings["follow"] = self._split_lines(self.follow_input.text)
        self._save_settings()
        for job in self.jobs:
            score, excluded = match_score(job, match)
            job["match"] = {"pct": score, "excl": excluded}
            job["fav"] = any(norm(x) in norm(job.get("company")) for x in self.settings["follow"] if norm(x))
        self.match_status.text = f'{len(match["want"])} önskade · {len(match["key"])} viktiga · {len(match["excl"])} uteslutna ord · {len(self.settings["follow"])} följda arbetsgivare'
        self.refresh_results()

    def _split_lines(self, value):
        return list(dict.fromkeys(x.strip() for line in str(value or "").replace(";", "\n").replace(",", "\n").splitlines() for x in [line] if x.strip()))

    def save_profile_popup(self):
        field = TextInput(hint_text="Profilnamn", multiline=False, size_hint_y=None, height=dp(44))
        body = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        body.add_widget(label("Spara aktuella sökval som en profil", 13, TEXT, 36))
        body.add_widget(field)
        popup = Popup(title="Ny sökprofil", content=body, size_hint=(0.88, 0.35))
        save = button("Spara profil", ACCENT, 12); save.size_hint_y = None; save.height = dp(42)
        def commit(*_):
            name = field.text.strip()[:40]
            if not name:
                return
            profiles = dict(self.settings.get("profiles", {}))
            profiles[name] = self.profile_data()
            self.settings["profiles"] = profiles
            self.settings["profile"] = name
            self._save_settings()
            self.profile_spinner.values = ["(ingen profil)"] + sorted(profiles)
            self.profile_spinner.text = name
            popup.dismiss()
        save.bind(on_release=commit); body.add_widget(save); popup.open()

    def profile_data(self):
        queries = parse_search_queries(self.query_input.text) if hasattr(self, "query_input") else []
        settings = dict(self.settings)
        settings["titles"] = {title: True for title in queries}
        settings["hours"] = self.hours_spinner.text.split()[0] if hasattr(self, "hours_spinner") else settings.get("hours", "48")
        settings["sources2"] = {name: bool(check.active) for name, check in getattr(self, "source_checks", {}).items()} or settings.get("sources2", {})
        settings["general"] = bool(self.general_check.active) if hasattr(self, "general_check") else settings.get("general", False)
        settings["strict"] = bool(self.strict_check.active) if hasattr(self, "strict_check") else settings.get("strict", True)
        settings["undated"] = bool(self.undated_check.active) if hasattr(self, "undated_check") else settings.get("undated", True)
        settings["remote_any"] = bool(self.remote_check.active) if hasattr(self, "remote_check") else settings.get("remote_any", False)
        settings["filters"] = normalize_filter_settings(settings.get("filters", {}))
        settings["sort"] = normalize_sort(settings.get("sort", SORT_DEFAULT))
        keys = ("titles", "sources2", "hours", "general", "strict", "undated", "remote_any",
                "kommuner", "match", "follow", "filters", "sort", "more_filters")
        return {key: settings.get(key) for key in keys}

    def apply_profile(self, name):
        if name == "(ingen profil)" or not hasattr(self, "query_input"):
            return
        profile = self.settings.get("profiles", {}).get(name)
        if not isinstance(profile, dict):
            return
        self.settings.update(profile)
        self.settings["profile"] = name
        self.settings["filters"] = normalize_filter_settings(self.settings.get("filters", {}))
        self.settings["sort"] = normalize_sort(self.settings.get("sort", SORT_DEFAULT))
        self._save_settings()
        self._sync_result_filter_controls()
        self.query_input.text = "\n".join(k for k, v in self.settings.get("titles", {}).items() if v)
        self.hours_spinner.text = str(self.settings.get("hours", "48")) + " timmar"
        self.general_check.active = bool(self.settings.get("general"))
        self.strict_check.active = bool(self.settings.get("strict", True))
        self.undated_check.active = bool(self.settings.get("undated", True))
        self.remote_check.active = bool(self.settings.get("remote_any"))
        for source, check in getattr(self, "source_checks", {}).items():
            check.active = bool(self.settings.get("sources2", {}).get(source, False))
        self.source_summary.text = f'{len(self._enabled_sources())} källor valda'
        self.location_button.text = "📍 " + self._location_label()
        self.match_status.text = f"Profilen {name} är inläst."
        self.refresh_results()

    def add_custom_page(self):
        name = TextInput(hint_text="Arbetsgivare / namn", multiline=False, size_hint_y=None, height=dp(42))
        url = TextInput(hint_text="https://karriar.example.se/jobs", multiline=False, size_hint_y=None, height=dp(42))
        body = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        body.add_widget(label("Lägg till en publik karriärsida eller ett ATS-flöde", 12, TEXT, 38))
        body.add_widget(name); body.add_widget(url)
        popup = Popup(title="Egen jobbsida", content=body, size_hint=(0.92, 0.42))
        save = button("Lägg till", ACCENT, 12); save.size_hint_y = None; save.height = dp(42)
        def commit(*_):
            title, link = name.text.strip(), url.text.strip()
            parsed = urlparse(link)
            if not title or parsed.scheme not in {"http", "https"} or not parsed.netloc:
                return
            pages = list(self.settings.get("custom", []))
            if not any(x.get("url") == link for x in pages if isinstance(x, dict)):
                pages.append({"name": title, "url": link})
            self.settings["custom"] = pages
            self.settings.setdefault("sources2", {})["Egna sidor"] = True
            self._save_settings()
            self.custom_status.text = self._custom_label()
            self.source_checks["Egna sidor"].active = True
            popup.dismiss()
        save.bind(on_release=commit); body.add_widget(save); popup.open()

    def open_locations(self):
        body = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(6))
        body.add_widget(label("Välj län och kommuner", 16, TEXT, 36, True))
        selected = set(self.settings.get("kommuner", []))
        county_spinner = Spinner(text=COUNTY_NAMES[0], values=COUNTY_NAMES, size_hint_y=None, height=dp(42),
                                 background_normal="", background_color=SURFACE, color=TEXT)
        body.add_widget(county_spinner)
        content, scroll = make_scroll()
        def rebuild(*_):
            content.clear_widgets()
            cities = COUNTIES[county_spinner.text][1].split(",")
            all_row = BoxLayout(size_hint_y=None, height=dp(38))
            all_button = button("Välj hela länet", SURFACE, 10)
            all_button.bind(on_release=lambda *_: (selected.update(cities), rebuild()))
            all_row.add_widget(all_button)
            content.add_widget(all_row)
            for city in cities:
                row = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(6))
                cb = CheckBox(active=city in selected, size_hint_x=None, width=dp(36))
                cb.bind(active=lambda _w, value, c=city: selected.add(c) if value else selected.discard(c))
                row.add_widget(cb); row.add_widget(label(city, 11, TEXT, 34))
                content.add_widget(row)
        county_spinner.bind(text=rebuild)
        rebuild()
        body.add_widget(scroll)
        buttons = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        clear = button("Hela Sverige", SURFACE, 10)
        clear.bind(on_release=lambda *_: (selected.clear(), rebuild()))
        done = button("Klar", ACCENT, 11)
        buttons.add_widget(clear); buttons.add_widget(done); body.add_widget(buttons)
        popup = Popup(title="Geografiskt område", content=body, size_hint=(0.94, 0.9))
        def commit(*_):
            self.settings["kommuner"] = sorted(selected)
            self._save_settings()
            popup.dismiss()
        done.bind(on_release=commit)
        popup.open()

    def _notice_popup(self, title, message):
        body = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        body.add_widget(label(message, 11, TEXT, 150))
        close = button("Stäng", ACCENT, 12); close.size_hint_y = None; close.height = dp(42)
        popup = Popup(title=title, content=body, size_hint=(0.9, 0.5))
        close.bind(on_release=lambda *_: popup.dismiss())
        body.add_widget(close); popup.open()

    def _save_state(self):
        self.state["hidden"] = sorted(self.hidden)
        save_json_document(self.state_path, self.state)

    def open_job(self, url):
        parsed = urlparse(str(url or ""))
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return
        try:
            if platform == "android":
                from jnius import autoclass
                Intent = autoclass("android.content.Intent")
                Uri = autoclass("android.net.Uri")
                Activity = autoclass("org.kivy.android.PythonActivity")
                intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
                Activity.mActivity.startActivity(intent)
            else:
                webbrowser.open(url)
        except Exception as exc:
            self._notice_popup("Kunde inte öppna länken", str(exc)[:160])

    def on_stop(self):
        save_saved_jobs(self.saved_path, self.saved_jobs)
        self._save_tracker()
        self._save_state()
        mark_clean_shutdown()


if __name__ == "__main__":
    NornixApp().run()
