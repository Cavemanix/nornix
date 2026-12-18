"""Capture authentic Nornix 1.5 UI screenshots with clearly marked demo data.

Run inside a virtual X display:
    xvfb-run -a -s "-screen 0 1600x840x24" python scripts/capture_website_screenshots.py

No network searches are performed. All listings and application records are synthetic demo content.
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "nornix_data"
SCREENSHOTS = ROOT / "docs" / "screenshots"

# Isolate demo data from any existing local data in the checked-out workspace.
shutil.rmtree(DATA_DIR, ignore_errors=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)
(SCREENSHOTS).mkdir(parents=True, exist_ok=True)

settings = {
    "titles": {
        "HR-administratör": True,
        "HR-koordinator": True,
        "Administratör": True,
    },
    "sources2": {},
    "hours": "48",
    "strict": True,
    "undated": True,
    "kommuner": [],
    "general": False,
    "filters": {},
    "match": {
        "want": ["administration", "Excel", "HR"],
        "key": [],
        "excl": [],
        "hide_excl": False,
    },
    "follow": ["Exempel kommun"],
    "custom": [],
    "contact": "",
    "auto": False,
    "transit": False,
    "remote_any": False,
    "update_check": False,
    "last_update_check": 0,
    "skipped_version": "",
    "more_filters": False,
    "hide_toolbar": False,
    "appearance_mode": "dark",
    "lang": "sv",
    "welcomed": True,
    "geometry": "1600x840",
    "profiles": {},
}
(DATA_DIR / "installningar.json").write_text(
    json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8"
)
(DATA_DIR / "tillstand.json").write_text(
    json.dumps({"seen": {}, "hidden": []}, ensure_ascii=False), encoding="utf-8"
)

sys.path.insert(0, str(ROOT))
import nornix  # noqa: E402

# Prevent automatic network activity and first-run dialogs in the screenshot session.
nornix.App.auto_start = lambda self: None
nornix.App.auto_update_check = lambda self: None
nornix.App.maybe_welcome = lambda self: None

now = dt.datetime.now()


def make_job(index, title, company, place, source, days_ago, days_left, snippet, public=False):
    listing = nornix.job(
        title,
        company,
        place,
        now - dt.timedelta(hours=days_ago * 4 + 35),
        f"https://example.invalid/nornix-demo/job-{index}",
        source,
        snippet,
        public=public,
        date_only=False,
        note="",
        query="HR-administratör",
        new=index in (1, 3, 5),
        tags="Administration, HR, Excel",
        det={
            "deadline": now + dt.timedelta(days=days_left),
            "duration": "Tillsvidare",
            "hours": "Heltid",
            "salary": "34 000–39 000 kr/mån",
            "occupation": "HR-administratör",
            "vacancies": 1,
            "ref": f"DEMO-{index:03d}",
            "text": snippet,
            "scope": (100, 100),
        },
    )
    return listing


jobs = [
    make_job(1, "HR-administratör till Exempel kommun", "Exempel kommun", "Strängnäs, Södermanlands län",
             "Arbetsförmedlingen", 1, 8,
             "Arbeta med personaladministration, rekryteringsstöd och strukturerad dokumenthantering.", True),
    make_job(2, "HR-koordinator med fokus på rekrytering", "Nordiskt Exempel AB", "Eskilstuna, Södermanlands län",
             "Randstad", 2, 12,
             "Samordna intervjuer, stötta chefer och bidra till en tydlig kandidatupplevelse."),
    make_job(3, "Administratör till utbildningsverksamhet", "Utbildning & Co", "Västerås, Västmanlands län",
             "Jobbsafari", 3, 15,
             "En varierad administrativ roll med kontakt med elever, lärare och externa samarbetspartner."),
    make_job(4, "People Operations Assistant", "Northstar Example", "Stockholm, Stockholms län",
             "Academic Work", 4, 10,
             "Support the people team with onboarding, HR systems and employee administration."),
    make_job(5, "Löne- och personaladministratör", "Exempelgruppen", "Uppsala, Uppsala län",
             "StudentConsulting", 5, 6,
             "Arbeta med löneunderlag, registervård och personalrelaterad administration."),
    make_job(6, "HR-support till växande organisation", "Svenska Exempel AB", "Örebro, Örebro län",
             "JobAd Links", 6, 18,
             "Ge administrativt stöd till HR-funktionen och arbeta med förbättring av rutiner."),
    make_job(7, "Handläggare inom personal", "Exempelmyndigheten", "Nyköping, Södermanlands län",
             "Offentliga jobb", 7, 9,
             "Handläggning, diarieföring och service till interna verksamheter.", True),
    make_job(8, "Administrativ samordnare", "Lernia Exempel", "Linköping, Östergötlands län",
             "Lernia", 8, 14,
             "Planera, följa upp och dokumentera administrativa processer."),
]
for item in jobs:
    item["match"] = {"pct": 80, "limited": False, "hits": ["HR", "administration"], "miss": [], "excl": []}
    item["fav"] = item["company"] == "Exempel kommun"
    item["wm"] = None
    item["km"] = None
    item["trip"] = None
    item["tmode"] = None

app = nornix.App()
app.geometry("1600x840+0+0")
app.minsize(900, 600)
app.title("Nornix")
app.jobs = jobs
app.searched = True
app.annotate(app.jobs)
app.header.configure(text="8 demoannonser hittades")
app.status.configure(
    text="DEMOVISNING · Exempelannonser, inga live-sökningar har gjorts",
    text_color="#8b93a7",
)
app.digest.configure(
    text="8 exempelannonser · Flera källor · Demo-data för skärmbilder",
)
app.bar.set(1)


def walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from walk(child)


def capture(name: str):
    from PIL import ImageGrab

    app.update_idletasks()
    app.update()
    time.sleep(0.7)
    image = ImageGrab.grab()
    if image.size != (1600, 840):
        image = image.resize((1600, 840))
    image.save(SCREENSHOTS / name, "WEBP", quality=88, method=6)
    print(f"Captured {name}: {image.size}")


def capture_main_and_sources():
    app.render()
    capture("1-sok.webp")

    # Scroll the first (search) sidebar pane to the built-in Websites section.
    panes = [w for w in walk(app) if w.__class__.__name__ == "CTkScrollableFrame"]
    if panes:
        canvas = getattr(panes[0], "_parent_canvas", None)
        if canvas is not None:
            canvas.yview_moveto(0.38)
            app.update_idletasks()
            app.update()
            time.sleep(0.4)
    capture("5-webbplatser.webp")

    # Restore the search pane to the top for subsequent views.
    if panes:
        canvas = getattr(panes[0], "_parent_canvas", None)
        if canvas is not None:
            canvas.yview_moveto(0.0)
            app.update_idletasks()
            app.update()

    # Real detail dialog, populated with clearly labelled synthetic listing data.
    app.open_detail(jobs[0])
    for child in app.winfo_children():
        if isinstance(child, nornix.DetailDialog):
            child.geometry("1600x840+0+0")
            child.lift()
    app.after(900, capture_detail)


def capture_detail():
    capture("2-annons.webp")
    for child in app.winfo_children():
        if isinstance(child, nornix.DetailDialog):
            child.destroy()
    seed_tracker()
    app.track_win = nornix.TrackerDialog(app)
    app.track_win.geometry("1600x840+0+0")
    app.track_win.lift()
    app.after(900, capture_tracker)


def seed_tracker():
    today = dt.date.today()
    rows = [
        ("Intressant", "HR-administratör", "Exempel kommun", "Strängnäs", 12, 8),
        ("Ansökt", "HR-koordinator", "Nordiskt Exempel AB", "Eskilstuna", 5, 4),
        ("Intervju", "People Operations Assistant", "Northstar Example", "Stockholm", 9, 2),
        ("Erbjudande", "Administrativ samordnare", "Lernia Exempel", "Linköping", 14, 0),
    ]
    app.track = {}
    for idx, (status, title, company, place, applied_days, deadline_days) in enumerate(rows, 1):
        url = f"https://example.invalid/nornix-demo/application-{idx}"
        added = (today - dt.timedelta(days=applied_days + 3)).isoformat()
        applied = (today - dt.timedelta(days=applied_days)).isoformat() if status != "Intressant" else None
        follow = (today + dt.timedelta(days=deadline_days)).isoformat() if status in ("Ansökt", "Intervju") else None
        deadline = (today + dt.timedelta(days=deadline_days + 5)).isoformat() if status == "Intressant" else None
        app.track[url] = {
            "id": url,
            "url": url,
            "title": title,
            "company": company,
            "place": place,
            "source": "Demo",
            "status": status,
            "added": added,
            "applied": applied,
            "follow": follow,
            "deadline": deadline,
            "notes": "Demodata för presentationsbild.",
            "contact": "",
            "log": [[added, status]],
        }


def capture_tracker():
    capture("3-ansokningar.webp")
    if app.track_win is not None:
        app.track_win.destroy()
    seed_radar()
    radar = nornix.RadarDialog(app)
    radar.geometry("1600x840+0+0")
    radar.lift()
    app.after(900, lambda: capture_radar(radar))


def seed_radar():
    today = dt.date.today()
    sources = ["Arbetsförmedlingen", "Randstad", "Jobbsafari", "JobAd Links", "Academic Work"]
    companies = ["Exempel kommun", "Nordiskt Exempel AB", "Northstar Example", "Utbildning & Co"]
    titles = [
        "HR-administratör", "HR-koordinator", "Rekryteringsassistent",
        "People Operations Specialist", "Personaladministratör", "HR-support",
        "Löneadministratör", "Administrativ samordnare",
    ]
    places = ["Strängnäs", "Eskilstuna", "Stockholm", "Västerås", "Uppsala"]
    app.hist = {}
    for i in range(48):
        day = today - dt.timedelta(days=i % 14)
        key = f"https://example.invalid/nornix-demo/history-{i}"
        app.hist[key] = [
            day.isoformat(),
            companies[i % len(companies)],
            titles[i % len(titles)],
            sources[i % len(sources)],
            places[i % len(places)],
        ]


def capture_radar(dialog):
    capture("4-marknadsradar.webp")
    dialog.destroy()
    app.destroy()


app.after(300, capture_main_and_sources)
app.mainloop()

required = [
    "1-sok.webp",
    "2-annons.webp",
    "3-ansokningar.webp",
    "4-marknadsradar.webp",
    "5-webbplatser.webp",
]
missing = [name for name in required if not (SCREENSHOTS / name).is_file()]
if missing:
    raise SystemExit("Missing screenshot files: " + ", ".join(missing))
print("All Nornix 1.5 demo screenshots captured.")
