"""Nornix Android proof of concept.

This is a separate Kivy UI. It deliberately does not import the desktop Tkinter UI.
"""

from __future__ import annotations

import os
import threading
import webbrowser
from typing import Any

from kivy.app import App
from kivy.clock import Clock
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.utils import platform

from nornix_mobile.api import parse_search_queries, search_jobs
from nornix_mobile.models import normalize_job_record, create_tracker_entry, normalize_tracker_entry, TRACKING_STAGES
from nornix_mobile.settings import load_settings, save_settings
from nornix_mobile.storage import job_key, load_saved_jobs, save_saved_jobs, load_json_document, save_json_document
from kivy.uix.popup import Popup
from kivy.uix.spinner import Spinner


APP_VERSION = "0.3.0"
BG = (0.055, 0.067, 0.09, 1)
SURFACE = (0.085, 0.105, 0.15, 1)
CARD = (0.105, 0.13, 0.18, 1)
ACCENT = (0.16, 0.38, 0.88, 1)
TEXT = (0.94, 0.96, 1, 1)
MUTED = (0.66, 0.71, 0.80, 1)


def _left_label(text: str, font_size: float = 14, color: tuple = TEXT, height: float = 34) -> Label:
    label = Label(
        text=text,
        color=color,
        font_size=sp(font_size),
        halign="left",
        valign="middle",
        size_hint_y=None,
        height=dp(height),
    )
    label.bind(size=lambda instance, size: setattr(instance, "text_size", (instance.width, None)))
    return label


def _button(text: str, background: tuple, font_size: int = 14) -> Button:
    return Button(
        text=text,
        font_size=sp(font_size),
        color=TEXT,
        background_normal="",
        background_down="",
        background_color=background,
        border=(0, 0, 0, 0),
    )


class NornixApp(App):
    title = "Nornix"

    def build(self) -> BoxLayout:
        self.saved_path = os.path.join(self.user_data_dir, "saved_jobs.json")
        self.settings_path = os.path.join(self.user_data_dir, "settings.json")
        self.settings = load_settings(self.settings_path)
        self.search_hours = str(self.settings.get("hours", "48"))
        self.saved_jobs = [
            normalized for item in load_saved_jobs(self.saved_path)
            if (normalized := normalize_job_record(item)) is not None
        ]
        self.tracker_path = os.path.join(self.user_data_dir, "tracker.json")
        raw_tracker = load_json_document(self.tracker_path, [])
        self.tracker = [
            entry for item in (raw_tracker if isinstance(raw_tracker, list) else [])
            if (entry := normalize_tracker_entry(item)) is not None
        ]
        self.active_page = "search"

        root = BoxLayout(
            orientation="vertical",
            padding=(dp(16), dp(14), dp(16), dp(12)),
            spacing=dp(10),
        )
        with root.canvas.before:
            Color(*BG)
            self._root_background = RoundedRectangle(pos=root.pos, size=root.size, radius=[0])
        root.bind(
            pos=lambda widget, value: setattr(self._root_background, "pos", value),
            size=lambda widget, value: setattr(self._root_background, "size", value),
        )

        header = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        header.add_widget(Label(
            text="NORNIX",
            color=TEXT,
            font_size=sp(23),
            bold=True,
            halign="left",
            valign="middle",
        ))
        header.add_widget(Label(
            text="v" + APP_VERSION,
            color=MUTED,
            font_size=sp(10),
            size_hint_x=None,
            width=dp(116),
            halign="right",
            valign="middle",
        ))
        root.add_widget(header)

        nav = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        self.search_nav = _button("Sök jobb", ACCENT)
        self.saved_nav = _button("Sparade", SURFACE)
        self.tracker_nav = _button("Ansökningar", SURFACE)
        self.tracker_nav.bind(on_release=lambda *_: self.show_page("tracker"))
        self.search_nav.bind(on_release=lambda *_: self.show_page("search"))
        self.saved_nav.bind(on_release=lambda *_: self.show_page("saved"))
        nav.add_widget(self.search_nav)
        nav.add_widget(self.saved_nav)
        nav.add_widget(self.tracker_nav)
        root.add_widget(nav)

        self.content = BoxLayout(orientation="vertical")
        self.search_view = self._build_search_view()
        self.saved_view = self._build_saved_view()
        self.tracker_view = self._build_tracker_view()
        root.add_widget(self.content)

        self.show_page("search")
        return root

    def _build_search_view(self) -> BoxLayout:
        view = BoxLayout(orientation="vertical", spacing=dp(8))
        view.add_widget(_left_label("Hitta jobb", 21, TEXT, 34))
        view.add_widget(_left_label(
            "Sök bland aktuella annonser från Arbetsförmedlingens öppna JobTech-API.",
            12, MUTED, 42,
        ))

        search_row = BoxLayout(size_hint_y=None, height=dp(76), spacing=dp(8))
        saved_titles = self.settings.get("titles", {})
        initial_query = "\n".join(title for title, enabled in saved_titles.items() if enabled)
        self.query_input = TextInput(
            text=initial_query,
            hint_text="En jobbtitel per rad, eller flera separerade med komma",
            multiline=True,
            font_size=sp(14),
            foreground_color=TEXT,
            hint_text_color=MUTED,
            cursor_color=ACCENT,
            background_normal="",
            background_active="",
            background_color=SURFACE,
            padding=(dp(12), dp(12)),
        )
        self.search_button = _button("Sök", ACCENT, 14)
        self.search_button.size_hint_x = None
        self.search_button.width = dp(82)
        self.search_button.bind(on_release=lambda *_: self.start_search())
        search_row.add_widget(self.query_input)
        search_row.add_widget(self.search_button)
        view.add_widget(search_row)

        period_row = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(6))
        period_row.add_widget(_left_label("Publicerad senaste:", 11, MUTED, 32))
        self.period_buttons: dict[str, Button] = {}
        for hours, label in (("24", "24 h"), ("48", "48 h"), ("72", "72 h"), ("168", "7 d")):
            period_button = _button(label, ACCENT if hours == self.search_hours else SURFACE, 11)
            period_button.bind(on_release=lambda _button, value=hours: self.set_search_hours(value))
            self.period_buttons[hours] = period_button
            period_row.add_widget(period_button)
        view.add_widget(period_row)

        self.search_status = _left_label(
            "Skriv en jobbtitel eller lämna fältet tomt för en bred sökning.",
            11, MUTED, 32,
        )
        view.add_widget(self.search_status)

        self.results_box = BoxLayout(orientation="vertical", spacing=dp(9), size_hint_y=None)
        self.results_box.bind(minimum_height=self.results_box.setter("height"))
        self.results_scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
        self.results_scroll.add_widget(self.results_box)
        view.add_widget(self.results_scroll)
        self._show_search_message("Dina sökresultat visas här.")
        return view

    def _build_saved_view(self) -> BoxLayout:
        view = BoxLayout(orientation="vertical", spacing=dp(8))
        view.add_widget(_left_label("Sparade jobb", 21, TEXT, 34))
        view.add_widget(_left_label(
            "Sparade annonser lagras lokalt på den här enheten.",
            12, MUTED, 32,
        ))
        self.saved_status = _left_label("", 11, MUTED, 28)
        view.add_widget(self.saved_status)
        self.saved_box = BoxLayout(orientation="vertical", spacing=dp(9), size_hint_y=None)
        self.saved_box.bind(minimum_height=self.saved_box.setter("height"))
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
        scroll.add_widget(self.saved_box)
        view.add_widget(scroll)
        self.refresh_saved_view()
        return view

    def show_page(self, page: str) -> None:
        self.active_page = page
        self.content.clear_widgets()
        self.content.add_widget({"search": self.search_view, "saved": self.saved_view, "tracker": self.tracker_view}[page])
        self.tracker_nav.background_color = ACCENT if page == "tracker" else SURFACE
        if page == "tracker":
            self.refresh_tracker()
        self.search_nav.background_color = ACCENT if page == "search" else SURFACE
        self.saved_nav.background_color = ACCENT if page == "saved" else SURFACE
        self.saved_nav.text = "Sparade (" + str(len(self.saved_jobs)) + ")"
        if page == "saved":
            self.refresh_saved_view()

    def _show_search_message(self, message: str) -> None:
        self.results_box.clear_widgets()
        self.results_box.add_widget(_left_label(message, 13, MUTED, 64))

    def set_search_hours(self, hours: str) -> None:
        if hours not in {"24", "48", "72", "168"}:
            return
        self.search_hours = hours
        self.settings["hours"] = hours
        self.settings = save_settings(self.settings_path, self.settings)
        for value, button in self.period_buttons.items():
            button.background_color = ACCENT if value == hours else SURFACE

    def start_search(self) -> None:
        raw_query = self.query_input.text.strip()
        queries = parse_search_queries(raw_query)
        if raw_query and queries:
            self.settings["titles"] = {title: True for title in queries}
            self.settings = save_settings(self.settings_path, self.settings)
        if not queries:
            queries = [""]
        self.search_button.disabled = True
        self.search_status.text = (
            f"Söker efter {len(queries)} jobbtitlar…" if len(queries) > 1
            else "Söker efter annonser…"
        )
        self._show_search_message("Hämtar annonser från JobTech…")
        threading.Thread(
            target=self._search_worker,
            args=(queries, int(self.search_hours)),
            daemon=True,
        ).start()

    def _search_worker(self, queries: list[str], hours: int) -> None:
        jobs: list[dict[str, Any]] = []
        seen: set[str] = set()
        errors: list[str] = []
        days = max(1, hours // 24)
        for query in queries:
            try:
                for job in search_jobs(query, days=days):
                    key = job_key(job)
                    if key not in seen:
                        seen.add(key)
                        jobs.append(job)
            except Exception as exc:
                errors.append(str(exc) or exc.__class__.__name__)
        if not jobs and errors:
            message = "; ".join(errors[:2])
            Clock.schedule_once(lambda _dt, error=message: self._show_search_error(error), 0)
            return
        Clock.schedule_once(
            lambda _dt, data=jobs, failures=errors: self._show_search_results(data, failures),
            0,
        )

    def _show_search_results(
        self,
        jobs: list[dict[str, Any]],
        errors: list[str] | None = None,
    ) -> None:
        self.search_button.disabled = False
        count = len(jobs)
        self.search_status.text = (
            str(count) + (" annonser hämtade." if count != 1 else " annons hämtad.")
            if count else "Inga annonser hittades i tidsintervallet."
        )
        if errors:
            self.search_status.text += f" ({len(errors)} sökning(ar) misslyckades.)"
        self.results_box.clear_widgets()
        if not jobs:
            self.results_box.add_widget(_left_label(
                "Prova en bredare sökning eller ett annat sökord.",
                13, MUTED, 64,
            ))
            return
        for job in jobs:
            self.results_box.add_widget(self._job_card(job, saved=False))

    def _show_search_error(self, message: str) -> None:
        self.search_button.disabled = False
        self.search_status.text = "Det gick inte att hämta annonser."
        self._show_search_message("Kontrollera internetanslutningen och försök igen. " + message[:180])

    def _job_card(self, job: dict[str, Any], saved: bool) -> BoxLayout:
        card = BoxLayout(
            orientation="vertical",
            size_hint_y=None,
            height=dp(166),
            padding=(dp(12), dp(9), dp(12), dp(9)),
            spacing=dp(3),
        )
        with card.canvas.before:
            Color(*CARD)
            background = RoundedRectangle(pos=card.pos, size=card.size, radius=[dp(10)])
        card.bind(
            pos=lambda widget, value, rect=background: setattr(rect, "pos", value),
            size=lambda widget, value, rect=background: setattr(rect, "size", value),
        )

        card.add_widget(_left_label(str(job.get("title") or "Jobbannons"), 15, TEXT, 36))
        meta = "  ·  ".join(
            value for value in (
                str(job.get("company") or ""),
                str(job.get("place") or ""),
                str(job.get("date") or job.get("published") or "Datum okänt"),
            ) if value
        )
        card.add_widget(_left_label(meta, 10, MUTED, 28))
        snippet = str(job.get("snippet") or "").strip()
        card.add_widget(_left_label(snippet or "Öppna annonsen för mer information.", 10, MUTED, 38))

        actions = BoxLayout(size_hint_y=None, height=dp(34), spacing=dp(8))
        save_button = _button("Ta bort" if saved else "Spara", SURFACE, 11)
        save_button.bind(on_release=lambda *_: self.toggle_saved(job))
        open_button = _button("Detaljer", ACCENT, 11)
        open_button.bind(on_release=lambda *_: self.show_details(job))
        actions.add_widget(save_button)
        actions.add_widget(open_button)
        card.add_widget(actions)
        return card

    def _build_tracker_view(self) -> BoxLayout:
        view = BoxLayout(orientation="vertical", spacing=dp(8))
        view.add_widget(_left_label("Ansökningar", 21, TEXT, 34))
        view.add_widget(_left_label("Följ dina jobbansökningar och deras status.", 12, MUTED, 38))
        self.tracker_status = _left_label("", 12, MUTED, 28)
        view.add_widget(self.tracker_status)
        self.tracker_box = BoxLayout(orientation="vertical", spacing=dp(9), size_hint_y=None)
        self.tracker_box.bind(minimum_height=self.tracker_box.setter("height"))
        scroll = ScrollView(do_scroll_x=False)
        scroll.add_widget(self.tracker_box)
        view.add_widget(scroll)
        return view

    def refresh_tracker(self) -> None:
        self.tracker_box.clear_widgets()
        self.tracker_status.text = f"{len(self.tracker)} registrerade ansökningar."
        if not self.tracker:
            self.tracker_box.add_widget(_left_label(
                "Öppna en annons och välj Lägg till i ansökningar.", 13, MUTED, 70))
        for entry in reversed(self.tracker):
            row = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(120), spacing=dp(4))
            row.add_widget(_left_label(entry["title"], 15, TEXT, 32))
            row.add_widget(_left_label(f'{entry["company"]}  ·  {entry["status"]}', 12, MUTED, 28))
            button = _button("Ändra status", ACCENT, 12)
            button.bind(on_release=lambda _button, item=entry: self.edit_tracker(item))
            row.add_widget(button)
            self.tracker_box.add_widget(row)

    def show_details(self, job: dict[str, Any]) -> None:
        body = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        body.add_widget(_left_label(str(job.get("title") or "Jobbannons"), 18, TEXT, 52))
        body.add_widget(_left_label(" · ".join(str(job.get(k) or "") for k in ("company", "place", "source") if job.get(k)), 12, MUTED, 40))
        scroll = ScrollView(do_scroll_x=False)
        description = Label(text=str((job.get("det") or {}).get("description") or job.get("snippet") or "Öppna annonsen för mer information."), color=TEXT,
                            font_size=sp(14), size_hint_y=None, halign="left", valign="top")
        description.bind(width=lambda w, v: setattr(w, "text_size", (v, None)))
        description.bind(texture_size=lambda w, v: setattr(w, "height", v[1] + dp(12)))
        scroll.add_widget(description)
        body.add_widget(scroll)
        popup = Popup(title="Annonsdetaljer", content=body, size_hint=(0.94, 0.85))
        track = _button("Lägg till i ansökningar", SURFACE, 13)
        track.size_hint_y = None
        track.height = dp(44)
        def add(*_):
            key = job_key(job)
            if not any(item["id"] == key for item in self.tracker):
                entry = create_tracker_entry(job)
                entry["id"] = key
                self.tracker.append(entry)
                save_json_document(self.tracker_path, self.tracker)
            popup.dismiss()
            self.show_page("tracker")
        track.bind(on_release=add)
        body.add_widget(track)
        open_button = _button("Öppna originalannons", ACCENT, 13)
        open_button.size_hint_y = None
        open_button.height = dp(44)
        open_button.bind(on_release=lambda *_: self.open_job(str(job.get("url") or "")))
        body.add_widget(open_button)
        popup.open()

    def edit_tracker(self, entry: dict[str, Any]) -> None:
        body = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        body.add_widget(_left_label(entry["title"], 16, TEXT, 38))
        status = Spinner(text=entry["status"], values=TRACKING_STAGES, size_hint_y=None, height=dp(44))
        body.add_widget(status)
        notes = TextInput(text=entry.get("notes", ""), hint_text="Anteckningar", multiline=True)
        body.add_widget(notes)
        popup = Popup(title="Redigera ansökan", content=body, size_hint=(0.92, 0.7))
        save = _button("Spara ändringar", ACCENT, 13)
        save.size_hint_y = None
        save.height = dp(44)
        def commit(*_):
            from datetime import date
            if entry["status"] != status.text:
                entry["status"] = status.text
                entry.setdefault("log", []).append([date.today().isoformat(), status.text])
                if status.text == "Ansökt" and not entry.get("applied"):
                    entry["applied"] = date.today().isoformat()
            entry["notes"] = notes.text
            save_json_document(self.tracker_path, self.tracker)
            popup.dismiss()
            self.refresh_tracker()
        save.bind(on_release=commit)
        body.add_widget(save)
        popup.open()

    def toggle_saved(self, job: dict[str, Any]) -> None:
        key = job_key(job)
        existing = next((item for item in self.saved_jobs if job_key(item) == key), None)
        if existing:
            self.saved_jobs = [item for item in self.saved_jobs if job_key(item) != key]
            message = "Annonsen togs bort från sparade jobb."
        else:
            self.saved_jobs.append(dict(job))
            message = "Annonsen sparades på enheten."
        save_saved_jobs(self.saved_path, self.saved_jobs)
        self.saved_nav.text = "Sparade (" + str(len(self.saved_jobs)) + ")"
        self.refresh_saved_view()
        if self.active_page == "search":
            self.search_status.text = message

    def refresh_saved_view(self) -> None:
        if not hasattr(self, "saved_box"):
            return
        self.saved_box.clear_widgets()
        count = len(self.saved_jobs)
        self.saved_status.text = str(count) + (" sparade annonser." if count != 1 else " sparad annons.")
        if not count:
            self.saved_box.add_widget(_left_label(
                "Du har inte sparat några jobb ännu. Tryck på Spara på en annons för att lägga till den här.",
                13, MUTED, 76,
            ))
            return
        for job in reversed(self.saved_jobs):
            self.saved_box.add_widget(self._job_card(job, saved=True))

    def open_job(self, url: str) -> None:
        if not url:
            self.search_status.text = "Den här annonsen saknar en länk."
            return
        try:
            if platform == "android":
                from jnius import autoclass

                intent_class = autoclass("android.content.Intent")
                uri_class = autoclass("android.net.Uri")
                activity_class = autoclass("org.kivy.android.PythonActivity")
                intent = intent_class(intent_class.ACTION_VIEW, uri_class.parse(url))
                activity_class.mActivity.startActivity(intent)
            else:
                webbrowser.open(url)
        except Exception:
            self.search_status.text = "Kunde inte öppna annonslänken."

    def on_stop(self) -> None:
        save_saved_jobs(self.saved_path, self.saved_jobs)


if __name__ == "__main__":
    NornixApp().run()
