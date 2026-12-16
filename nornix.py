# -*- coding: utf-8 -*-
"""
Nornix – hitta nya jobbannonser från hela Sverige på ett ställe.
Söker nya annonser (24 h – 7 dygn) på Arbetsförmedlingen, JobAd Links,
Ledigajobb, offentliga arbetsgivare och fler kompletterande källor. Plats väljs bland alla 21 län och 290 kommuner.
Fel och krascher sparas i felrapport.txt i samma mapp som den här filen.
"""
import sys, os, re, csv, json, subprocess, traceback, platform, queue, threading, time, webbrowser, zipfile, html, zlib, hashlib
from nornix_security import read_credential, write_credential, delete_credential
from nornix_storage import load_json, save_json, set_error_handler
from nornix_ui import palette_for
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from collections import Counter
from functools import lru_cache
from importlib import import_module
from urllib.parse import quote, quote_plus, urljoin, urlparse

if getattr(sys, "frozen", False):  # installerade appar ska spara data i användarens skrivbara datamapp
    if sys.platform == "darwin":
        APP_DIR = os.path.join(os.path.expanduser("~/Library/Application Support"), "Nornix")
    elif sys.platform.startswith("win"):
        APP_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Nornix")
    else:
        APP_DIR = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "Nornix")
    os.makedirs(APP_DIR, exist_ok=True)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(APP_DIR, "felrapport.txt")
DATA_DIR = os.path.join(APP_DIR, "nornix_data")  # all sparad data samlas här så att programmappen hålls ren
_OLD_DATA = os.path.join(APP_DIR, "jobbsokaren_data")  # äldre namn
if os.path.isdir(_OLD_DATA) and not os.path.exists(DATA_DIR):
    try:
        os.rename(_OLD_DATA, DATA_DIR)
    except OSError:
        pass
try:
    os.makedirs(DATA_DIR, exist_ok=True)
except OSError:
    DATA_DIR = APP_DIR
SETTINGS_FILE = os.path.join(DATA_DIR, "installningar.json")
STATE_FILE = os.path.join(DATA_DIR, "tillstand.json")  # sedda/dolda annonser, källstatus
ANSOK_FILE = os.path.join(DATA_DIR, "ansokningar.json")  # ansökningsspåraren
GEO_FILE = os.path.join(DATA_DIR, "platser.json")  # cache: ort -> koordinater
HIST_FILE = os.path.join(DATA_DIR, "historik.json")  # historik till marknadsradarn
RESTID_FILE = os.path.join(DATA_DIR, "restid.json")  # cache: hemort|ort -> restid med kollektivtrafik
for _f in ("installningar.json", "tillstand.json", "ansokningar.json", "platser.json", "historik.json"):  # flytta filer från äldre versioner
    try:
        if DATA_DIR != APP_DIR and os.path.exists(os.path.join(APP_DIR, _f)) and not os.path.exists(os.path.join(DATA_DIR, _f)):
            os.replace(os.path.join(APP_DIR, _f), os.path.join(DATA_DIR, _f))
    except OSError:
        pass
APP_VERSION = "1.4"  # höj vid varje ny version (bygget läser det härifrån)
AUTHOR = "Cavemanix"
GITHUB_REPO = "Cavemanix/nornix"
SITE_URL = "https://cavemanix.github.io/nornix/"
FIRST_RUN = not os.path.exists(SETTINGS_FILE)


def _early_setting(key, default=None):
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            return json.load(f).get(key, default)
    except Exception:
        return default


APPEARANCE_MODE = _early_setting("appearance_mode", "dark")
if APPEARANCE_MODE not in ("dark", "light"):
    APPEARANCE_MODE = "dark"


def _system_lang():
    try:
        if sys.platform.startswith("win"):
            import ctypes, locale
            return locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
        return os.environ.get("LANG", "")
    except Exception:
        return ""


# Språk: sparat val, annars svenska för befintliga användare och systemspråket för nya
LANG = _early_setting("lang") or ("sv" if (not FIRST_RUN or _system_lang().lower().startswith("sv")) else "en")
UI_PALETTE = palette_for(APPEARANCE_MODE)

EN = {
    # --- flikar, sidomeny
    "Nya annonser från hela Sverige": "New job ads from all over Sweden",
    "🔎 Sök": "🔎 Search", "🧰 Verktyg": "🧰 Tools", "⚙ Inställningar": "⚙ Settings",
    "Arbetsyta": "Workspace", "Verktyg och inställningar": "Tools & settings",
    "Sök jobb": "Search jobs", "Ansökningar": "Applications",
    "Marknadsradar": "Market radar", "Verktyg": "Tools", "Inställningar": "Settings",
    "🔎 Sök jobb": "🔎 Search jobs", "📋 Ansökningar": "📋 Applications", "📊 Marknadsradar": "📊 Market radar",
    "ARBETSYTA": "WORKSPACE", "ANPASSA": "PERSONALIZE",
    "Nya möjligheter, samlade.": "New opportunities, organized.",
    "Välj arbetsområde": "Choose work area",
    "Sökinställningar": "Search settings",
    "Anpassa vad Nornix ska leta efter.": "Choose what Nornix should look for.",
    "JOBBÖVERSIKT": "JOB WORKSPACE",
    "Jobböversikt": "Job overview",
    "Redo. Välj titlar och plats i panelen till vänster.": "Ready. Choose job titles and a location in the panel on the left.",
    "Filtrera resultat…": "Filter results…",
    "Visa detaljer": "View details",
    "Offentlig arbetsgivare": "Public employer",
    "Välj jobbtitlar och område i panelen till vänster.": "Choose job titles and an area in the panel on the left.",
    "Välj vilka jobbkällor och tidsperioder du vill använda.": "Choose which job sources and time period to use.",
    "Starta sökningen med knappen längst ner i panelen.": "Start the search with the button at the bottom of the panel.",
    "Börja med att skapa en sökning i panelen Sökinställningar.": "Start by creating a search in the Search settings panel.",
    "Prova att bredda sökningen eller ändra några filter.": "Try broadening the search or changing a few filters.",
    "Ta bort ett filter eller återställ dem för att se fler annonser.": "Remove a filter or reset them to see more listings.",
    "MARKNADSÖVERSIKT": "MARKET OVERVIEW",
    "Välkommen till Nornix": "Welcome to Nornix",
    "Välj vad du vill hitta så samlar Nornix relevanta annonser på ett ställe.": "Choose what you are looking for and Nornix will gather relevant listings in one place.",
    "Välj jobbtitlar och område i sökpanelen till vänster.": "Choose job titles and a location in the search panel on the left.",
    "Välj vilka jobbkällor och vilken tidsperiod du vill använda.": "Choose which job sources and time period to use.",
    "Tryck på Sök nya jobb för att hämta annonser.": "Press Search for new jobs to retrieve listings.",
    "Prova att bredda sökningen eller ändra några filter.": "Try broadening the search or changing a few filters.",
    "Ta bort ett filter eller återställ dem för att se fler annonser.": "Remove a filter or reset them to see more listings.",
    "Markera hela län eller välj enskilda kommuner.": "Select entire counties or individual municipalities.",
    "{} kommuner valda": "{} municipalities selected",
    "ANNONSINFORMATION": "JOB DETAILS", "ANNONSTEXT": "JOB DESCRIPTION",
    "Ansökningsinformation": "Application information",
    "VAD ÄR NYTT": "WHAT'S NEW", "TESTRESULTAT": "TEST RESULTS",
    "FÖRSLAG PÅ ARBETSGIVARE": "EMPLOYER SUGGESTIONS",
    "SPRÅK": "LANGUAGE", "KÄLLOR": "SOURCES", "SÅ FUNKAR DET": "HOW IT WORKS",
    "ANNONSUPPGIFTER": "JOB DETAILS", "STATUS OCH DATUM": "STATUS & DATES",
    "STATUSHISTORIK": "STATUS HISTORY",
    "Följ varje möjlighet från första intresse till avslut.": "Track each opportunity from first interest to close.",
    "AKTIVA": "ACTIVE", "INTERVJUER": "INTERVIEWS", "ERBJUDANDEN": "OFFERS",
    "AVSLUTADE": "CLOSED",
    "Redigera ansökan": "Edit application", "Ny ansökan": "New application",
    "Testa dina sidor för att se vilka som kan läsas.": "Test your pages to see which ones can be read.",
    "VILKA JOBBTITLAR SÖKER DU?": "WHICH JOB TITLES ARE YOU LOOKING FOR?",
    "VAR VILL DU JOBBA?": "WHERE WOULD YOU LIKE TO WORK?",
    "SÅ GÅR NORNIX FÖRSIKTIGT FRAM": "HOW NORNIX ACTS RESPONSIBLY",
    "Vad är nytt": "What's new",
    "Anslut arbetsgivares publika karriärsidor till dina sökningar.": "Connect employers' public career pages to your searches.",
    "Välj CV-fil…": "Choose CV file…",
    "Spara ändringar": "Save changes",
    "Sökprofil": "Search profile", "💾 Spara som…": "💾 Save as…", "(ingen profil)": "(no profile)",
    "Sök generellt (alla jobb)": "Search broadly (all jobs)",
    "Ignorerar titlarna – visar alla nya annonser på vald plats": "Ignores the titles – shows all new ads in the chosen area",
    "Jobbtitlar": "Job titles", "Lägg till egen titel…": "Add a job title…",
    "Plats": "Location", "Hela Sverige": "All of Sweden", "📍 Välj län & kommuner…": "📍 Choose counties & municipalities…",
    "{} län + {} kommuner valda": "{} counties + {} municipalities selected",
    "Webbplatser": "Websites", "Offentliga jobb": "Public sector jobs", "Egna sidor": "My own pages",
    "🩺 Testa alla källor": "🩺 Test all sources",
    "Filter": "Filters", "Senaste antal timmar (168 = 7 dygn)": "Posted within the last … hours (168 = 7 days)",
    "Titeln måste matcha annonsen": "Title must match the ad", "Visa även annonser utan datum": "Also show ads without a date",
    "Sök nya jobb": "Search for new jobs", "Sök nu": "Search now", "Sökresultat": "Search results", "Sparat": "Saved",
    "Sök": "Search", "Radar": "Radar", "Inställn.": "Settings",
    "Avbryt sökning": "Cancel search", "Söker…": "Searching…",
    "Sök, filtrera och hitta relevanta möjligheter.": "Search, filter and discover relevant opportunities.",
    "Arbetsflöde": "WORKSPACE", "Organisera": "ORGANISE", "Preferenser": "PREFERENCES",
    "Dina verktyg för att organisera och förfina jobbsökningen.": "Tools to organise and refine your job search.",
    "Anpassa hur Nornix fungerar på den här datorn.": "Customise how Nornix works on this computer.",
    "Personliga verktyg och genvägar för din jobbsökning.": "Personal tools and shortcuts for your job search.",
    "Styr hur Nornix fungerar och ser ut på den här datorn.": "Control how Nornix works and looks on this computer.",
    "Lägg till arbetsgivares publika karriärsidor och testa vilka som går att läsa.": "Add employers' public career pages and test which ones can be read.",
    "Min matchning": "My matching",
    "{} önskade · {} viktiga · {} uteslutna\n{} följda arbetsgivare": "{} wanted · {} important · {} excluded\n{} followed employers",
    "🎯 Matchning & arbetsgivare…": "🎯 Matching & employers…", "📄 Importera CV…": "📄 Import CV…",
    "Hemort & avstånd": "Home & distance", "🏠 Sätt hemort…": "🏠 Set home…", "Hemort: {}": "Home: {}", "Ingen hemort vald": "No home selected",
    "Ansökningar & marknad": "Applications & market", "📋 Mina ansökningar": "📋 My applications",
    "📋 Mina ansökningar ({})": "📋 My applications ({})", "📋 Mina ansökningar ({})   ⏰ {}": "📋 My applications ({})   ⏰ {}",
    "📊 Marknadsradar": "📊 Market radar", "Listor": "Lists", "🙈 Dolda annonser…": "🙈 Hidden ads…", "Spara lista som CSV": "Save list as CSV",
    "Språk": "Language", "Sökning": "Searching", "Avstånd": "Distance", "Underhåll": "Maintenance",
    "Utseende": "Appearance", "Välj färgtema": "Choose colour theme", "Mörkt": "Dark", "Ljust": "Light",
    "Appen startar om för att byta tema. Fortsätta?": "The app will restart to change the theme. Continue?",
    "Visa filter och sortering ▾": "Show filters and sorting ▾", "Dölj filter": "Hide filters",
    "Appen startar om när du byter tema.": "The app restarts when you change the theme.",
    "JobAd Links visar en kort förhandsvisning. Öppna originalannonsen för hela annonstexten.": "JobAd Links shows a shortened preview. Open the original listing to read the full description.",
    "JobAd Links": "JobAd Links", "✅ Officiellt öppet API": "✅ Official open API",
    "JobAd Links hämtar korta annonsuppgifter från Arbetsförmedlingens öppna samarbets-API. Det tillför omkring 30 % fler unika annonser än Platsbanken, uppdateras dagligen och länkar vidare till originalannonsen.": "JobAd Links retrieves brief job details from the Swedish Public Employment Service's open partner API. It adds around 30% more unique listings than Platsbanken, is updated daily and links back to the original listing.",
    "Sök automatiskt när appen startar": "Search automatically when the app starts",
    "Visa restid med kollektivtrafik (experimentell)": "Show public transport travel time (experimental)",
    "Visar restid i stället för fågelväg. Hämtas från en gratis öppen tjänst och kan vara långsam eller ofullständig.":
        "Shows travel time instead of straight-line distance. Fetched from a free open service and may be slow or incomplete.",
    "Ta med distansjobb var som helst i landet": "Include remote jobs from anywhere in the country",
    "Distansjobb visas även om de ligger utanför vald plats.": "Remote jobs are shown even if they are outside the chosen location.",
    "Jooble API-nyckel (valfritt)": "Jooble API key (optional)", "Klistra in nyckel…": "Paste key…",
    "Nyckeln sparas i Windows Autentiseringshanteraren.": "The key is stored in Windows Credential Manager.",
    "Nyckeln sparas i macOS-nyckelringen.": "The key is stored in the macOS Keychain.",
    "Nyckeln sparas lokalt i inställningsfilen på denna plattform.": "The key is stored locally in the settings file on this platform.",
    "Kunde inte spara API-nyckeln i Windows Autentiseringshanteraren. Den används tills programmet stängs.": "Could not save the API key in Windows Credential Manager. It will only be available until the app closes.",
    "Kunde inte ta bort API-nyckeln från Windows Autentiseringshanteraren.": "Could not remove the API key from Windows Credential Manager.",
    "Kunde inte spara API-nyckeln i macOS-nyckelringen. Den används tills programmet stängs.": "Could not save the API key in the macOS Keychain. It will only be available until the app closes.",
    "Kunde inte ta bort API-nyckeln från macOS-nyckelringen.": "Could not remove the API key from the macOS Keychain.",
    "➕ Egna jobbsidor…": "➕ My own job pages…", "Öppna felrapport": "Open error report", "🩺 Diagnosfil": "🩺 Diagnostics file",
    "💾 Säkerhetskopia…": "💾 Back up…", "♻ Återställ…": "♻ Restore…",
    "F5 söker · Ctrl+F filtrerar · Ctrl+Z ångrar dölj": "F5 searches · Ctrl+F filters · Ctrl+Z undoes hide",
    "Restider: Transitous (transitous.org/sources) · OpenStreetMap": "Travel times: Transitous (transitous.org/sources) · OpenStreetMap",
    "Välj titlar och plats – tryck sedan på Sök": "Choose job titles and a location – then press Search",
    "Redo.": "Ready.", "Filtrera listan: titel, arbetsgivare, ort…": "Filter the list: title, employer, place…",
    "Bara nya": "New only", "⭐ Bara mina arbetsgivare": "⭐ My employers only",
    # --- filter- och sorteringsval (används också för att översätta tillbaka)
    "Visa jobbkällor": "Show job sources", "Dölj jobbkällor": "Hide job sources",
    "Alla källor": "All sources", "🏛 Offentliga": "🏛 Public sector",
    "Nyast först": "Newest first", "Bäst match": "Best match", "Favoriter först": "Favourites first", "Närmast": "Nearest",
    "Sista ansökningsdag": "Application deadline", "Arbetsgivare": "Employer", "Titel": "Title",
    "Alla ansökningsdagar": "Any deadline", "Går ut inom 3 dagar": "Expires within 3 days", "Går ut inom 7 dagar": "Expires within 7 days",
    "Går ut inom 14 dagar": "Expires within 14 days", "Har sista ansökningsdag": "Has a deadline",
    "Alla anställningar": "All employment types", "Utan vikariat": "No temp cover", "Bara tillsvidare": "Permanent only",
    "Bara tidsbegränsat": "Fixed-term only", "Bara vikariat": "Temp cover only",
    "Alla omfattningar": "Any hours", "Bara heltid": "Full-time only", "Bara deltid": "Part-time only",
    "Alla matchningar": "Any match", "Alla avstånd": "Any distance", "Alla restider": "Any travel time",
    "Alla arbetsplatser": "Any workplace", "Distans": "Remote", "Distans eller hybrid": "Remote or hybrid",
    "Tillsvidare": "Permanent", "Tidsbegränsad": "Fixed-term", "Vikariat": "Temp cover", "Behov": "On-call", "Sommar": "Summer",
    "Heltid": "Full-time", "Deltid": "Part-time",
    "Intressant": "Interesting", "Ansökt": "Applied", "Intervju": "Interview", "Erbjudande": "Offer", "Avslag": "Rejected",
    "Ej aktuell": "Not relevant", "Avslutade": "Closed",
    # --- resultat, kort
    "{} annonser hittades": "{} ads found", "Inga annonser hittades": "No ads found",
    "  ·  {} nya sedan förra sökningen": "  ·  {} new since last search",
    "{} av {} visas": "{} of {} shown", " · {} utan uppgift dolda": " · {} hidden (no data)", " · {} uteslutna dolda": " · {} excluded hidden",
    "Inget att visa. Prova fler titlar, längre tidsfönster, fler platser\neller stäng av “Titeln måste matcha”.":
        "Nothing to show. Try more titles, a longer time window or more places,\nor turn off “Title must match the ad”.",
    "Inget matchar filtret.": "Nothing matches the filter.", "Visa fler ({} kvar)": "Show more ({} left)",
    "Läs mer": "Read more", "Öppna annons": "Open ad", "Dölj": "Hide", "NY": "NEW", "⭐ följer": "⭐ following",
    "sökord: {}": "keyword: {}", "alla jobb": "all jobs", "🏛 Offentlig  ·  ": "🏛 Public  ·  ",
    "Arbetsgivare ej angiven": "Employer not specified", "Datum okänt": "Date unknown", "Idag": "Today", "Igår": "Yesterday",
    "idag": "today", "för {} min sedan": "{} min ago", "för {} tim sedan": "{} h ago", "för {} dygn sedan": "{} days ago",
    "{} dygn sedan": "{} days ago", "Senaste {} dygnen": "Last {} days",
    "{} d kvar": "{} d left", "Sista dag idag": "Last day today", "Utgången": "Expired",
    "⏰ {} d kvar": "⏰ {} d left", "⏰ Sista dag idag": "⏰ Last day today", "⏰ Utgången": "⏰ Expired",
    "🚆 ingen förbindelse": "🚆 no connection", "🏠 Distans": "🏠 Remote", "🔀 Hybrid": "🔀 Hybrid", "om {} d": "in {} d",
    "nyss": "just now", "{} min sedan": "{} min ago", "{} tim sedan": "{} h ago", "{} d sedan": "{} d ago",
    # --- detaljfönster
    "Källa": "Source", "Publicerad": "Published", "Anställning": "Employment", "Omfattning": "Scope", "Lön": "Salary",
    "Yrke": "Occupation", "Antal tjänster": "Number of positions", "Referens": "Reference", "Taggar": "Tags",
    "Körkort": "Driving licence", "Krävs": "Required", "Restid": "Travel time", "Matchning": "Match",
    "Uteslutna ord": "Excluded words", "Ansökan:": "Apply:", "Ansökningslänk": "Application link", "Kopiera länk": "Copy link",
    "Kopiera e-post": "Copy email", "Dölj annons": "Hide ad", "📋 Spåra ansökan": "📋 Track application",
    "📋 I ansökningar: {}": "📋 In applications: {}", "📅 Sista dag i kalendern": "📅 Add deadline to calendar",
    "🚗 Vägbeskrivning": "🚗 Directions", "🚆 Kollektivt": "🚆 Public transport",
    "★ Följer arbetsgivaren": "★ Following employer", "☆ Följ arbetsgivaren": "☆ Follow employer",
    "  🏛 offentlig arbetsgivare": "  🏛 public employer", "{} km fågelväg": "{} km as the crow flies",
    "Ingen kollektivtrafikförbindelse hittades": "No public transport connection found",
    "med kollektivtrafik": "by public transport", "till fots": "on foot",
    "från {} (ankomst ca 08:00 en vardag, enligt Transitous)": "from {} (arriving about 08:00 on a weekday, per Transitous)",
    "(uppskattning – bara rubrik och utdrag finns)": "(estimate – only title and excerpt available)",
    "Träffar: {}": "Hits: {}", "Saknas: {}": "Missing: {}",
    "Hela annonstexten finns hos {} – tryck på “Öppna annons”.": "The full ad text is available at {} – press “Open ad”.",
    # --- platsväljare, matchning, spårare m.m.
    "Välj län och kommuner": "Choose counties and municipalities", "Sök kommun eller län…": "Search municipality or county…",
    "Klar": "Done", "Rensa": "Clear",
    "Min matchning & arbetsgivare": "My matching & employers", "🎯 Matchning": "🎯 Matching", "⭐ Mina arbetsgivare": "⭐ My employers",
    "Önskade ord": "Wanted words",
    "Ett per rad eller med komma. Orden räknas som början på ord: “rekryter” matchar rekrytering och rekryterare. Träff i rubriken ger full poäng, träff i texten 70 %. Poängen visas som 🎯 på varje annons.":
        "One per line or comma-separated. Words count as the start of a word: “recruit” matches recruiting and recruiter. A hit in the title gives full points, a hit in the text 70 %. The score is shown as 🎯 on each ad.",
    "Extra viktiga ord (räknas ×3)": "Extra important words (counted ×3)",
    "Det du helst vill se, till exempel ditt yrke eller ett program du kan.": "What you most want to see, for example your profession or a program you know.",
    "Annonser med dessa ord markeras ⛔ (till exempel bemanning, säljare, nattarbete).": "Ads containing these words are marked ⛔ (for example staffing, sales, night work).",
    "Dölj annonser med uteslutna ord helt": "Hide ads with excluded words completely",
    "Arbetsgivare jag följer": "Employers I follow",
    "Ett namn per rad. Det räcker med en del av namnet, till exempel “Strängnäs kommun”. Deras annonser får ⭐, en gul ram och kan filtreras fram med “Bara mina arbetsgivare”.":
        "One name per line. Part of the name is enough, for example “Strängnäs kommun”. Their ads get ⭐, a yellow frame and can be filtered with “My employers only”.",
    "Vanligaste arbetsgivare i din senaste sökning (klicka för att följa):": "Most common employers in your latest search (click to follow):",
    "Spara": "Save", "Avbryt": "Cancel", "Ta bort": "Delete", "Ny ansökan": "New application", "Länk till annonsen": "Link to the ad",
    "  Följ upp (ÅÅÅÅ-MM-DD):": "  Follow up (YYYY-MM-DD):", "  Sista ansökningsdag:": "  Application deadline:",
    "Anteckningar": "Notes", "Kontaktperson / referens": "Contact person / reference", "Historik: {}": "History: {}",
    "Mina ansökningar": "My applications", "➕ Lägg till manuellt": "➕ Add manually", "Spara som CSV": "Save as CSV",
    "📅 Kalender (.ics)": "📅 Calendar (.ics)",
    "⏰ Sista ansökningsdag har gått ut": "⏰ Deadline has passed", "⏰ Sista ansökningsdag idag": "⏰ Deadline today",
    "⏰ Sista ansökningsdag om {} d": "⏰ Deadline in {} d", "Ansökt för {} d sedan": "Applied {} d ago",
    "📞 Försenad {} d": "📞 Overdue {} d", "📞 Följ upp idag": "📞 Follow up today", "📞 Följ upp om {} d": "📞 Follow up in {} d",
    "🎉 Erbjudande!": "🎉 Offer!", "   (+{} till)": "   (+{} more)",
    "Status": "Status", "Följ upp": "Follow up", "Kontakt": "Contact", "Länk": "Link", "Ansökt ": "Applied ",
    "Marknadsradar": "Market radar",
    "Ingen data än – kör en sökning först. Radaren byggs av alla annonser du hittat och blir bättre över tid.":
        "No data yet – run a search first. The radar is built from all the ads you have found and gets better over time.",
    "{} annonser i historiken (från {}). Räknar bara på sådant som dina sökningar fångat upp.": "{} ads in the history (since {}). Only counts what your searches have picked up.",
    "Annonser per dag – senaste 14 dagarna": "Ads per day – last 14 days", "Per källa (14 dagar)": "By source (14 days)",
    "Mest annonserande arbetsgivare (14 dagar)": "Top advertising employers (14 days)", "Vanligaste orter (14 dagar)": "Most common places (14 days)",
    "Vanligaste ord i rubriker (7 dagar)": "Most common words in titles (7 days)", "Stigande ord jämfört med veckan innan": "Rising words compared with the week before",
    "För lite data för jämförelse ännu – kör några sökningar över flera dagar, så dyker trender upp här.":
        "Not enough data to compare yet – run a few searches over several days and trends will appear here.",
    "Egna jobbsidor": "My own job pages", "Testa": "Test", "Testar…": "Testing…",
    "En rad per sida: Namn | https://adress. Klistra in adressen till sidan som listar annonserna (eller en RSS-länk). Appen provar RSS, annonsdata för Google (JSON-LD) och i sista hand vanliga länkar. Sidor som ritas av JavaScript – som många kommuners egna jobbsidor – går tyvärr inte att läsa utan webbläsare. Använd “Testa” för att se vad som fungerar.":
        "One line per page: Name | https://address. Paste the address of the page that lists the ads (or an RSS link). The app tries RSS, ad data meant for Google (JSON-LD) and, as a last resort, ordinary links. Pages drawn by JavaScript – like many municipalities' own job pages – unfortunately can't be read without a browser. Use “Test” to see what works.",
    "{} egna jobbsidor sparade – bocka i “Egna sidor” och sök.": "{} own job pages saved – tick “My own pages” and search.",
    "Dolda annonser": "Hidden ads", "{} dolda annonser": "{} hidden ads", "Ångra alla": "Undo all", "Ångra": "Undo",
    "Importera CV": "Import CV",
    "Välj ditt CV (PDF, Word .docx eller text). Appen läser det lokalt, föreslår nyckelord och sparar bara de ord du väljer – själva CV-texten sparas inte.":
        "Choose your CV (PDF, Word .docx or text). The app reads it locally, suggests keywords and only saves the words you choose – the CV text itself is not saved.",
    "Välj fil…": "Choose file…", "Extra viktiga (×3)": "Extra important (×3)", "Lägg till valda ord": "Add selected words",
    "Läser filen…": "Reading the file…", "Kunde inte läsa filen: {}": "Could not read the file: {}",
    "Läste {} tecken. Förvalda ord är kompetenser jag kände igen – bocka av det som inte stämmer och lägg till fler.":
        "Read {} characters. Pre-selected words are skills I recognised – untick anything that is wrong and add more.",
    "Kompetenser som finns i ditt CV": "Skills found in your CV", "Vanliga ord i ditt CV (välj själv)": "Common words in your CV (choose yourself)",
    # --- statusmeddelanden
    "Hemort satt till {}. Avstånd räknas nu på annonserna.": "Home set to {}. Distances are now calculated for the ads.",
    "Hittade inte “{}” – prova en annan stavning eller en större ort.": "Could not find “{}” – try another spelling or a larger place.",
    "Letar upp hemorten…": "Looking up your home location…", "Din hemort (stad, kommun eller adress):": "Your home location (city, municipality or address):",
    "Hemort": "Home",
    "Restidstjänsten Transitous vill ha en kontaktuppgift i sina loggar (valfritt, t.ex. din e-post). Lämna tomt för att hoppa över:":
        "The travel time service Transitous wants a contact detail in its logs (optional, e.g. your email). Leave empty to skip:",
    "Kontakt för restidstjänsten": "Contact for the travel time service",
    "📍 Orter uppslagna.": "📍 Places looked up.", "📍 Slår upp orter… {}/{}": "📍 Looking up places… {}/{}",
    "📍 Klart – avstånd uppdaterade.": "📍 Done – distances updated.",
    "🚆 Dagens kvot för restidsuppslag ({}) är slut – resten hämtas i morgon.": "🚆 Today's quota for travel time lookups ({}) is used up – the rest will be fetched tomorrow.",
    "🚆 Restidstjänsten (Transitous) begränsar just nu – försök igen senare.": "🚆 The travel time service (Transitous) is rate-limiting right now – try again later.",
    "🚆 Kunde inte hämta restider – se felrapport.txt.": "🚆 Could not fetch travel times – see felrapport.txt.",
    "🚆 Restider uppdaterade.": "🚆 Travel times updated.", "🚆 Hämtar restider… {}/{}": "🚆 Fetching travel times… {}/{}",
    "🚆 restid med kollektivtrafik räknas från {} (ankomst ca 08:00 en vardag)": "🚆 travel time by public transport is calculated from {} (arriving about 08:00 on a weekday)",
    "📍 avstånd (fågelväg) räknas från {}": "📍 distance (as the crow flies) is calculated from {}",
    "Sätt hemort under Verktyg för att se och filtrera på avstånd": "Set your home location under Tools to see and filter by distance",
    "Blockerat – öppna i webbläsaren:": "Blocked – open in your browser:", "   Kommunernas egna jobbsidor:": "   Municipalities' own job pages:",
    "Källtest klart – status visas under Webbplatser (tryck på en rad för detaljer).": "Source test done – status is shown under Websites (click a row for details).",
    "Klart på {} s": "Done in {} s", " (avbruten)": " (cancelled)", "Söker {} på {}…": "Searching {} on {}…",
    "Avbryter… visar det som hunnit hittas.": "Cancelling… showing what has been found so far.",
    "Välj minst en titel och en webbplats.": "Choose at least one title and one website.",
    "Det finns ingen lista att spara än.": "There is no list to save yet.", "Sparade {} annonser i {}": "Saved {} ads to {}",
    "Dold: {}  (Ctrl+Z ångrar, eller se “Dolda annonser…”)": "Hidden: {}  (Ctrl+Z undoes, or see “Hidden ads…”)",
    "Ångrade senaste dolda annons.": "Undid the last hidden ad.", "Säkerhetskopia sparad: {}": "Backup saved: {}",
    "Återställ": "Restore", "Återställ säkerhetskopia": "Restore backup", "Det gick inte: {}": "That didn't work: {}",
    "Det här ersätter dina nuvarande inställningar, ansökningar och historik med innehållet i säkerhetskopian. En kopia av nuvarande data sparas först i datamappen. Fortsätta?":
        "This replaces your current settings, applications and history with the contents of the backup. A copy of the current data is saved in the data folder first. Continue?",
    "Klart! Appen stängs nu – starta den igen så är allt som i säkerhetskopian.": "Done! The app will now close – start it again and everything will be as in the backup.",
    "Diagnosfil sparad: {} – skicka den till mig om något krånglar.": "Diagnostics file saved: {} – send it to the developer if something goes wrong.",
    "Inga uppföljningar eller sista ansökningsdagar att exportera.": "No follow-ups or deadlines to export.",
    "{} kalenderhändelser sparade – öppna filen så läggs de in i Outlook/Google Kalender.": "{} calendar events saved – open the file to add them to Outlook/Google Calendar.",
    "Följ upp: {} ({})": "Follow up: {} ({})", "Sista ansökningsdag: {} ({})": "Application deadline: {} ({})",
    "{} ord lades till i matchningen.": "{} words were added to the matching.", "Matchning och arbetsgivare sparade.": "Matching and employers saved.",
    "Sammanfattning: ": "Summary: ", "{} annons": "{} ad", "{} annonser": "{} ads", "{} nya sedan sist": "{} new since last time",
    "{} matchar ≥ 60 %": "{} match ≥ 60 %", "{} från följda arbetsgivare": "{} from followed employers",
    "{} har sista ansökningsdag inom 7 dagar": "{} have a deadline within 7 days",
    "“{}” sparad i Mina ansökningar (Intressant).": "“{}” saved to My applications (Interesting).",
    "(öppna Mina ansökningar)": "(open My applications)", "Följ upp {} ({})": "Follow up {} ({})", " – försenad {} d": " – overdue {} d",
    "Sista ansökningsdag {}: {}": "Application deadline {}: {}", "Följer nu {}.": "Now following {}.", "Slutade följa {}.": "Stopped following {}.",
    "○ ej testad": "○ not tested", "fungerar": "works", "delvis / inga träffar": "partly / no results", "blockerad / fel": "blocked / error",
    " · {} hämtade": " · {} fetched",
    "Inga träffar hämtades (kan vara tomt – eller en sida som ändrats)": "No results were fetched (may simply be empty – or a page that has changed)",
    "{}: ingen information ännu – tryck på “Testa alla källor”.": "{}: no information yet – press “Test all sources”.",
    "Har ännu inte fungerat.": "Has not worked yet.", "  Senast fungerande: {}.": "  Last worked: {}.", "Inga problem.": "No problems.",
    "Profilen “{}” inläst – tryck på Sök för att använda den.": "Profile “{}” loaded – press Search to use it.",
    "Namn på profilen (finns den redan skrivs den över):": "Profile name (overwritten if it already exists):",
    "Spara sökprofil": "Save search profile", "Profilen “{}” sparad.": "Profile “{}” saved.", "Profilen “{}” togs bort.": "Profile “{}” deleted.",
    "⚠ Ett fel inträffade – se felrapport.txt ({})": "⚠ An error occurred – see felrapport.txt ({})", "⚠ Oväntat fel: {}": "⚠ Unexpected error: {}",
    "{} blockerar automatiska sökningar (HTTP {})": "{} blocks automated searches (HTTP {})",
    "LinkedIn svarade HTTP {} (begränsar eller blockerar – vänta en stund)": "LinkedIn answered HTTP {} (rate-limiting or blocking – wait a while)",
    "Indeed gav inga annonser (troligen bot-skydd)": "Indeed returned no ads (probably bot protection)",
    "Jooble gav inga annonser utan API-nyckel (troligen bot-skydd)": "Jooble returned no ads without an API key (probably bot protection)",
    "Jooble kräver API-nyckel för generell sökning": "Jooble requires an API key for broad searches",
    "Ledigajobb: sidan finns inte ({})": "Ledigajobb: the page does not exist ({})",
    "{}: hittade inga annonser": "{}: found no ads",
    "{}: hittade inga annonser – sidan verkar ritas av JavaScript och kan inte läsas utan webbläsare": "{}: found no ads – the page seems to be drawn by JavaScript and can't be read without a browser",
    "Transitous begränsar just nu (HTTP 429)": "Transitous is rate-limiting right now (HTTP 429)",
    "Matchning och arbetsgivare": "Matching and employers",
    # --- välkomstdialog, språk
    "Välkommen till Nornix 👋": "Welcome to Nornix 👋",
    "Nornix söker nya jobbannonser på flera sajter åt dig och samlar dem på ett ställe. Svara på två snabba frågor så är du igång.":
        "Nornix searches several job sites for new ads and gathers them in one place. Answer two quick questions and you're ready to go.",
    "Vilka jobbtitlar söker du?": "Which job titles are you looking for?",
    "Skriv en per rad eller separera med komma, till exempel: Projektledare, Ekonom.": "Write one per line or separate with commas, for example: Project manager, Accountant.",
    "Var vill du jobba?": "Where do you want to work?", "📍 Välj plats…": "📍 Choose location…", "Kom igång": "Get started",
    "Byt språk": "Change language", "Appen startar om för att byta språk. Fortsätta?": "The app will restart to change the language. Continue?",
    "Starta om appen manuellt för att byta språk.": "Please restart the app manually to change the language.",
    "Välkommen! Tryck på Sök när du är redo.": "Welcome! Press Search when you're ready.",
    "Titlar": "Titles",
    'LinkedIns användarvillkor förbjuder automatisk hämtning. Nornix läser bara LinkedIns publika söksida utan inloggning och hämtar få annonser, men LinkedIn kan blockera dig när som helst, och du använder källan på eget ansvar. Aktivera ändå?': "LinkedIn's terms of use prohibit automated retrieval. Nornix only reads LinkedIn's public search page without logging in and fetches few ads, but LinkedIn can block you at any time, and you use this source at your own risk. Enable anyway?",
    'Indeed har skydd mot automatiska sökningar, så den här källan ger oftast inga annonser. Aktivera ändå?': 'Indeed has protection against automated searches, so this source usually returns no ads. Enable anyway?',
    'Jooble blockerar automatiska sökningar utan API-nyckel, så utan nyckel ger den här källan oftast inga annonser. Aktivera ändå?': 'Jooble blocks automated searches without an API key, so without a key this source usually returns no ads. Enable anyway?',
    'Hämtas via Arbetsförmedlingens öppna API (JobTech), som är gjort för just den här typen av användning. Ingen inloggning eller nyckel behövs.': "Fetched through the Swedish Public Employment Service's open API (JobTech), which is made for exactly this kind of use. No login or key is needed.",
    'Offentliga jobb': 'Public sector jobs',
    '✅ Öppet API + sida': '✅ Open API + page',
    'Annonser från kommuner, regioner och myndigheter. Bygger på samma öppna API (arbetsgivare med organisationsnummer som börjar på 2) och på Ledigajobbs lista över offentliga jobb.': "Ads from municipalities, regions and government agencies. Built on the same open API (employers whose organisation number starts with 2) and on Ledigajobb's list of public sector jobs.",
    '⚠ Läser publika sidor': '⚠ Reads public pages',
    'Det finns inget öppet API utan nyckel, så Nornix läser Ledigajobbs vanliga, publika sidor. Nornix går försiktigt fram (få anrop och svaren sparas i 10 minuter), men vi har inget tillstånd från sajten och har inte gått igenom deras villkor. Läs dem själv och använd måttligt. Du kan stänga av källan när som helst.': "There is no open API without a key, so Nornix reads Ledigajobb's ordinary public pages. Nornix is careful (few requests, and responses are kept for 10 minutes), but we have no permission from the site and have not gone through their terms. Read them yourself and use it moderately. You can turn the source off at any time.",
    '🚫 Experimentell – avstängd från början': '🚫 Experimental – off by default',
    'LinkedIns användarvillkor förbjuder automatisk hämtning. Nornix läser bara LinkedIns publika söksida utan inloggning och hämtar få annonser, men LinkedIn kan blockera dig när som helst, och du använder källan på eget ansvar. Om LinkedIn säger ifrån pausas källan i 30 minuter.': "LinkedIn's terms of use prohibit automated retrieval. Nornix only reads LinkedIn's public search page without logging in and fetches few ads, but LinkedIn can block you at any time, and you use the source at your own risk. If LinkedIn pushes back, the source is paused for 30 minutes.",
    '🚫 Experimentell – fungerar oftast inte': "🚫 Experimental – usually doesn't work",
    'Indeed har skydd mot automatiska sökningar, så den här källan ger oftast inga annonser.': 'Indeed has protection against automated searches, so this source usually returns no ads.',
    '🚫 Experimentell – kräver nyckel': '🚫 Experimental – requires a key',
    'Jooble blockerar automatiska sökningar utan API-nyckel. Med en egen gratisnyckel (som du ansöker om hos Jooble) fungerar den via Joobles officiella API.': "Jooble blocks automated searches without an API key. With your own free key (which you apply for at Jooble) it works through Jooble's official API.",
    'Egna sidor': 'My own pages',
    'ℹ Dina egna': 'ℹ Your own',
    'Sidor du själv lägger till, till exempel en kommuns jobbsida. Du ansvarar själv för att du får hämta från dem.': "Pages you add yourself, for example a municipality's job page. You are responsible for being allowed to fetch from them.",
    'Restid (Transitous)': 'Travel time (Transitous)',
    'ℹ Gratis öppen tjänst': 'ℹ Free open service',
    'Valfri funktion. Nornix frågar Transitous om restider med kollektivtrafik. Tjänsten är gjord för lätt, icke-kommersiell användning, så Nornix tar högst 250 uppslag per dygn och sparar alla svar i 30 dagar.': 'Optional feature. Nornix asks Transitous for public transport travel times. The service is made for light, non-commercial use, so Nornix makes at most 250 lookups per day and keeps all answers for 30 days.',
    'Orter (OpenStreetMap)': 'Places (OpenStreetMap)',
    'Används för att räkna avstånd från din hemort. Nornix slår upp högst en ort per sekund och sparar svaren, enligt tjänstens regler.': "Used to calculate distance from your home. Nornix looks up at most one place per second and saves the answers, following the service's rules.",
    '✅ Öppet API': '✅ Open API',
    'Nornix loggar aldrig in på något konto och skickar ingen personlig information till sajterna – bara dina sökord.': 'Nornix never logs in to any account and sends no personal information to the sites – only your search words.',
    'Svar sparas i 10 minuter, så en ny sökning med andra filter belastar inte sajterna igen.': "Responses are kept for 10 minutes, so a new search with different filters doesn't load the sites again.",
    'Antalet samtidiga anrop är begränsat per sajt, med korta pauser emellan.': 'The number of simultaneous requests is limited per site, with short pauses between them.',
    'Om en experimentell sajt säger ifrån (till exempel HTTP 403 eller 429) pausas just den källan i 30 minuter. Automatisk sökning vid start hoppar över dem helt.': 'If an experimental site pushes back (for example HTTP 403 or 429), that source is paused for 30 minutes. Automatic search at startup skips them completely.',
    'Allt du sparar – sökningar, CV-ord, ansökningar – ligger bara på din dator. CV-texten sparas inte.': 'Everything you save – searches, CV words, applications – stays on your computer only. The CV text is not saved.',
    'Du ansvarar själv för att följa varje sajts villkor. Om en sajt ber dig sluta, stäng av källan.': "You are responsible for following each site's terms. If a site asks you to stop, turn the source off.",
    'Välj vad du söker': "Choose what you're looking for",
    'Under Sök jobb i sidomenyn lägger du till jobbtitlar och väljer plats. Vill du se alla nya jobb på en plats slår du på “Sök generellt”.': 'Under Search jobs in the sidebar you add job titles and choose a location. To see all new jobs in an area, turn on “Search broadly”.',
    'Tryck på Sök': 'Press Search',
    'Nornix hämtar annonser från flera sajter samtidigt, oftast på en halv minut. Du kan avbryta när som helst.': 'Nornix fetches ads from several sites at once, usually in about half a minute. You can cancel at any time.',
    'Läs och sortera': 'Read and sort',
    'Klicka på en annonstitel (eller “Läs mer”) för hela texten. Ovanför listan kan du filtrera och sortera. NY betyder att annonsen inte fanns förra gången du sökte.': "Click an ad's title (or “Read more”) for the full text. Above the list you can filter and sort. NEW means the ad wasn't there the last time you searched.",
    'Håll koll på det du gillar': 'Keep track of what you like',
    '⭐ följer en arbetsgivare, 📋 sparar annonsen i Ansökningar och “Dölj” tar bort annonser du inte vill se (Ctrl+Z ångrar).': "⭐ follows an employer, 📋 saves the ad in Applications and “Hide” removes ads you don't want to see (Ctrl+Z undoes).",
    'Gör Nornix till din': 'Make Nornix yours',
    'Under Verktyg kan du lägga in nyckelord eller importera CV, sätta hemort och anpassa matchningen.': 'Under Tools you can add keywords or import your CV, set your home location and customize matching.',
    'Experimentell källa': 'Experimental source',
    'ℹ Källor och rättvis användning': 'ℹ Sources and fair use',
    'Källor och rättvis användning': 'Sources and fair use',
    '❓ Så funkar det': '❓ How it works',
    'Så funkar det': 'How it works',
    'Hjälp': 'Help',
    'Nornix hämtar annonser från olika sajter på olika sätt. Här ser du vad som gäller för varje källa, och hur Nornix försöker vara schysst mot dem.': 'Nornix fetches ads from different sites in different ways. Here you can see what applies to each source, and how Nornix tries to be fair to them.',
    'Så går Nornix försiktigt fram': 'How Nornix stays careful',
    'Fler filter ▾': 'More filters ▾',
    'Fler filter ▾ ({})': 'More filters ▾ ({})',
    'Färre filter ▴': 'Fewer filters ▴',
    'Återställ filter': 'Reset filters',
    'Visa fler källor ▾': 'Show more sources ▾',
    'Dölj extra källor ▴': 'Hide extra sources ▴',
    '○ ej testad · ⚠ experimentell': '○ not tested · ⚠ experimental',
    '⏸ {} pausas – sajten begränsade oss nyligen (försök igen om {} min)': '⏸ {} is paused – the site rate-limited us recently (try again in {} min)',
    'Välkommen! Så här kommer du igång': "Welcome! Here's how to get started",
    'Välj jobbtitlar och plats under Sök jobb i sidomenyn.': 'Choose job titles and a location under Search jobs in the sidebar.',
    'Tryck på Sök nya jobb längst ner i sidomenyn.': 'Press Search jobs at the bottom of the sidebar.',
    'Klicka på en annons för att läsa mer. ⭐ följer en arbetsgivare och 📋 sparar ansökan.': 'Click an ad to read more. ⭐ follows an employer and 📋 saves an application.',
    'Inga annonser hittades – prova något av detta:': 'No ads found – try one of these:',
    'Det kan bero på att få nya annonser matchar just nu.': 'It may be that few new ads match right now.',
    'Sök i 7 dagar': 'Search the last 7 days',
    'Låt titeln matcha friare': 'Let the title match more loosely',
    'Sök alla jobb på vald plats': 'Search all jobs in the chosen area',
    'Inget matchar dina filter': 'Nothing matches your filters',
    '1. Välj jobbtitlar och plats under Sök jobb i sidomenyn.': '1. Choose job titles and a location under Search jobs in the sidebar.',
    '2. Tryck på Sök nya jobb längst ner i sidomenyn.': '2. Press Search jobs at the bottom of the sidebar.',
    '3. Klicka på en annons för att läsa mer – spara, följ eller dölj den.': '3. Click an ad to read more – save, follow or hide it.',
    'Ny version av Nornix': 'New version of Nornix',
    'Nornix {} finns!': 'Nornix {} is available!',
    'Du har version {}.': 'You have version {}.',
    '⬇ Ladda ner och installera': '⬇ Download and install',
    '⬇ Öppna nedladdningssidan': '⬇ Open the download page',
    'Vad är nytt': "What's new",
    'Senare': 'Later',
    'Hoppa över den här versionen': 'Skip this version',
    '⬆ Ny version finns': '⬆ New version available',
    'Laddar ner… {} %': 'Downloading… {} %',
    'Nedladdningen misslyckades: {}': 'The download failed: {}',
    'Installationen startar – Nornix stängs och startas om automatiskt.': 'The installer is starting – Nornix will close and restart automatically.',
    'Uppdateringar': 'Updates',
    'Sök efter uppdateringar automatiskt': 'Check for updates automatically',
    'Sök efter uppdatering nu': 'Check for updates now',
    'Söker efter uppdatering…': 'Checking for updates…',
    'Du har den senaste versionen ({}).': 'You have the latest version ({}).',
    'Kunde inte kolla efter uppdatering (ingen internetanslutning?)': 'Could not check for updates (no internet connection?)',
    'Skapad av {}': 'Created by {}',
    '🌐 Webbplats och källkod': '🌐 Website and source code',
    'Det finns inga nyhetsanteckningar för den här versionen.': 'There are no release notes for this version.',
    'Nornix {} finns – tryck på ⬆ uppe till höger.': 'Nornix {} is available – press ⬆ at the top right.',
    'Distansjobb': 'Remote jobs',
    '✅ Öppna flöden': '✅ Open feeds',
    'Arbetsgivares karriärsidor som du själv lägger till (under Inställningar → Egna jobbsidor). Nornix känner igen vanliga rekryteringssystem som Teamtailor, Lever och Greenhouse och använder deras publika flöden, som är gjorda för att läsas av andra. Du ansvarar själv för att du får hämta från sidorna.': "Employers' career pages that you add yourself (under Settings → My own job pages). Nornix recognises common recruitment systems such as Teamtailor, Lever and Greenhouse and uses their public feeds, which are made to be read by others. You are responsible for being allowed to fetch from the pages.",
    'Internationella distansjobb från fyra öppna flöden (RemoteOK, Arbeitnow, Jobicy och We Work Remotely). Nornix visar bara jobb som går att göra från Sverige, länkar direkt till originalannonsen och sparar svaren i 30 minuter. Himalayas och Remotive används inte, eftersom deras villkor inte tillåter att annonserna förs vidare.': "International remote jobs from four open feeds (RemoteOK, Arbeitnow, Jobicy and We Work Remotely). Nornix only shows jobs that can be done from Sweden, links straight to the original ad and keeps the answers for 30 minutes. Himalayas and Remotive are not used, because their terms don't allow the ads to be passed on.",
    'En rad per sida: Namn | adress. Klistra in adressen till en arbetsgivares karriärsida eller jobblista. Nornix känner igen Teamtailor, Lever, Greenhouse, Workable, Ashby, SmartRecruiters, Recruitee, Personio och Varbi, samt RSS och annonsdata för Google (JSON-LD). Har arbetsgivaren en egen domän kan du skriva till exempel teamtailor:namn. Sidor som ritas av JavaScript går tyvärr inte att läsa. Använd “Testa” för att se vad som fungerar.': "One line per page: Name | address. Paste the address of an employer's career page or job list. Nornix recognises Teamtailor, Lever, Greenhouse, Workable, Ashby, SmartRecruiters, Recruitee, Personio and Varbi, as well as RSS and ad data for Google (JSON-LD). If the employer has its own domain you can write, for example, teamtailor:name. Pages drawn by JavaScript unfortunately can't be read. Use “Test” to see what works.",
    'Förslag – klicka för att lägga till:': 'Suggestions – click to add:',
    '✔ {}: {} annonser ({})': '✔ {}: {} ads ({})',
    '✖ {}: {}': '✖ {}: {}',
    'länkar (ungefärligt)': 'links (approximate)',
    'RSS (hittad på sidan)': 'RSS (found on the page)',
    '{}: Lever-sidan “{}” hittades inte': '{}: the Lever page “{}” was not found',
    '{}: Personio-sidan “{}” hittades inte': '{}: the Personio page “{}” was not found',
    '{}: Teamtailor-flödet finns inte ({})': '{}: the Teamtailor feed does not exist ({})',
}

_EN_STATIC = {k.strip(): v.strip() for k, v in EN.items() if "{}" not in k}
_EN_DYN = [(re.compile("^" + re.escape(k.strip()).replace(r"\{\}", "(.+?)") + "$", re.S), v.strip())
           for k, v in sorted(EN.items(), key=lambda kv: -len(kv[0])) if "{}" in k]
_SV = {v: k for k, v in _EN_STATIC.items()}


def T(s):
    """Översätter ett gränssnittsmeddelande (svenska är originalspråket). Okända texter lämnas som de är."""
    if LANG == "sv" or not isinstance(s, str) or not s.strip():
        return s
    core, lead, tail = s.strip(), s[:len(s) - len(s.lstrip())], s[len(s.rstrip()):]
    r = _EN_STATIC.get(core)
    if r is None:
        for rx, tpl in _EN_DYN:
            m = rx.match(core)
            if m:
                r = tpl.format(*[T(g) for g in m.groups()])
                break
    return s if r is None else lead + r + tail


def U(s):
    """Tillbaka till svenska grundvärdet (för val i rullistor som jämförs i koden)."""
    return _SV.get(s, s) if LANG == "en" else s


def resource_path(name):
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), name)

NO_CFFI_FLAG = os.path.join(APP_DIR, ".curl_cffi_misslyckades")


# ───────────────────────── Felrapport ─────────────────────────
def redact_sensitive(value):
    """Maskerar API-nycklar och andra känsliga värden innan text loggas eller exporteras."""
    text = str(value)
    try:
        key = read_credential() or _early_setting("jooble_key", "")
        if isinstance(key, str) and len(key) >= 4:
            text = text.replace(key, "[REDACTED]")
    except Exception:
        pass
    text = re.sub(r"(https?://(?:www\.)?jooble\.org/api/)[^/?\s'\"<>]+",
                  r"\1[REDACTED]", text, flags=re.I)
    text = re.sub(r"""(?i)(jooble[_ -]?key["']?\s*[:=]\s*["']?)[^,\s"']+""",
                  r"\1[REDACTED]", text)
    return text


def log_error(context, exc=None):
    try:
        details = [ "=" * 70, f"Tid: {dt.datetime.now():%Y-%m-%d %H:%M:%S}",
                    f"Var: {context}", f"System: {platform.platform()} | Python {sys.version.split()[0]}" ]
        if exc is not None:
            details.append("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(redact_sensitive("\n".join(details)) + "\n\n")
    except Exception:
        pass


set_error_handler(log_error)


def _global_hook(exc_type, exc, tb):
    log_error("Ohanterat fel (krasch)", exc)
    sys.__excepthook__(exc_type, exc, tb)


sys.excepthook = _global_hook


# ───────────────────── Installera bibliotek automatiskt ─────────────────────
def importable(mod):
    try:
        import_module(mod)
        return True
    except ImportError:
        return False


def pip_install(pkgs):
    base = [sys.executable, "-m", "pip", "install", "--quiet"]
    last = None
    for extra in ([], ["--user"], ["--break-system-packages"]):
        try:
            subprocess.check_call(base + extra + pkgs)
            return
        except Exception as e:
            last = e
    raise RuntimeError(f"Kunde inte installera {pkgs}: {last}")


def ensure_libraries():
    missing = [p for m, p in [("customtkinter", "customtkinter"), ("requests", "requests"),
                              ("bs4", "beautifulsoup4")] if not importable(m)]
    if missing:
        print("Installerar bibliotek:", ", ".join(missing))
        pip_install(missing)
    # Valfritt: curl_cffi efterliknar en webbläsare, lxml gör HTML-tolkningen ca 3-5 ggr snabbare
    for mod in ("curl_cffi", "lxml"):
        flag = os.path.join(APP_DIR, f".{mod}_misslyckades")
        if not importable(mod) and not os.path.exists(flag):
            try:
                pip_install([mod])
            except Exception as e:
                log_error(f"Valfritt bibliotek {mod} kunde inte installeras (appen fungerar ändå)", e)
                open(flag, "w").close()


try:
    if not getattr(sys, "frozen", False):  # i en färdig .exe finns allt redan med
        ensure_libraries()
    import requests
    import customtkinter as ctk
    from bs4 import BeautifulSoup
    import tkinter as tk
    from tkinter import filedialog, messagebox
    try:
        from curl_cffi import requests as cffi
    except Exception:
        cffi = None
except Exception as e:
    log_error("Start / installation av bibliotek", e)
    print("Något gick fel vid start. Se felrapport.txt")
    raise

_LIGHT_COLORS = {
    "#0f1116": "#f5f7fb",
    "#14161c": "#edf1f7",
    "#1a1d26": "#ffffff",
    "#1f2430": "#e8edf5",
    "#2a2d38": "#e2e8f0",
    "#2b3240": "#d5dde8",
    "#2b2f3a": "#cbd5e1",
    "#374151": "#475569",
    "#4b5563": "#64748b",
    "#6b7390": "#64748b",
    "#8b93a7": "#64748b",
    "#9ca3af": "#475569",
    "#c3c9d9": "#334155",
    "#e5e7eb": "#1f2937",
    "#f1f5f9": "#0f172a",
    "#4ade80": "#15803d",
    "#fbbf24": "#a16207",
    "#f87171": "#be123c",
    "#facc15": "#a16207",
    "#60a5fa": "#2563eb",
    "#16a34a": "#166534",
    "#b45309": "#92400e",
    "#b91c1c": "#991b1b",
    "#ca8a04": "#a16207",
}
_THEME_KEYS = {
    "fg_color", "bg_color", "text_color", "hover_color", "border_color",
    "button_color", "button_hover_color", "scrollbar_button_color",
    "scrollbar_button_hover_color", "progress_color", "background",
    "foreground", "activebackground", "activeforeground", "highlightbackground",
    "highlightcolor", "insertbackground", "selectbackground", "selectforeground",
    "readonlybackground", "selectcolor", "bg", "fg",
}


def _theme_value(value):
    if APPEARANCE_MODE != "light":
        return value
    if isinstance(value, tuple):
        return tuple(_theme_value(v) for v in value)
    if isinstance(value, list):
        return [_theme_value(v) for v in value]
    if isinstance(value, str):
        return _LIGHT_COLORS.get(value.lower(), value)
    return value


def _theme_kwargs(options):
    for key in _THEME_KEYS:
        if key in options:
            value = options[key]
            if APPEARANCE_MODE == "light" and key in ("activeforeground", "selectforeground") and isinstance(value, str) and value.lower() in ("#fff", "#ffffff"):
                options[key] = "#1f2937"
            else:
                options[key] = _theme_value(value)
    return options


def _tk_kw(k):
    """Translate widget text; the outer theme wrapper handles colour values."""
    for key in ("text", "placeholder_text", "title"):
        if isinstance(k.get(key), str):
            k[key] = T(k[key])
    return k


def _themed(cls):
    class Themed(cls):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **_theme_kwargs(kwargs))

        def configure(self, *args, **kwargs):
            if args and isinstance(args[0], dict):
                args = (_theme_kwargs(dict(args[0])), *args[1:])
            return super().configure(*args, **_theme_kwargs(kwargs))
    Themed.__name__ = cls.__name__
    return Themed


def _themed_tk(cls):
    class ThemedTk(cls):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **_theme_kwargs(kwargs))

        def configure(self, *args, **kwargs):
            if args and isinstance(args[0], dict):
                args = (_theme_kwargs(dict(args[0])), *args[1:])
            return super().configure(*args, **_theme_kwargs(kwargs))
    ThemedTk.__name__ = cls.__name__
    return ThemedTk


def _translating(cls):
    """Gör att alla texter som skickas till en widget översätts automatiskt (om språket är engelska)."""
    class Tr(cls):
        def __init__(self, *a, **k):
            super().__init__(*a, **_tk_kw(k))

        def configure(self, *a, **k):
            return super().configure(*a, **_tk_kw(k))
    Tr.__name__ = cls.__name__
    return Tr


def _title_tr(cls):
    class W(cls):
        def title(self, string=None):
            return super().title(T(string)) if string is not None else super().title()
    W.__name__ = cls.__name__
    return W


for _n in ("CTkLabel", "CTkButton", "CTkCheckBox", "CTkSwitch", "CTkRadioButton", "CTkEntry", "CTkInputDialog"):
    setattr(ctk, _n, _themed(_translating(getattr(ctk, _n))))
for _n in ("CTkFrame", "CTkScrollableFrame", "CTkTabview", "CTkOptionMenu",
           "CTkProgressBar", "CTkSegmentedButton", "CTkScrollbar", "CTkTextbox"):
    if hasattr(ctk, _n):
        setattr(ctk, _n, _themed(getattr(ctk, _n)))
ctk.CTk, ctk.CTkToplevel = _title_tr(ctk.CTk), _title_tr(ctk.CTkToplevel)
TkLabel, TkButton = _themed_tk(_translating(tk.Label)), _themed_tk(_translating(tk.Button))
TkFrame = _themed_tk(tk.Frame)
TkCanvas = _themed_tk(tk.Canvas)
TkText = _themed_tk(tk.Text)
TkCheckbutton = _themed_tk(tk.Checkbutton)

try:  # meddelanderutor översätts också
    for _f in ("askyesno", "showinfo", "showerror"):
        setattr(messagebox, _f, (lambda fn: (lambda title, message, **k: fn(T(title), T(message), **k)))(getattr(messagebox, _f)))
except AttributeError:
    pass

# ───────────────────────── Platser: 21 län, 290 kommuner ─────────────────────────
_LAN = {
    "Stockholms län": ("01", "Botkyrka,Danderyd,Ekerö,Haninge,Huddinge,Järfälla,Lidingö,Nacka,Norrtälje,Nykvarn,Nynäshamn,Salem,Sigtuna,Södertälje,Sollentuna,Solna,Stockholm,Sundbyberg,Täby,Tyresö,Upplands-Bro,Upplands Väsby,Vallentuna,Vaxholm,Värmdö,Österåker"),
    "Uppsala län": ("03", "Enköping,Heby,Håbo,Knivsta,Tierp,Uppsala,Älvkarleby,Östhammar"),
    "Södermanlands län": ("04", "Eskilstuna,Flen,Gnesta,Katrineholm,Nyköping,Oxelösund,Strängnäs,Trosa,Vingåker"),
    "Östergötlands län": ("05", "Boxholm,Finspång,Kinda,Linköping,Mjölby,Motala,Norrköping,Ödeshög,Söderköping,Vadstena,Valdemarsvik,Ydre,Åtvidaberg"),
    "Jönköpings län": ("06", "Aneby,Eksjö,Gislaved,Gnosjö,Habo,Jönköping,Mullsjö,Nässjö,Sävsjö,Tranås,Vaggeryd,Vetlanda,Värnamo"),
    "Kronobergs län": ("07", "Alvesta,Älmhult,Lessebo,Ljungby,Markaryd,Tingsryd,Uppvidinge,Växjö"),
    "Kalmar län": ("08", "Borgholm,Emmaboda,Hultsfred,Högsby,Kalmar,Mönsterås,Mörbylånga,Nybro,Oskarshamn,Torsås,Vimmerby,Västervik"),
    "Gotlands län": ("09", "Gotland"),
    "Blekinge län": ("10", "Karlshamn,Karlskrona,Olofström,Ronneby,Sölvesborg"),
    "Skåne län": ("12", "Bjuv,Bromölla,Burlöv,Båstad,Eslöv,Helsingborg,Hässleholm,Höganäs,Hörby,Höör,Klippan,Kristianstad,Kävlinge,Landskrona,Lomma,Lund,Malmö,Osby,Perstorp,Simrishamn,Sjöbo,Skurup,Staffanstorp,Svalöv,Svedala,Tomelilla,Trelleborg,Vellinge,Ystad,Åstorp,Ängelholm,Örkelljunga,Östra Göinge"),
    "Hallands län": ("13", "Falkenberg,Halmstad,Hylte,Kungsbacka,Laholm,Varberg"),
    "Västra Götalands län": ("14", "Ale,Alingsås,Bengtsfors,Bollebygd,Borås,Dals-Ed,Essunga,Falköping,Färgelanda,Grästorp,Gullspång,Göteborg,Götene,Herrljunga,Hjo,Härryda,Karlsborg,Kungälv,Lerum,Lidköping,Lilla Edet,Lysekil,Mariestad,Mark,Mellerud,Munkedal,Mölndal,Orust,Partille,Skara,Skövde,Sotenäs,Stenungsund,Strömstad,Svenljunga,Tanum,Tibro,Tidaholm,Tjörn,Tranemo,Trollhättan,Töreboda,Uddevalla,Ulricehamn,Vara,Vårgårda,Vänersborg,Åmål,Öckerö"),
    "Värmlands län": ("17", "Arvika,Eda,Filipstad,Forshaga,Grums,Hagfors,Hammarö,Karlstad,Kil,Kristinehamn,Munkfors,Storfors,Sunne,Säffle,Torsby,Årjäng"),
    "Örebro län": ("18", "Askersund,Degerfors,Hallsberg,Hällefors,Karlskoga,Kumla,Laxå,Lekeberg,Lindesberg,Ljusnarsberg,Nora,Örebro"),
    "Västmanlands län": ("19", "Arboga,Fagersta,Hallstahammar,Kungsör,Köping,Norberg,Sala,Skinnskatteberg,Surahammar,Västerås"),
    "Dalarnas län": ("20", "Avesta,Borlänge,Falun,Gagnef,Hedemora,Leksand,Ludvika,Malung-Sälen,Mora,Orsa,Rättvik,Smedjebacken,Säter,Vansbro,Älvdalen"),
    "Gävleborgs län": ("21", "Bollnäs,Gävle,Hofors,Hudiksvall,Ljusdal,Nordanstig,Ockelbo,Ovanåker,Sandviken,Söderhamn"),
    "Västernorrlands län": ("22", "Härnösand,Kramfors,Sollefteå,Sundsvall,Timrå,Ånge,Örnsköldsvik"),
    "Jämtlands län": ("23", "Berg,Bräcke,Härjedalen,Krokom,Ragunda,Strömsund,Åre,Östersund"),
    "Västerbottens län": ("24", "Bjurholm,Dorotea,Lycksele,Malå,Nordmaling,Norsjö,Robertsfors,Skellefteå,Sorsele,Storuman,Umeå,Vilhelmina,Vindeln,Vännäs,Åsele"),
    "Norrbottens län": ("25", "Arjeplog,Arvidsjaur,Boden,Gällivare,Haparanda,Jokkmokk,Kalix,Kiruna,Luleå,Pajala,Piteå,Älvsbyn,Överkalix,Övertorneå"),
}
LAN = {l: (c, ks.split(",")) for l, (c, ks) in _LAN.items()}
KOM2LAN = {k: l for l, (c, ks) in LAN.items() for k in ks}

# ───────────────────────── Data & hjälpfunktioner ─────────────────────────
DEFAULT_TITLES = ["HR-generalist", "HR-administratör", "HR-koordinator",
                  "Administratör", "Rekryterare", "Handläggare", "Analytiker"]
STEMS = {"hr-generalist": "hr generalist", "hr-administratör": "hr administratör",
         "hr-koordinator": "hr koordinator", "administratör": "administratör",
         "rekryterare": "rekryter", "handläggare": "handläggare", "analytiker": "analytiker"}
SOURCES = ["Arbetsförmedlingen", "JobAd Links", "Offentliga jobb", "Ledigajobb", "LinkedIn", "Indeed", "Jooble", "Egna sidor", "Distansjobb"]  # prioritetsordning
MAIN_SOURCES = ["Arbetsförmedlingen", "JobAd Links", "Offentliga jobb", "Ledigajobb"]  # visas från början
EXPERIMENTAL = ["LinkedIn", "Indeed", "Jooble"]  # av som standard, extra försiktiga
COOLDOWN_MIN = 30  # en experimentell källa som säger ifrån pausas så här länge
SOURCE_WARN = {
    "LinkedIn": "LinkedIns användarvillkor förbjuder automatisk hämtning. Nornix läser bara LinkedIns publika söksida utan inloggning och hämtar få annonser, men LinkedIn kan blockera dig när som helst, och du använder källan på eget ansvar. Aktivera ändå?",
    "Indeed": "Indeed har skydd mot automatiska sökningar, så den här källan ger oftast inga annonser. Aktivera ändå?",
    "Jooble": "Jooble blockerar automatiska sökningar utan API-nyckel, så utan nyckel ger den här källan oftast inga annonser. Aktivera ändå?",
}
SOURCE_INFO = [
    ("Arbetsförmedlingen", "✅ Öppet API", "Hämtas via Arbetsförmedlingens öppna API (JobTech), som är gjort för just den här typen av användning. Ingen inloggning eller nyckel behövs."),
    ("JobAd Links", "✅ Officiellt öppet API", "JobAd Links hämtar korta annonsuppgifter från Arbetsförmedlingens öppna samarbets-API. Det tillför omkring 30 % fler unika annonser än Platsbanken, uppdateras dagligen och länkar vidare till originalannonsen."),
    ("Offentliga jobb", "✅ Öppet API + sida", "Annonser från kommuner, regioner och myndigheter. Bygger på samma öppna API (arbetsgivare med organisationsnummer som börjar på 2) och på Ledigajobbs lista över offentliga jobb."),
    ("Ledigajobb", "⚠ Läser publika sidor", "Det finns inget öppet API utan nyckel, så Nornix läser Ledigajobbs vanliga, publika sidor. Nornix går försiktigt fram (få anrop och svaren sparas i 10 minuter), men vi har inget tillstånd från sajten och har inte gått igenom deras villkor. Läs dem själv och använd måttligt. Du kan stänga av källan när som helst."),
    ("LinkedIn", "🚫 Experimentell – avstängd från början", "LinkedIns användarvillkor förbjuder automatisk hämtning. Nornix läser bara LinkedIns publika söksida utan inloggning och hämtar få annonser, men LinkedIn kan blockera dig när som helst, och du använder källan på eget ansvar. Om LinkedIn säger ifrån pausas källan i 30 minuter."),
    ("Indeed", "🚫 Experimentell – fungerar oftast inte", "Indeed har skydd mot automatiska sökningar, så den här källan ger oftast inga annonser."),
    ("Jooble", "🚫 Experimentell – kräver nyckel", "Jooble blockerar automatiska sökningar utan API-nyckel. Med en egen gratisnyckel (som du ansöker om hos Jooble) fungerar den via Joobles officiella API."),
    ("Egna sidor", "✅ Öppna flöden", "Arbetsgivares karriärsidor som du själv lägger till (under Inställningar → Egna jobbsidor). Nornix känner igen vanliga rekryteringssystem som Teamtailor, Lever och Greenhouse och använder deras publika flöden, som är gjorda för att läsas av andra. Du ansvarar själv för att du får hämta från sidorna."),
    ("Distansjobb", "✅ Öppna flöden", "Internationella distansjobb från fyra öppna flöden (RemoteOK, Arbeitnow, Jobicy och We Work Remotely). Nornix visar bara jobb som går att göra från Sverige, länkar direkt till originalannonsen och sparar svaren i 30 minuter. Himalayas och Remotive används inte, eftersom deras villkor inte tillåter att annonserna förs vidare."),
    ("Restid (Transitous)", "ℹ Gratis öppen tjänst", "Valfri funktion. Nornix frågar Transitous om restider med kollektivtrafik. Tjänsten är gjord för lätt, icke-kommersiell användning, så Nornix tar högst 250 uppslag per dygn och sparar alla svar i 30 dagar."),
    ("Orter (OpenStreetMap)", "ℹ Gratis öppen tjänst", "Används för att räkna avstånd från din hemort. Nornix slår upp högst en ort per sekund och sparar svaren, enligt tjänstens regler."),
]
FAIR_USE = [
    "Nornix loggar aldrig in på något konto och skickar ingen personlig information till sajterna – bara dina sökord.",
    "Svar sparas i 10 minuter, så en ny sökning med andra filter belastar inte sajterna igen.",
    "Antalet samtidiga anrop är begränsat per sajt, med korta pauser emellan.",
    "Om en experimentell sajt säger ifrån (till exempel HTTP 403 eller 429) pausas just den källan i 30 minuter. Automatisk sökning vid start hoppar över dem helt.",
    "Allt du sparar – sökningar, CV-ord, ansökningar – ligger bara på din dator. CV-texten sparas inte.",
    "Du ansvarar själv för att följa varje sajts villkor. Om en sajt ber dig sluta, stäng av källan.",
]
HELP_STEPS = [
    ("Välj vad du söker", "Under Sök jobb i sidomenyn lägger du till jobbtitlar och väljer plats. Vill du se alla nya jobb på en plats slår du på “Sök generellt”."),
    ("Tryck på Sök", "Nornix hämtar annonser från flera sajter samtidigt, oftast på en halv minut. Du kan avbryta när som helst."),
    ("Läs och sortera", "Klicka på en annonstitel (eller “Läs mer”) för hela texten. Ovanför listan kan du filtrera och sortera. NY betyder att annonsen inte fanns förra gången du sökte."),
    ("Håll koll på det du gillar", "⭐ följer en arbetsgivare, 📋 sparar annonsen i Ansökningar och “Dölj” tar bort annonser du inte vill se (Ctrl+Z ångrar)."),
    ("Gör Nornix till din", "Under Verktyg kan du lägga in nyckelord eller importera CV, sätta hemort och anpassa matchningen."),
]

BADGE = {"Arbetsförmedlingen": "#2563eb", "JobAd Links": "#0f766e", "Offentliga jobb": "#be185d", "Indeed": "#7c3aed", "Ledigajobb": "#059669",
         "Jooble": "#d97706", "LinkedIn": "#0a66c2", "Egna sidor": "#0ea5e9", "Distansjobb": "#0d9488"}
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
           "Accept-Language": "sv-SE,sv;q=0.9,en;q=0.6"}
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr maj jun jul aug sep okt nov dec".split())}


class Blocked(RuntimeError):
    """Sajten blockerar oss – hoppa över resten av sökningarna mot den."""


@lru_cache(maxsize=50000)
def norm(s):
    return re.sub(r"\s+", " ", (s or "").lower().replace("-", " ").replace("/", " ").replace(",", " ")).strip()


def slugify(t):
    return re.sub(r"\s+", "-", t.strip().lower())


def lan_stem(l):
    s = norm(l.replace(" län", ""))
    return s[:-1] if s.endswith("s") else s


def analyse(sel):
    """Hela län som är valda + enskilda kommuner utanför dessa."""
    sel = set(sel)
    full = [l for l, (c, ks) in LAN.items() if set(ks) <= sel]
    rest = sorted(k for k in sel if KOM2LAN[k] not in full)
    return full, rest


def matches(j, title):
    if not title:  # generell sökning
        return True
    stem = STEMS.get(title.strip().lower(), norm(title))
    return stem in norm(j["title"] + " " + j["tags"])  # tags används bara av Ledigajobb


def make_loc_filter(full, rest):
    """Bygger en snabb platsfilter-funktion en gång per sökning."""
    if not full and not rest:
        return lambda j: True
    codes = {LAN[l][0] for l in full}
    kom = {norm(k) for k in rest} | {norm(k) for l in full for k in LAN[l][1]}
    stems = tuple(lan_stem(l) for l in full)

    def ok(j):
        if not j["place"] and j["source"] == "Egna sidor":
            return True  # egna sidor saknar ofta ort – går inte att avgöra
        if j.get("lan") and j["lan"] in codes:
            return True
        for p in re.split(r"[,/·|]", j["place"]):
            p = norm(p)
            if p in kom or (stems and p.startswith(stems)):
                return True
        return False
    return ok


def in_window(j, cutoff):
    d = j["date"]
    if d is None:
        return None
    return d.date() >= cutoff.date() if j["date_only"] else d >= cutoff


def parse_date(s):
    """Tolkar ISO-datum utan att kapa tidszon eller millisekunder; returnerar lokal naiv tid."""
    if not s:
        return None
    try:
        value = str(s).strip()
        if value.endswith(("Z", "z")):
            value = value[:-1] + "+00:00"
        parsed = dt.datetime.fromisoformat(value)
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone().replace(tzinfo=None)
        return parsed
    except (TypeError, ValueError, OverflowError):
        return None


def age_text(j):
    d = j["date"]
    if d is None:
        return j["note"] or "Datum okänt"
    if j["date_only"]:
        n = (dt.date.today() - d.date()).days
        return "Idag" if n <= 0 else "Igår" if n == 1 else f"{n} dygn sedan"
    secs = (dt.datetime.now() - d).total_seconds()
    if secs < 3600:
        return f"för {max(1, int(secs // 60))} min sedan"
    if secs < 86400:
        return f"för {int(secs // 3600)} tim sedan"
    return f"för {int(secs // 86400)} dygn sedan"


def deadline_days(j):
    d = (j.get("det") or {}).get("deadline")
    return None if d is None else (d.date() - dt.date.today()).days


def deadline_label(days):
    if days is None:
        return None
    return "Utgången" if days < 0 else "Sista dag idag" if days == 0 else f"{days} d kvar"


def emp_kind(j):
    """Anställningsform: fungerar fullt ut för AF-annonser, 'Vikariat' hittas även via rubriken på alla sajter."""
    det = j.get("det") or {}
    e, du, t = norm(det.get("emp", "")), norm(det.get("duration", "")), norm(j.get("title", ""))
    if "vikariat" in e or "vikariat" in t:
        return "Vikariat"
    if "behov" in e or "timanställ" in e or "timanställ" in t:
        return "Behov"
    if "sommar" in e or "feriejobb" in e or "sommarjobb" in t:
        return "Sommar"
    if "tillsvidare" in du:
        return "Tillsvidare"
    return "Tidsbegränsad" if du else None


def hours_kind(j):
    det = j.get("det") or {}
    h = norm(det.get("hours", ""))
    if "heltid" in h:
        return "Heltid"
    if "deltid" in h:
        return "Deltid"
    mx = (det.get("scope") or (None, None))[1]
    return None if not mx else ("Heltid" if mx >= 100 else "Deltid")


def ago(iso):
    try:
        secs = (dt.datetime.now() - dt.datetime.fromisoformat(iso)).total_seconds()
    except Exception:
        return "okänt"
    if secs < 90:
        return "nyss"
    if secs < 3600:
        return f"{int(secs // 60)} min sedan"
    if secs < 86400:
        return f"{int(secs // 3600)} tim sedan"
    return f"{int(secs // 86400)} d sedan"


HYBRID_RX = re.compile(r"hybrid|delvis (?:på )?distans|(?:några|\d) dagar(?: i veckan)? (?:på distans|hemifrån)|flexibel(?:t)? arbetsplats|partly remote|part[- ]remote|"
                       r"möjlighet (?:till |att )?(?:distansarbete|(?:arbeta|jobba) (?:på distans|hemifrån))|distansarbete|på distans|hemarbete|(?:arbeta|jobba) hemifrån", re.I)
REMOTE_RX = re.compile(r"distansjobb|helt på distans|100 ?% ?(?:på )?distans|\bfully remote\b|\b100 ?% remote\b|\bremote\b|work from home|(?:arbeta|jobba) helt hemifrån|helt remote", re.I)


def work_mode(j):
    """Distans / Hybrid utifrån annonsens text (uppskattning – bygger på ord i rubrik, utdrag och annonstext)."""
    text = " ".join((j["title"], j["snippet"], j["tags"], (j.get("det") or {}).get("text") or ""))
    if REMOTE_RX.search(text) and not re.search("hybrid", text, re.I):
        return "Distans"
    return "Hybrid" if HYBRID_RX.search(text) else None


def job(title, company, place, date, url, source, snippet="", **kw):
    d = dict(title=" ".join((title or "").split()), company=(company or "").strip(),
             place=(place or "").strip(), date=date, url=url, source=source,
             snippet=(snippet or "").strip(), note="", tags="", lan="", date_only=False, public=False, det={}, geo=None, km=None)
    d.update(kw)
    return d


# ───────────────────────── Nätverk & cache ─────────────────────────
_tls = threading.local()
_CACHE, _CLOCK = {}, threading.Lock()
_CACHE_LOCKS = {}
PARSER = "lxml" if importable("lxml") else "html.parser"
AF_URL = "https://jobsearch.api.jobtechdev.se/search"


class NoPage(RuntimeError):
    pass


def soup_of(text):
    return BeautifulSoup(text, PARSER)


def http():
    """En requests-session per tråd (återanvänder anslutningar = snabbare)."""
    if not hasattr(_tls, "s"):
        _tls.s = requests.Session()
        _tls.s.headers.update(HEADERS)
    return _tls.s


def fetch(url, params=None):
    """GET som efterliknar en riktig webbläsare om curl_cffi finns."""
    if cffi:
        if not hasattr(_tls, "c"):
            _tls.c = cffi.Session(impersonate="chrome")
        return _tls.c.get(url, params=params, headers={"Accept-Language": HEADERS["Accept-Language"]}, timeout=20)
    return http().get(url, params=params, timeout=(6, 20))


def check(r, name):
    if r.status_code in (401, 403, 429):
        raise Blocked(f"{name} blockerar automatiska sökningar (HTTP {r.status_code})")
    r.raise_for_status()


def cached(key, fn, ttl=600):
    """Minnescache med per-nyckel-lås: identiska samtidiga anrop gör bara en hämtning."""
    with _CLOCK:
        key_lock = _CACHE_LOCKS.setdefault(key, threading.Lock())
    with key_lock:
        now = time.monotonic()
        with _CLOCK:
            hit = _CACHE.get(key)
            if hit and now - hit[0] < ttl:
                return [dict(j) for j in hit[1]]
            if hit:
                _CACHE.pop(key, None)
        val = fn()
        now = time.monotonic()
        with _CLOCK:
            _CACHE[key] = (now, val)
            # Bound long-running sessions without evicting still-fresh source results.
            if len(_CACHE) > 400:
                expired = [k for k, (stamp, _) in _CACHE.items() if now - stamp > 3600]
                for old_key in expired:
                    _CACHE.pop(old_key, None)
                if len(_CACHE) > 600:
                    oldest = sorted(_CACHE, key=lambda k: _CACHE[k][0])[:len(_CACHE) - 500]
                    for old_key in oldest:
                        _CACHE.pop(old_key, None)
        return [dict(j) for j in val]


# ───────────────────────── Källor ─────────────────────────
STAGES = ["Intressant", "Ansökt", "Intervju", "Erbjudande", "Avslag", "Ej aktuell"]
STAGE_COLOR = {"Intressant": "#2563eb", "Ansökt": "#0e7490", "Intervju": "#7c3aed", "Erbjudande": "#16a34a", "Avslag": "#991b1b", "Ej aktuell": "#4b5563"}
COLUMNS = [("Intressant", ["Intressant"]), ("Ansökt", ["Ansökt"]), ("Intervju", ["Intervju"]), ("Erbjudande", ["Erbjudande"]), ("Avslutade", ["Avslag", "Ej aktuell"])]
STOP = set("""till och i för med på av en som hos söker sökes vi ett att din du är den det de om från eller inom m/f mf kvinna man
 sökes vill ska kan har var vår våra oss dig dina nya ny tjänst tjänster jobb arbete arbetar samt även mer""".split())


def iso_today():
    return dt.date.today().isoformat()


def days_to(iso):
    try:
        return (dt.date.fromisoformat(iso) - dt.date.today()).days
    except Exception:
        return None


def haversine(a, b):
    from math import radians, sin, cos, asin, sqrt
    la1, lo1, la2, lo2 = map(radians, (a[0], a[1], b[0], b[1]))
    h = sin((la2 - la1) / 2) ** 2 + cos(la1) * cos(la2) * sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(h))


def geocode(text):
    """Slår upp koordinater via OpenStreetMaps Nominatim (max 1 anrop/sek, svaren cachas på disk)."""
    r = requests.get("https://nominatim.openstreetmap.org/search",
                     params={"q": text, "format": "json", "limit": 1, "countrycodes": "se"},
                     headers={"User-Agent": "Nornix/1.0 (personligt bruk)", "Accept-Language": "sv"}, timeout=15)
    r.raise_for_status()
    d = r.json()
    return [float(d[0]["lat"]), float(d[0]["lon"])] if d else None


def job_dedupe_keys(j):
    """Dubblettnycklar: annonslänk först, därefter titel + arbetsgivare + ort."""
    keys = []
    url = (j.get("url") or "").strip()
    if url:
        try:
            parsed = urlparse(url)
            if parsed.scheme and parsed.netloc:
                url = parsed._replace(netloc=parsed.netloc.lower(), fragment="").geturl().rstrip("/")
            else:
                url = url.split("#", 1)[0].rstrip("/")
        except Exception:
            url = url.split("#", 1)[0].rstrip("/")
        if url:
            # En konkret annonslänk väger tyngre än liknande titel/företag.
            return [("url", url)]
    title, company = norm(j.get("title", "")), norm(j.get("company", ""))
    if title and company:
        return [("company", title, company, place_key(j))]
    return []


def place_key(j):
    return norm((j.get("place") or "").split(",")[0])


def af_geo(ad):
    co = ad.get("coordinates")  # Arbetsförmedlingen anger [lon, lat] när den finns
    if isinstance(co, (list, tuple)) and len(co) >= 2 and co[0] is not None and co[1] is not None:
        return (float(co[1]), float(co[0]))
    return None


def af_details(h):
    """Plockar ut detaljer ur Arbetsförmedlingens annons (fulltext, sista ansökningsdag, anställningsform …)."""
    g = lambda k: h.get(k) or {}
    lab = lambda k: g(k).get("label") or ""
    sw, ad = g("scope_of_work"), g("application_details")
    return {"text": (g("description").get("text") or "")[:8000],
            "deadline": parse_date(h.get("application_deadline")),
            "emp": lab("employment_type"), "hours": lab("working_hours_type"), "duration": lab("duration"),
            "scope": (sw.get("min"), sw.get("max")), "salary": h.get("salary_description") or lab("salary_type"),
            "license": bool(h.get("driving_license_required")), "occupation": lab("occupation"),
            "apply_url": ad.get("url") or "", "apply_email": ad.get("email") or "", "apply_info": ad.get("information") or "",
            "ref": ad.get("reference") or "", "vacancies": h.get("number_of_vacancies")}


def af_fetch(q, a):
    base = {"published-after": a["cutoff"].strftime("%Y-%m-%dT%H:%M:%S"), "limit": 100, "sort": "pubdate-desc"}
    if q:
        base["q"] = q
    if a["regions"] and not a.get("remote_any"):
        base["region"] = a["regions"]
    hdr = {**HEADERS, "accept": "application/json"}

    def page(off):
        r = http().get(AF_URL, params=dict(base, offset=off), headers=hdr, timeout=(6, 25))
        if r.status_code == 400 and "region" in base:  # länsfilter nekades -> filtrera lokalt istället
            base.pop("region", None)
            r = http().get(AF_URL, params=dict(base, offset=off), headers=hdr, timeout=(6, 25))
        r.raise_for_status()
        return r.json()

    datas = [page(0)]
    total = (datas[0].get("total") or {}).get("value", 0)
    offs = list(range(100, min(total, 2000), 100))  # API:t ger max ca 2000 träffar (nyast först)
    if offs:
        with ThreadPoolExecutor(4) as ex:  # resterande sidor hämtas parallellt
            datas += list(ex.map(page, offs))
    out = []
    for data in datas:
        for h in data.get("hits", []):
            emp = h.get("employer") or {}
            ad = h.get("workplace_address") or {}
            url = h.get("webpage_url") or (h.get("application_details") or {}).get("url") or ""
            out.append(job(h.get("headline"), emp.get("name"), ad.get("municipality") or ad.get("region"),
                           parse_date(h.get("publication_date")), url, "Arbetsförmedlingen",
                           ((h.get("description") or {}).get("text") or "")[:220].replace("\n", " "),
                           lan=str(ad.get("region_code") or ""),
                           public=str(emp.get("organization_number") or "").startswith("2"), det=af_details(h), geo=af_geo(ad)))
    return out


def search_af(q, a, public_only=False):
    """Arbetsförmedlingen – öppna JobTech JobSearch-API:t. Tomt sökord = alla. public_only = offentliga arbetsgivare
    (organisationsnummer som börjar på 2 = stat, region, kommun)."""
    raw = cached(("af", q, a["hours"], tuple(a["regions"]), bool(a.get("remote_any"))), lambda: af_fetch(q, a))
    if not public_only:
        return raw
    out = [j for j in raw if j["public"]]
    for j in out:
        j["source"] = "Offentliga jobb"
    return out


def _jobadlink_text(value):
    if isinstance(value, dict):
        for key in ("name", "label", "preferred_label", "value", "text", "city", "municipality", "region"):
            if value.get(key) not in (None, ""):
                return _jobadlink_text(value[key])
        return ""
    if isinstance(value, (list, tuple)):
        return ", ".join(x for x in (_jobadlink_text(v) for v in value) if x)
    return " ".join(str(value).split()) if value is not None else ""


def jobadlink_job(item):
    """Normaliserar en länkad annons utan att anta att externa fält innehåller full annonstext."""
    if not isinstance(item, dict):
        return None
    data = item.get("_source") if isinstance(item.get("_source"), dict) else item
    data = data.get("ad") if isinstance(data.get("ad"), dict) else data.get("job_ad") if isinstance(data.get("job_ad"), dict) else data
    title = _jobadlink_text(data.get("headline") or data.get("title") or data.get("job_title"))
    employer = data.get("employer") or data.get("company") or data.get("employer_name") or ""
    company = _jobadlink_text(employer)
    address = data.get("workplace_address") or data.get("location") or data.get("address") or {}
    place = _jobadlink_text(address)
    if isinstance(address, dict):
        place = _jobadlink_text(address.get("municipality") or address.get("city") or address.get("region") or address.get("country") or address)
    date_value = data.get("publication_date") or data.get("published_at") or data.get("published") or data.get("date_posted")
    if isinstance(date_value, (int, float)):
        date = dt.datetime.fromtimestamp(date_value / 1000 if date_value > 10_000_000_000 else date_value)
    else:
        date = any_date(date_value)
    description = data.get("description") or data.get("summary") or data.get("snippet") or ""
    if isinstance(description, dict):
        description = description.get("text") or description.get("value") or ""
    description = BeautifulSoup(str(description), "html.parser").get_text(" ", strip=True)
    url = (data.get("webpage_url") or data.get("original_url") or data.get("source_url")
           or data.get("ad_url") or data.get("url") or data.get("link") or "")
    if isinstance(url, dict):
        url = url.get("url") or url.get("href") or url.get("link") or ""
    parsed_url = urlparse(str(url).strip())
    if parsed_url.scheme.lower() not in ("http", "https") or not parsed_url.netloc:
        url = ""
    if not url:
        links = data.get("source_links") or data.get("links") or data.get("sources") or []
        if isinstance(links, dict):
            if any(key in links for key in ("url", "href", "link", "webpage_url")):
                links = [links]
            else:
                links = list(links.values())
        if not isinstance(links, (list, tuple)):
            links = [links]
        for link in links:
            candidate = (link.get("url") or link.get("href") or link.get("link") or link.get("webpage_url")
                         if isinstance(link, dict) else link)
            if not isinstance(candidate, str):
                continue
            candidate = candidate.strip()
            parsed_candidate = urlparse(candidate)
            if parsed_candidate.scheme.lower() in ("http", "https") and parsed_candidate.netloc:
                url = candidate
                break
    url = str(url).strip()
    if not title or not url:
        return None
    parsed_url = urlparse(url)
    if parsed_url.scheme.lower() not in ("http", "https") or not parsed_url.netloc:
        return None
    return job(title, company, place, date, url, "JobAd Links", description[:220],
               date_only=True, det={"text": description[:8000]} if description else {})


def jobadlinks_fetch(q, a):
    """Söker i JobAd Links; resultatet är metadata och länkar till originalannonserna."""
    base = "https://links.api.jobtechdev.se/joblinks"
    locations = a.get("locs") or []
    # När ett fåtal orter är valda läggs orten till i fritexten. Det gör att
    # de första 300 träffarna inte domineras av andra delar av landet.
    queries = [f"{q} {loc.split(',')[0]}".strip() for loc in locations] if locations else [q]
    out, seen = [], set()
    for query in dict.fromkeys(queries):
        for offset in (0, 100, 200):
            params = {"offset": offset, "limit": 100, "sort": "pubdate-desc"}
            if query:
                params["q"] = query
            cutoff = a.get("cutoff")
            if cutoff:
                params["published-after"] = cutoff.strftime("%Y-%m-%dT%H:%M:%S")
            r = fetch(base, params=params)
            check(r, "JobAd Links")
            data = r.json()
            hits = data.get("hits") or data.get("results") or data.get("joblinks") or []
            if isinstance(hits, dict):
                hits = hits.get("hits") or hits.get("items") or []
            if not isinstance(hits, list):
                raise RuntimeError("JobAd Links: oväntat svarsformat")
            for hit in hits:
                item = jobadlink_job(hit)
                if item and item["url"] not in seen:
                    seen.add(item["url"])
                    out.append(item)
            total = data.get("total")
            total = total.get("value") if isinstance(total, dict) else total
            if not hits or len(hits) < 100 or (isinstance(total, int) and offset + 100 >= total):
                break
            time.sleep(0.15)
    return out


def search_jobadlinks(q, a):
    locations = tuple(sorted(a.get("locs") or []))
    return cached(("jobadlinks", norm(q), a["hours"], locations),
                  lambda: jobadlinks_fetch(q, a), ttl=900)


def li_fetch(q, hours, loc):
    out = []
    url = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
    for start in range(0, 50, 25):
        params = {"location": loc, "f_TPR": f"r{hours * 3600}", "sortBy": "DD", "start": start}
        if q:
            params["keywords"] = q
        r = fetch(url, params=params)
        if r.status_code == 429:  # för många förfrågningar – vänta och försök en gång till
            time.sleep(5)
            r = fetch(url, params=params)
        if r.status_code != 200:
            if start == 0:
                raise Blocked(f"LinkedIn svarade HTTP {r.status_code} (begränsar eller blockerar – vänta en stund)")
            break
        n = 0
        for li in soup_of(r.text).select("li"):
            an = li.select_one("a.base-card__full-link, a[href*='/jobs/view/']")
            ti = li.select_one(".base-search-card__title")
            if not an or not ti:
                continue
            n += 1
            co = li.select_one(".base-search-card__subtitle")
            lo = li.select_one(".job-search-card__location")
            tm = li.select_one("time")
            out.append(job(ti.get_text(), co.get_text(strip=True) if co else "", lo.get_text(strip=True) if lo else "",
                           parse_date(tm.get("datetime")) if tm else None, an["href"].split("?")[0], "LinkedIn",
                           date_only=True))
        if n < 15:  # sista sidan – ingen idé att be om fler
            break
        time.sleep(1.2)
    return out


def search_linkedin(q, a):
    """LinkedIns publika 'gäst'-endpoint (ingen inloggning). Tomt sökord = alla jobb."""
    out = []
    for loc in a["locs"] or ["Sweden"]:
        out += cached(("li", q, a["hours"], loc), lambda loc=loc: li_fetch(q, a["hours"], loc))
    return out


def lj_date(text):
    t = text.lower()
    today = dt.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    if re.search(r"\bidag\b", t):
        return today
    if re.search(r"\bigår\b", t):
        return today - dt.timedelta(days=1)
    m = re.search(r"\b(\d{1,2})\s+(jan|feb|mar|apr|maj|jun|jul|aug|sep|okt|nov|dec)", t)
    if m:
        try:
            d = dt.datetime(today.year, MONTHS[m.group(2)], int(m.group(1)))
            return d.replace(year=today.year - 1) if d > today else d
        except ValueError:
            return None
    return None


def lj_cards(soup, seen, public=False):
    out = []
    for an in soup.find_all("a", href=True):
        href = urljoin("https://ledigajobb.se", an["href"])
        if "/jobb/" not in href or href in seen:
            continue
        seen.add(href)
        card = an
        for _ in range(8):  # klättra till det minsta element som bara rymmer ett jobb
            par = card.parent
            if par is None:
                break
            hrefs = {urljoin("https://ledigajobb.se", x["href"]) for x in par.find_all("a", href=True) if "/jobb/" in x["href"]}
            if len(hrefs) > 1:
                break
            card = par
        title = next((" ".join(x.get_text().split()) for x in card.find_all("a", href=True)
                      if "/jobb/" in x["href"] and x.get_text(strip=True)), "")
        if not title:
            continue
        strings = [s for s in card.stripped_strings if s not in ("Läst", "Bevaka jobb", "Ansök utan CV", "Ny")]
        rest = strings[strings.index(title) + 1:] if title in strings else strings[1:]
        city = next((x.get_text(strip=True) for x in card.find_all("a", href=True)
                     if ("cs=" in x["href"] or "/pr/" in x["href"]) and x.get_text(strip=True)), "")
        company = re.sub(r"\bAnnons\b", "", rest[0]).strip() if rest else ""
        h = len(company) // 2
        if h and company[:h].strip() == company[h:].strip():
            company = company[:h].strip()
        tags = " ".join(s for s in rest[1:] if s not in (city, company, rest[0], "Annons") and lj_date(s) is None)
        out.append(job(title, company, city, lj_date(" ".join(rest)), href, "Ledigajobb",
                       date_only=True, tags=tags, public=public))
    return out


def lj_crawl(a, urlfn, public=False, max_pages=40, date_sorted=True):
    """Läser listsidor – 3 åt gången parallellt – tills annonserna blir äldre än tidsfönstret."""
    out, seen, page = [], set(), 1
    while page <= max_pages:
        pages = [1] if page == 1 else list(range(page, min(page + 3, max_pages + 1)))
        with ThreadPoolExecutor(len(pages)) as ex:
            rs = list(ex.map(lambda p: fetch(urlfn(p)), pages))
        stop = False
        for p, r in zip(pages, rs):
            if r.status_code == 404:
                if p == 1:
                    raise NoPage(f"Ledigajobb: sidan finns inte ({urlfn(1)})")
                stop = True
                break
            check(r, "Ledigajobb")
            cards = lj_cards(soup_of(r.text), seen, public)
            out += cards
            dated = [c["date"] for c in cards if c["date"]]
            old = [d for d in dated if d.date() < a["cutoff"].date()]
            if not cards or (date_sorted and len(dated) >= 5 and len(old) / len(dated) >= 0.8):
                stop = True
                break
        if stop:
            break
        page = pages[-1] + 1
    return out


def lj_bulk(a, key, urlfn, public=False, max_pages=40):
    with a["_locks"].setdefault(key, threading.Lock()):  # två trådar ska inte läsa samma lista samtidigt
        return cached(("lj", key, a["hours"]), lambda: lj_crawl(a, urlfn, public, max_pages))


def lj_general(a, public=False):
    """Alla senaste annonser: offentliga listan, valda orter (max 12 kommuner) eller hela landet."""
    if public:
        return lj_bulk(a, "pub", lambda p: f"https://ledigajobb.se/offentliga-jobb/{p}?cat=Public", True)
    if 0 < len(a["rest"]) <= 12 and not a["full"] and not a.get("remote_any"):
        out = []
        for k in a["rest"]:
            slug = quote(k.lower().replace(" ", "-"))
            try:
                out += lj_bulk(a, "ort:" + k, lambda p, slug=slug: f"https://ledigajobb.se/lediga-jobb/{slug}" + ("" if p == 1 else f"/{p}"), False, 15)
            except Blocked:
                raise
            except Exception as e:
                log_error(f"Ledigajobb ort {k}", e)
        return out
    return lj_bulk(a, "alla", lambda p: "https://ledigajobb.se/lediga-jobb" + ("" if p == 1 else f"/{p}"))


def search_ledigajobb(q, a):
    """Ledigajobb. Med titel: yrkessida (/pr/<yrke>-jobb), annars alla senaste annonser filtrerade på titel/taggar."""
    if not q:
        return lj_general(a)
    base = f"https://ledigajobb.se/pr/{quote(slugify(q))}-jobb"
    try:
        return cached(("ljp", q, a["hours"]), lambda: lj_crawl(
            a, lambda p: base + ("" if p == 1 else f"/{p}"), False, 5, False))
    except NoPage:  # ingen yrkessida för titeln
        return [j for j in lj_general(a) if matches(j, q)]


def search_public(q, a):
    """Offentliga jobb: kommuner, regioner och myndigheter (AF:s offentliga arbetsgivare + Ledigajobbs offentliga lista)."""
    out = search_af(q, a, public_only=True)
    try:
        for j in lj_general(a, public=True):
            if matches(j, q):
                j["source"] = "Offentliga jobb"
                out.append(j)
    except Exception as e:
        log_error("Offentliga jobb via Ledigajobb (AF-delen fungerade ändå)", e)
    return out


def search_indeed(q, a):
    days = max(1, -(-a["hours"] // 24))
    out = []
    for loc in [x.split(",")[0] for x in a["locs"]] or [""]:
        r = fetch("https://se.indeed.com/jobs", params={"q": q, "l": loc, "fromage": days, "sort": "date"})
        check(r, "Indeed")
        for card in soup_of(r.text).select("div.job_seen_beacon, li div.cardOutline"):
            an = card.select_one("h2 a")
            if not an:
                continue
            jk = an.get("data-jk") or ""
            href = f"https://se.indeed.com/viewjob?jk={jk}" if jk else urljoin("https://se.indeed.com", an.get("href", ""))
            co = card.select_one('[data-testid="company-name"]')
            lo = card.select_one('[data-testid="text-location"]')
            out.append(job(an.get_text(" "), co.get_text() if co else "", lo.get_text() if lo else "",
                           None, href, "Indeed", note=f"Senaste {days} dygnen"))
    if not out:
        raise Blocked("Indeed gav inga annonser (troligen bot-skydd)")
    return out


def search_jooble(q, a):
    if a["jooble_key"]:
        out = []
        for loc in [x.split(",")[0] for x in a["locs"]] or ["Sverige"]:
            r = requests.post(f"https://jooble.org/api/{a['jooble_key']}",
                              json={"keywords": q, "location": loc, "page": "1"}, timeout=20)
            r.raise_for_status()
            for j in r.json().get("jobs", []):
                out.append(job(BeautifulSoup(j.get("title", ""), "html.parser").get_text(), j.get("company"),
                               j.get("location"), parse_date(j.get("updated")), j.get("link"), "Jooble",
                               BeautifulSoup(j.get("snippet", ""), "html.parser").get_text()[:220]))
        return out
    if not q:
        raise Blocked("Jooble kräver API-nyckel för generell sökning")
    r = fetch(f"https://se.jooble.org/jobb-{quote(slugify(q))}")
    check(r, "Jooble")
    stem = STEMS.get(q.lower(), norm(q))
    seen, out = set(), []
    for an in soup_of(r.text).find_all("a", href=True):
        text = " ".join(an.get_text(" ").split())
        link = urljoin("https://se.jooble.org", an["href"])
        if 8 < len(text) < 160 and stem in norm(text) and link not in seen:
            seen.add(link)
            out.append(job(text, "", "", None, link, "Jooble", note="Datum okänt"))
    if not out:
        raise Blocked("Jooble gav inga annonser utan API-nyckel (troligen bot-skydd)")
    return out


FUNCS = {"Arbetsförmedlingen": search_af, "JobAd Links": search_jobadlinks, "Offentliga jobb": search_public, "Ledigajobb": search_ledigajobb,
         "LinkedIn": search_linkedin, "Indeed": search_indeed, "Jooble": search_jooble}
WORKERS = {"Arbetsförmedlingen": 4, "JobAd Links": 2, "Offentliga jobb": 2, "Ledigajobb": 2, "LinkedIn": 1, "Indeed": 1, "Jooble": 1}
BROWSER_URL = {  # för sajter som blockerar: öppna samma sökning i din egen webbläsare
    "Arbetsförmedlingen": lambda t, a: f"https://arbetsformedlingen.se/platsbanken/annonser?q={quote_plus(t)}",
    "JobAd Links": lambda t, a: "https://links.api.jobtechdev.se/",
    "Offentliga jobb": lambda t, a: "https://ledigajobb.se/offentliga-jobb/1?cat=Public",
    "Ledigajobb": lambda t, a: f"https://ledigajobb.se/pr/{quote(slugify(t))}-jobb" if t else "https://ledigajobb.se/lediga-jobb",
    "LinkedIn": lambda t, a: f"https://www.linkedin.com/jobs/search/?keywords={quote_plus(t)}&location=Sweden&f_TPR=r{a['hours'] * 3600}&sortBy=DD",
    "Indeed": lambda t, a: f"https://se.indeed.com/jobs?q={quote_plus(t)}&fromage={max(1, -(-a['hours'] // 24))}&sort=date",
    "Jooble": lambda t, a: f"https://se.jooble.org/jobb-{quote(slugify(t))}" if t else "https://se.jooble.org/",
}


JOB_HINT = re.compile(r"(jobb|jobs?\b|annons|vakans|lediga|rekryt|career|karri|varbi|reachmee|jobylon|teamtailor|recruit|tjanst|tjänst|position|ansok|ansök)", re.I)
NAV_TEXT = {"lediga jobb", "jobba hos oss", "karriär", "läs mer", "ansök", "ansök nu", "alla jobb", "visa alla", "jobb", "sök jobb", "till jobbsidan"}


def any_date(s):
    if not s:
        return None
    d = parse_date(s)
    if d:
        return d
    try:
        x = parsedate_to_datetime(s)
        return x.astimezone().replace(tzinfo=None) if x.tzinfo else x
    except Exception:
        return None


def jsonld_jobs(soup, name, base):
    """schema.org/JobPosting – det många rekryteringssystem lägger in för Google."""
    out, stack = [], []
    for sc in soup.find_all("script", type="application/ld+json"):
        try:
            stack.append(json.loads(sc.string or sc.get_text() or ""))
        except Exception:
            continue
    while stack:
        x = stack.pop()
        if isinstance(x, list):
            stack.extend(x)
            continue
        if not isinstance(x, dict):
            continue
        if "@graph" in x:
            stack.append(x["@graph"])
        t = x.get("@type")
        if "JobPosting" in (t if isinstance(t, list) else [t]):
            org, loc = x.get("hiringOrganization") or {}, x.get("jobLocation") or {}
            if isinstance(loc, list):
                loc = loc[0] if loc else {}
            addr = loc.get("address") if isinstance(loc, dict) else {}
            addr = addr if isinstance(addr, dict) else {}
            desc = BeautifulSoup(x.get("description") or "", "html.parser").get_text(" ")
            out.append(job(x.get("title"), (org.get("name") if isinstance(org, dict) else None) or name,
                           addr.get("addressLocality") or addr.get("addressRegion") or "", any_date(x.get("datePosted")),
                           urljoin(base, x.get("url") or ""), "Egna sidor", desc[:220],
                           det={"text": desc[:8000], "deadline": any_date(x.get("validThrough"))}))
    return out


def rss_jobs(text, name, base):
    root = ET.fromstring(text.encode("utf-8", "ignore"))
    out = []
    for it in root.iter():
        if it.tag.split("}")[-1] not in ("item", "entry"):
            continue
        g = lambda *names: next((c for n in names for c in it if c.tag.split("}")[-1] == n), None)  # (Element utan barn är "falsy", så ingen "or"-kedja)
        title, link = g("title"), g("link")
        href = ((link.get("href") or link.text or "").strip()) if link is not None else ""
        date = g("pubDate", "published", "updated")
        desc = g("description", "summary", "content")
        out.append(job(title.text if title is not None else "", name, "", any_date(date.text if date is not None else None),
                       urljoin(base, href), "Egna sidor",
                       BeautifulSoup(desc.text or "", "html.parser").get_text(" ")[:220] if desc is not None else ""))
    return out


def link_jobs(soup, name, base):
    """Sista utväg: länkar som ser ut som annonser. Ungefärligt och utan datum."""
    seen, out = set(), []
    for a in soup.find_all("a", href=True):
        text, href = " ".join(a.get_text(" ").split()), urljoin(base, a["href"])
        if (not 8 < len(text) < 160 or text.lower() in NAV_TEXT or href in seen or href.rstrip("/") == base.rstrip("/")
                or href.startswith(("mailto:", "tel:", "javascript:")) or not JOB_HINT.search(href)):
            continue
        seen.add(href)
        out.append(job(text, name, "", None, href, "Egna sidor", note="Datum okänt"))
    return out


# ───────── Arbetsgivares karriärsidor: igenkänning av vanliga rekryteringssystem (öppna, publika flöden) ─────────
LOCAL = lambda t: t.split("}")[-1]
ATS_LABEL = {"teamtailor": "Teamtailor", "lever": "Lever", "greenhouse": "Greenhouse", "ashby": "Ashby", "workable": "Workable",
             "smartrecruiters": "SmartRecruiters", "recruitee": "Recruitee", "personio": "Personio", "varbi": "Varbi"}
SUGGESTED_EMPLOYERS = [
    ("Spotify", "https://jobs.lever.co/spotify"), ("SATS", "https://sats.teamtailor.com/jobs"), ("Oatly", "https://careers.oatly.com"),
    ("Polestar", "teamtailor:polestar"), ("Tibber", "https://jobs.tibber.com"), ("Lunar", "https://jobs.lunar.app"),
    ("Teamtailor", "https://career.teamtailor.com/jobs"), ("Karolinska institutet", "https://ki.varbi.com"),
    ("Örebro universitet", "https://www.oru.se/om-universitetet/jobba-hos-oss/lediga-jobb/"),
]


def api_json(url, params=None):
    r = http().get(url, params=params, headers={"Accept": "application/json"}, timeout=(6, 25))
    check(r, urlparse(url).netloc)
    return r.json()


def _txt(h, n=8000):
    return " ".join(BeautifulSoup(html.unescape(h or ""), "html.parser").get_text(" ").split())[:n]


def _mk(title, company, place, date, url, text="", emp="", tags=""):
    return job(title, company, place, date, url, "Egna sidor", text[:220], tags=tags, det={"text": text, "emp": emp})


def _where(*parts):
    return ", ".join(x for x in parts if x)


def ats_lever(site, name):
    for host in ("api.lever.co", "api.eu.lever.co"):
        r = http().get(f"https://{host}/v0/postings/{site}", params={"mode": "json"}, timeout=(6, 25))
        if r.status_code == 200:
            break
    else:
        raise RuntimeError(f"{name}: Lever-sidan “{site}” hittades inte")
    out = []
    for p in r.json():
        cat, ts = p.get("categories") or {}, p.get("createdAt")
        out.append(_mk(p.get("text"), name, cat.get("location") or ", ".join(cat.get("allLocations") or []),
                       dt.datetime.fromtimestamp(ts / 1000) if ts else None, p.get("hostedUrl") or p.get("applyUrl"),
                       p.get("descriptionPlain") or "", cat.get("commitment") or "", p.get("workplaceType") or ""))
    return out


def ats_greenhouse(token, name):
    d = api_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", {"content": "true"})
    return [_mk(j.get("title"), name, (j.get("location") or {}).get("name", ""), any_date(j.get("first_published") or j.get("updated_at")),
                j.get("absolute_url"), _txt(j.get("content"))) for j in d.get("jobs", [])]


def ats_ashby(org, name):
    d = api_json(f"https://api.ashbyhq.com/posting-api/job-board/{org}")
    return [_mk(j.get("title"), name, j.get("location") or "", any_date(j.get("publishedAt")), j.get("jobUrl"),
                j.get("descriptionPlain") or _txt(j.get("descriptionHtml")), j.get("employmentType") or "", "remote" if j.get("isRemote") else "")
            for j in d.get("jobs", [])]


def ats_workable(acct, name):
    d = api_json(f"https://apply.workable.com/api/v1/widget/accounts/{acct}", {"details": "true"})
    nm = d.get("name") or name
    return [_mk(j.get("title"), nm, _where(j.get("city"), j.get("country")), any_date(j.get("published_on") or j.get("created_at")),
                j.get("url") or j.get("shortlink"), _txt(j.get("description")), tags="remote" if j.get("telecommuting") else "") for j in d.get("jobs", [])]


def ats_smartrecruiters(cid, name):
    d = api_json(f"https://api.smartrecruiters.com/v1/companies/{cid}/postings", {"limit": 100})
    return [_mk(p.get("name"), (p.get("company") or {}).get("name") or name, _where((p.get("location") or {}).get("city"), (p.get("location") or {}).get("country")),
                any_date(p.get("releasedDate")), f"https://jobs.smartrecruiters.com/{cid}/{p.get('id')}", tags="remote" if (p.get("location") or {}).get("remote") else "")
            for p in d.get("content", [])]


def ats_recruitee(slug, name):
    d = api_json(f"https://{slug}.recruitee.com/api/offers/")
    return [_mk(o.get("title"), o.get("company_name") or name, o.get("location") or _where(o.get("city"), o.get("country")),
                any_date(o.get("published_at") or o.get("created_at")), o.get("careers_url"), _txt(o.get("description")), tags="remote" if o.get("remote") else "")
            for o in d.get("offers", [])]


def ats_personio(slug, name):
    for tld in ("de", "com"):
        r = http().get(f"https://{slug}.jobs.personio.{tld}/xml", timeout=(6, 25))
        if r.status_code == 200:
            break
    else:
        raise RuntimeError(f"{name}: Personio-sidan “{slug}” hittades inte")
    out = []
    for pos in ET.fromstring(r.content).iter("position"):
        g = lambda t: (pos.findtext(t) or "").strip()
        out.append(_mk(g("name"), name, g("office"), any_date(g("createdAt")), f"https://{slug}.jobs.personio.{tld}/job/{g('id')}",
                       " ".join(_txt(v.findtext("value")) for v in pos.iter("jobDescription")), g("employmentType")))
    return out


def ats_teamtailor(origin, name):
    """Teamtailors officiella publika RSS-flöde (/jobs.rss) – fungerar också på egna domäner."""
    out, seen = [], set()
    for offset in range(0, 500, 100):
        r = fetch(f"{origin}/jobs.rss", params={"per_page": 100, "offset": offset})
        if r.status_code == 404:
            raise RuntimeError(f"{name}: Teamtailor-flödet finns inte ({origin})")
        check(r, name)
        items = [it for it in ET.fromstring(r.text.encode("utf-8", "ignore")).iter() if LOCAL(it.tag) == "item"]
        for it in items:
            f, cities = {}, []
            for c in it.iter():
                tag = LOCAL(c.tag)
                if tag in ("title", "link", "pubDate", "description", "remoteStatus", "guid") and tag not in f:
                    f[tag] = (c.text or "").strip()
                elif tag == "city" and c.text:
                    cities.append(c.text.strip())
            if f.get("guid") in seen:
                continue
            seen.add(f.get("guid"))
            rs = f.get("remoteStatus", "").lower()
            out.append(_mk(f.get("title"), name, ", ".join(dict.fromkeys(cities)), any_date(f.get("pubDate")), f.get("link"), _txt(f.get("description")),
                           tags="remote" if rs.startswith("full") else "hybrid" if rs.startswith("hyb") else ""))
        if len(items) < 100:
            break
    return out


def ats_varbi(origin, name):
    """Varbi används av många universitet, regioner och kommuner. Startsidan listar de lediga jobben."""
    r = fetch(origin + "/")
    check(r, name)
    out, seen = [], set()
    for a in soup_of(r.text).find_all("a", href=True):
        href, text = urljoin(origin + "/", a["href"]), " ".join(a.get_text(" ").split())
        if "jobID:" in href and 4 < len(text) < 200 and href not in seen:
            seen.add(href)
            out.append(_mk(text, name, "", None, href, ""))
    return out


ATS_FUNCS = {"lever": ats_lever, "greenhouse": ats_greenhouse, "ashby": ats_ashby, "workable": ats_workable,
             "smartrecruiters": ats_smartrecruiters, "recruitee": ats_recruitee, "personio": ats_personio}


def detect_ats(url):
    """Känner igen rekryteringssystem på adressen. 'teamtailor:polestar' fungerar också (för egna domäner)."""
    m = re.match(r"^(teamtailor|lever|greenhouse|ashby|workable|smartrecruiters|recruitee|personio):\s*(\S+)$", url.strip(), re.I)
    if m:
        return m.group(1).lower(), m.group(2)
    u = urlparse(url if "://" in url else "https://" + url)
    host, path = u.netloc.lower(), [p for p in u.path.split("/") if p]
    if host.endswith(".teamtailor.com"):
        return "teamtailor", f"https://{host}"
    if host in ("jobs.lever.co", "jobs.eu.lever.co") and path:
        return "lever", path[0]
    if host in ("boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io") and path:
        return "greenhouse", path[0]
    if host == "jobs.ashbyhq.com" and path:
        return "ashby", path[0]
    if host == "apply.workable.com" and path:
        return "workable", path[0]
    if host in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com") and path:
        return "smartrecruiters", path[0]
    if host.endswith(".recruitee.com"):
        return "recruitee", host.split(".")[0]
    m = re.match(r"^([\w-]+)\.jobs\.personio\.(?:de|com)$", host)
    if m:
        return "personio", m.group(1)
    if host.endswith(".varbi.com"):
        return "varbi", f"https://{host}"
    return None


def sniff_ats(text):
    """Hittar ett inbäddat rekryteringssystem i en vanlig karriärsida."""
    for kind, rx in (("greenhouse", r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board(?:/js)?\?for=)?([\w-]+)"),
                     ("lever", r"jobs(?:\.eu)?\.lever\.co/([\w-]+)"), ("workable", r"apply\.workable\.com/([\w-]+)"),
                     ("ashby", r"jobs\.ashbyhq\.com/([\w-]+)"), ("smartrecruiters", r"jobs\.smartrecruiters\.com/([\w-]+)"),
                     ("recruitee", r"([\w-]+)\.recruitee\.com"), ("personio", r"([\w-]+)\.jobs\.personio\.(?:de|com)")):
        m = re.search(rx, text)
        if m and m.group(1) not in ("embed", "www", "api"):
            return kind, m.group(1)
    return None


def run_ats(kind, arg, name):
    if kind == "teamtailor":
        origin = arg if arg.startswith("http") else (f"https://{arg}" if "." in arg else f"https://{arg}.teamtailor.com")
        return ats_teamtailor(origin, name)
    if kind == "varbi":
        return ats_varbi(arg, name)
    return ATS_FUNCS[kind](arg, name)


def read_custom(name, url):
    """Läser en valfri jobbsida. Känner igen rekryteringssystem (Teamtailor, Lever, Greenhouse …), RSS, JSON-LD och till sist vanliga länkar."""
    det = detect_ats(url)
    if det:
        return run_ats(det[0], det[1], name), ATS_LABEL[det[0]]
    r = fetch(url)
    check(r, name)
    text, ctype = r.text, (r.headers.get("content-type") or "").lower()
    head = text.lstrip()[:400].lower()
    if "<rss" in head or "<feed" in head or "xml" in ctype:
        try:
            jobs = rss_jobs(text, name, url)
            if jobs:
                return jobs, "RSS"
        except Exception:
            pass
    soup, low, pu = soup_of(text), text.lower(), urlparse(url)
    if "teamtailor" in low:  # egen domän som drivs av Teamtailor
        try:
            jobs = ats_teamtailor(f"{pu.scheme}://{pu.netloc}", name)
            if jobs:
                return jobs, "Teamtailor"
        except Exception:
            pass
    s = sniff_ats(text)
    if s:
        try:
            jobs = run_ats(s[0], s[1], name)
            if jobs:
                return jobs, ATS_LABEL[s[0]]
        except Exception:
            pass
    jobs = jsonld_jobs(soup, name, url)
    if jobs:
        return jobs, "JSON-LD"
    feeds = [urljoin(url, l["href"]) for l in soup.find_all("link", href=True) if re.search(r"rss|atom", (l.get("type") or ""), re.I)]
    feeds += [urljoin(url, a["href"]) for a in soup.find_all("a", href=True) if re.search(r"rss|/feed", a["href"], re.I)]
    for fu in list(dict.fromkeys(feeds))[:3]:
        try:
            jobs = rss_jobs(fetch(fu).text, name, fu)
            if jobs:
                return jobs, "RSS (hittad på sidan)"
        except Exception:
            continue
    jobs = link_jobs(soup, name, url)
    if jobs:
        return jobs, "länkar (ungefärligt)"
    js = "javascript" in low or len(soup.find_all("a")) < 15
    raise RuntimeError(f"{name}: hittade inga annonser" + (" – sidan verkar ritas av JavaScript och kan inte läsas utan webbläsare" if js else ""))


# ───────── Distansjobb (internationella, öppna flöden) ─────────
REMOTE_OK_RX = re.compile(r"worldwide|anywhere|global|europe|emea|\beu\b|european|sweden|sverige|nordic|scandinavia|stockholm|gothenburg|göteborg|malm[öo]|uppsala|^remote$", re.I)


def remote_location_ok(loc):
    """Bara distansjobb som en person i Sverige kan ta: tom/'Worldwide'/Europa/Sverige – inte 'USA only' och liknande."""
    loc = (loc or "").strip()
    return not loc or bool(REMOTE_OK_RX.search(loc))


def _rb(title, company, loc, date, url, desc, tags=""):
    return job(title, company, loc or "Worldwide", date, url, "Distansjobb", _txt(desc, 220), tags="remote " + tags, det={"text": _txt(desc)})


def rb_remoteok():
    return [_rb(x.get("position"), x.get("company"), x.get("location"), any_date(x.get("date")), x.get("url") or x.get("apply_url"),
                x.get("description"), " ".join(x.get("tags") or [])) for x in api_json("https://remoteok.com/api") if isinstance(x, dict) and x.get("position")]


def rb_arbeitnow():
    out = []
    for page in (1, 2, 3):
        for x in api_json("https://www.arbeitnow.com/api/job-board-api", {"page": page}).get("data", []):
            if x.get("remote"):
                ts = x.get("created_at")
                out.append(_rb(x.get("title"), x.get("company_name"), x.get("location"), dt.datetime.fromtimestamp(ts) if isinstance(ts, (int, float)) else None,
                               x.get("url"), x.get("description"), " ".join(x.get("tags") or [])))
    return out


def rb_jobicy():
    return [_rb(x.get("jobTitle"), x.get("companyName"), x.get("jobGeo"), any_date(x.get("pubDate")), x.get("url"), x.get("jobDescription") or x.get("jobExcerpt"))
            for x in api_json("https://jobicy.com/api/v2/remote-jobs", {"count": 50}).get("jobs", [])]


def rb_wwr():
    r = fetch("https://weworkremotely.com/remote-jobs.rss")
    check(r, "We Work Remotely")
    out = []
    for it in ET.fromstring(r.text.encode("utf-8", "ignore")).iter("item"):
        g = lambda t: next(((c.text or "").strip() for c in it if LOCAL(c.tag) == t), "")
        company, _, title = g("title").partition(": ")
        out.append(_rb(title or company, company if title else "", g("region"), any_date(g("pubDate")), g("link"), g("description")))
    return out


def search_remote(q, a):
    """Distansjobb från fyra öppna flöden (RemoteOK, Arbeitnow, Jobicy, We Work Remotely). Sparas i 30 minuter."""
    out, errs = [], []
    for fn in (rb_remoteok, rb_arbeitnow, rb_jobicy, rb_wwr):
        try:
            out += cached(("rb", fn.__name__), fn, 1800)
        except Blocked:
            raise
        except Exception as e:
            log_error(f"Distansjobb {fn.__name__}", e)
            errs.append(str(e))
    out = [j for j in out if remote_location_ok(j["place"])]
    if not out and errs:
        raise RuntimeError("; ".join(errs)[:300])
    return out


def search_custom(q, a):
    out, errs = [], []
    for c in a.get("custom", []):
        try:
            out += cached(("cu", c["url"]), lambda c=c: read_custom(c["name"], c["url"])[0])
        except Blocked:
            raise
        except Exception as e:
            log_error(f"Egen sida {c['name']}", e)
            errs.append(str(e))
    if not out and errs:
        raise RuntimeError("; ".join(errs)[:300])
    return out


FUNCS["Egna sidor"] = search_custom
WORKERS["Egna sidor"] = 1
BROWSER_URL["Egna sidor"] = lambda t, a: (a.get("custom") or [{"url": "https://www.google.com"}])[0]["url"]
FUNCS["Distansjobb"] = search_remote
WORKERS["Distansjobb"] = 1
BROWSER_URL["Distansjobb"] = lambda t, a: "https://remoteok.com/"


# JSON persistence is implemented in nornix_storage.py.


# ───────────────────────── Snabb lista (ersätter tung scrollbar-ram) ─────────────────────────
BG, CARD = UI_PALETTE["canvas"], UI_PALETTE["surface"]


class FastList(TkFrame):
    """Canvas + vanliga tk-widgets: många gånger snabbare än customtkinters scrollbara ram."""

    def __init__(self, master, background=None):
        background = background or BG
        super().__init__(master, bg=background, highlightthickness=0)
        self.canvas = TkCanvas(self, bg=background, highlightthickness=0, yscrollincrement=24)
        self.sb = ctk.CTkScrollbar(self, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.sb.set)
        self.sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = TkFrame(self.canvas, bg=background)
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self.on_resize)
        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind_all(ev, self.on_wheel, add="+")  # add="+" så sidomenyns egen rullning inte skrivs över
        self.wrap, self.wrapped, self._job = 700, [], None

    def on_wheel(self, e):
        w = self.winfo_containing(e.x_root, e.y_root)
        if w is None or not str(w).startswith(str(self)):  # rulla bara när musen är över listan
            return
        self.canvas.yview_scroll(-2 if (e.num == 4 or getattr(e, "delta", 0) > 0) else 2, "units")

    def on_resize(self, e):
        self.canvas.itemconfig(self.win, width=e.width)
        self.wrap = max(300, e.width - 230)
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(150, self.rewrap)

    def rewrap(self):
        for lb in self.wrapped:
            try:
                lb.configure(wraplength=self.wrap)
            except tk.TclError:
                pass

    def clear(self):
        for w in self.inner.winfo_children():
            w.destroy()
        self.wrapped = []
        self.canvas.yview_moveto(0)


# ───────────────────────── Platsväljare ─────────────────────────
class LocDialog(ctk.CTkToplevel):
    """Sök och välj län eller kommuner i en tydlig områdesväljare."""

    def __init__(self, app):
        super().__init__(app)
        self.app, self.ui = app, app.ui
        p = self.ui
        self.title("Välj län och kommuner")
        self.geometry("920x760")
        self.minsize(720, 600)
        self.configure(fg_color=p["canvas"])
        self.vars = {k: tk.BooleanVar(value=k in app.selected) for k in KOM2LAN}
        self.lanvars = {l: tk.BooleanVar() for l in LAN}
        self.expanded = {l: False for l in LAN}

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(18, 8))
        ctk.CTkLabel(header, text="Välj arbetsområde",
                     font=ctk.CTkFont(size=22, weight="bold"),
                     text_color=p["text"]).pack(anchor="w")
        ctk.CTkLabel(header, text="Markera hela län eller välj enskilda kommuner.",
                     text_color=p["muted"], font=ctk.CTkFont(size=13)).pack(anchor="w", pady=(3, 0))

        controls = ctk.CTkFrame(self, fg_color=p["surface"], corner_radius=10,
                                border_width=1, border_color=p["border"])
        controls.pack(fill="x", padx=20, pady=(0, 10))
        self.q = tk.StringVar()
        self.q.trace_add("write", lambda *_: self.layout())
        self.search_entry = ctk.CTkEntry(
            controls, textvariable=self.q, placeholder_text="Sök kommun eller län…",
            height=36, corner_radius=8, fg_color=p["surface_alt"],
            border_color=p["border"], text_color=p["text"], width=280,
        )
        self.search_entry.pack(side="left", fill="x", expand=True, padx=10, pady=10)
        self.count = ctk.CTkLabel(controls, text="", text_color=p["muted"],
                                  font=ctk.CTkFont(size=12))
        self.count.pack(side="left", padx=8)
        ctk.CTkButton(controls, text="Rensa", width=82, height=34,
                      fg_color=p["surface_alt"], hover_color=p["surface_hover"],
                      text_color=p["text"], command=self.clear).pack(side="right", padx=(5, 10), pady=10)
        ctk.CTkButton(controls, text="Klar", width=90, height=34,
                      fg_color=p["accent"], hover_color=p["accent_hover"],
                      command=self.done).pack(side="right", padx=5, pady=10)

        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        self.body.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        self.rows, self.boxes = {}, {}
        for lan, (code, municipalities) in LAN.items():
            county = ctk.CTkFrame(self.body, fg_color=p["surface"], corner_radius=9,
                                  border_width=1, border_color=p["border"])
            expand = ctk.CTkButton(
                county, text="▸", width=30, height=30, corner_radius=7,
                fg_color="transparent", hover_color=p["surface_hover"],
                text_color=p["muted"], command=lambda l=lan: self.toggle_open(l),
            )
            expand.pack(side="left", padx=(7, 2), pady=4)
            ctk.CTkCheckBox(
                county, text=lan, variable=self.lanvars[lan],
                text_color=p["text"], fg_color=p["accent"],
                hover_color=p["accent_hover"], border_color=p["border"],
                command=lambda l=lan: self.lan_click(l),
            ).pack(side="left", padx=4, pady=7)
            count = ctk.CTkLabel(county, text="", text_color=p["quiet"],
                                 font=ctk.CTkFont(size=12))
            count.pack(side="right", padx=12)
            municipality_frame = TkFrame(self.body, bg=p["surface_alt"])
            for municipality in municipalities:
                self.boxes[municipality] = TkCheckbutton(
                    municipality_frame, text=municipality, variable=self.vars[municipality],
                    command=lambda l=lan: self.sync(l),
                    bg=p["surface_alt"], fg=p["text"], selectcolor=p["accent_soft"],
                    activebackground=p["surface_alt"], activeforeground=p["text"],
                    anchor="w", width=22, bd=0, highlightthickness=0,
                )
            self.rows[lan] = (county, expand, count, municipality_frame)
        for county in LAN:
            self.sync(county)
        self.layout()
        self.protocol("WM_DELETE_WINDOW", self.done)
        self.lift()
        self.focus()
        bring_front(self)

    def sync(self, lan):
        municipalities = LAN[lan][1]
        selected = sum(self.vars[name].get() for name in municipalities)
        self.lanvars[lan].set(selected == len(municipalities))
        self.rows[lan][2].configure(text=f"{selected}/{len(municipalities)}")
        total = sum(v.get() for v in self.vars.values())
        self.count.configure(text=T("{} kommuner valda").format(total))

    def lan_click(self, lan):
        selected = self.lanvars[lan].get()
        for municipality in LAN[lan][1]:
            self.vars[municipality].set(selected)
        self.sync(lan)

    def toggle_open(self, lan):
        self.expanded[lan] = not self.expanded[lan]
        self.layout()

    def layout(self):
        query = self.q.get().strip().lower()
        for county, expand, count, municipality_frame in self.rows.values():
            county.pack_forget()
            municipality_frame.pack_forget()
        for checkbox in self.boxes.values():
            checkbox.grid_forget()
        for lan, (code, municipalities) in LAN.items():
            county, expand, count, municipality_frame = self.rows[lan]
            county_match = query in lan.lower()
            visible = municipalities if (not query or county_match) else [
                municipality for municipality in municipalities if query in municipality.lower()
            ]
            if not visible:
                continue
            county.pack(fill="x", pady=(5, 0))
            is_open = self.expanded[lan] or bool(query)
            expand.configure(text="▾" if is_open else "▸")
            if is_open:
                municipality_frame.pack(fill="x", padx=30, pady=(0, 4))
                for i, municipality in enumerate(visible):
                    self.boxes[municipality].grid(
                        row=i // 3, column=i % 3, sticky="w", padx=7, pady=3
                    )

    def clear(self):
        for variable in self.vars.values():
            variable.set(False)
        for lan in LAN:
            self.sync(lan)

    def done(self):
        self.app.selected = {name for name, value in self.vars.items() if value.get()}
        self.app.refresh_loc()
        self.destroy()


DEAD_OPTS = ["Alla ansökningsdagar", "Går ut inom 3 dagar", "Går ut inom 7 dagar", "Går ut inom 14 dagar", "Har sista ansökningsdag"]
EMP_OPTS = ["Alla anställningar", "Utan vikariat", "Bara tillsvidare", "Bara tidsbegränsat", "Bara vikariat"]
HRS_OPTS = ["Alla omfattningar", "Bara heltid", "Bara deltid"]
MATCH_OPTS = ["Alla matchningar", "Match ≥ 30 %", "Match ≥ 50 %", "Match ≥ 70 %"]
DIST_KM_OPTS = ["Alla avstånd", "≤ 25 km", "≤ 50 km", "≤ 100 km"]
DIST_MIN_OPTS = ["Alla restider", "≤ 30 min", "≤ 45 min", "≤ 60 min", "≤ 90 min"]
WORK_OPTS = ["Alla arbetsplatser", "Distans", "Hybrid", "Distans eller hybrid"]
SORT_OPTS = ["Nyast först", "Bäst match", "Favoriter först", "Närmast", "Sista ansökningsdag", "Arbetsgivare", "Titel", "Plats"]
PROFILE_NONE = "(ingen profil)"
KIND_COLOR = {"Vikariat": "#6d28d9", "Tillsvidare": "#166534", "Tidsbegränsad": "#0e7490", "Behov": "#9a3412", "Sommar": "#a16207"}


def parse_words(text):
    return [w.strip() for w in re.split(r"[,\n;]+", text or "") if w.strip()]


def word_re(w):
    """Ordet räknas som början på ett ord ('rekryter' matchar rekrytering). Mellanslag och bindestreck är utbytbara."""
    parts = [p for p in re.split(r"[\s\-]+", w.strip()) if p]
    if not parts:
        return None
    return re.compile(r"(?<!\w)" + r"[\s\-]+".join(re.escape(p) for p in parts), re.I), parts[0].lower()


class Matcher:
    """Poängsätter annonser mot dina önskade/viktiga/uteslutna ord (helt lokalt)."""

    def __init__(self, cfg):
        def build(words):
            return [(w, *r) for w in words if (r := word_re(w))]
        self.want = [(w, rx, 1, q) for w, rx, q in build(cfg.get("want", []))] + [(w, rx, 3, q) for w, rx, q in build(cfg.get("key", []))]
        self.excl = build(cfg.get("excl", []))
        self.active = bool(self.want or self.excl)

    def score(self, j):
        body = (j.get("det") or {}).get("text") or ""
        full = body + " " + " ".join((j["company"], j["snippet"], j["tags"]))
        tl, fl = j["title"].lower(), full.lower()
        hits, miss, got, tot = [], [], 0.0, 0.0
        for w, rx, wt, q in self.want:
            tot += wt
            if q in tl and rx.search(j["title"]):
                got += wt
                hits.append(w)
            elif q in fl and rx.search(full):
                got += 0.7 * wt
                hits.append(w)
            else:
                miss.append(w)
        excl = [w for w, rx, q in self.excl if (q in tl and rx.search(j["title"])) or (q in fl and rx.search(full))]
        return {"pct": round(100 * got / tot) if tot else None, "hits": hits, "miss": miss, "excl": excl, "limited": not body}


def bring_front(win):
    """customtkinter på Windows kan minimera nya fönster strax efter att de öppnats – tvinga fram dem."""
    def go(force=True):
        try:
            if not force and win.state() not in ("iconic", "withdrawn"):
                return
            win.deiconify()
            win.lift()
            win.attributes("-topmost", True)
            win.focus_force()
            win.after(200, lambda: win.attributes("-topmost", False))
        except Exception:
            pass
    win.after(250, go)
    win.after(700, lambda: go(False))


class DetailDialog(ctk.CTkToplevel):
    """Annonsdetaljer med tydlig faktayta, åtgärder och läsbar annonstext."""

    def __init__(self, app, j):
        super().__init__(app)
        self.app, self.j, self.ui = app, j, app.ui
        p = self.ui
        det = j.get("det") or {}
        self.title(j["title"][:90])
        self.geometry("1040x860")
        self.minsize(820, 680)
        self.configure(fg_color=p["canvas"])

        root = ctk.CTkFrame(self, fg_color="transparent")
        root.pack(fill="both", expand=True, padx=22, pady=20)
        info_scroll = ctk.CTkScrollableFrame(root, height=360, fg_color="transparent", corner_radius=0)
        info_scroll.pack(fill="x", expand=False)

        hero = ctk.CTkFrame(info_scroll, fg_color=p["surface"], corner_radius=14,
                            border_width=1, border_color=p["border"])
        hero.pack(fill="x", pady=(0, 12))
        top = ctk.CTkFrame(hero, fg_color="transparent")
        top.pack(fill="x", padx=18, pady=(16, 8))
        source_badge = ctk.CTkFrame(top, fg_color=BADGE.get(j["source"], p["accent"]), corner_radius=6)
        source_badge.pack(side="left")
        ctk.CTkLabel(source_badge, text=T(j["source"]), text_color=p["on_accent"],
                     font=ctk.CTkFont(size=12, weight="bold")).pack(padx=9, pady=4)
        ctk.CTkLabel(top, text=T(age_text(j)), text_color=p["muted"],
                     font=ctk.CTkFont(size=13)).pack(side="left", padx=10)
        if j.get("new"):
            new_badge = ctk.CTkFrame(top, fg_color=p["success_surface"], corner_radius=6)
            new_badge.pack(side="right")
            ctk.CTkLabel(new_badge, text=T("NY"), text_color=p["success"],
                         font=ctk.CTkFont(size=12, weight="bold")).pack(padx=8, pady=4)
        detail_title = ctk.CTkLabel(
            hero, text=j["title"], font=ctk.CTkFont(size=23, weight="bold"),
            text_color=p["text"], wraplength=730, justify="left",
        )
        detail_title.pack(anchor="w", padx=18)
        app.bind_wrap(detail_title, hero, inset=42, minimum=280)
        company_line = " · ".join(x for x in (j["company"], j["place"]) if x) or "Arbetsgivare ej angiven"
        ctk.CTkLabel(hero, text=company_line, text_color=p["muted"],
                     font=ctk.CTkFont(size=13)).pack(anchor="w", padx=18, pady=(5, 16))

        facts = [("Källa", T(j["source"]) + (T("  🏛 offentlig arbetsgivare") if j["public"] else "")),
                 ("Publicerad", age_text(j))]
        d = deadline_days(j)
        if det.get("deadline"):
            facts.append(("Sista ansökningsdag", f"{det['deadline']:%Y-%m-%d}  ({deadline_label(d)})"))
        emp = " · ".join(x for x in (det.get("emp"), det.get("duration")) if x) or (emp_kind(j) or "")
        if emp:
            facts.append(("Anställning", emp))
        sc = det.get("scope") or (None, None)
        scope = (f"{sc[0]}–{sc[1]} %" if sc[0] and sc[0] != sc[1] else f"{sc[1]} %") if sc[1] else ""
        hrs = " · ".join(x for x in (det.get("hours"), scope) if x)
        if hrs:
            facts.append(("Omfattning", hrs))
        for label, val in (("Lön", det.get("salary")), ("Yrke", det.get("occupation")),
                           ("Antal tjänster", det.get("vacancies")), ("Referens", det.get("ref")),
                           ("Taggar", j.get("tags"))):
            if val:
                facts.append((label, str(val)))
        if det.get("license"):
            facts.append(("Körkort", "Krävs"))
        if app.home:
            if j.get("trip") is not None:
                facts.append(("Restid", f"{fmt_min(j['trip'])} " +
                              T("med kollektivtrafik" if j["tmode"] == "transit" else "till fots") +
                              T(f" från {app.home['name']} (ankomst ca 08:00 en vardag, enligt Transitous)")))
            elif j.get("tmode") == "none":
                facts.append(("Restid", "Ingen kollektivtrafikförbindelse hittades"))
            if j.get("km") is not None:
                facts.append(("Avstånd", f"{j['km']} km fågelväg"))
        m = j.get("match") or {}
        if m.get("pct") is not None:
            facts.append(("Matchning", f"{m['pct']} %" +
                          (T("  (uppskattning – bara rubrik och utdrag finns)") if m["limited"] else "") +
                          (T(f"\nTräffar: {', '.join(m['hits'])}") if m["hits"] else "") +
                          (T(f"\nSaknas: {', '.join(m['miss'])}") if m["miss"] else "")))
        if m.get("excl"):
            facts.append(("Uteslutna ord", ", ".join(m["excl"])))

        facts_panel = ctk.CTkFrame(info_scroll, fg_color=p["surface"], corner_radius=14,
                                   border_width=1, border_color=p["border"])
        facts_panel.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(facts_panel, text="ANNONSINFORMATION",
                     text_color=p["quiet"], font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=16, pady=(13, 5))
        grid = ctk.CTkFrame(facts_panel, fg_color="transparent")
        grid.pack(fill="x", padx=10, pady=(0, 12))
        grid.grid_columnconfigure(0, weight=1, uniform="facts")
        grid.grid_columnconfigure(1, weight=1, uniform="facts")
        for i, (key, value) in enumerate(facts):
            cell = ctk.CTkFrame(grid, fg_color=p["surface_alt"], corner_radius=8)
            cell.grid(row=i // 2, column=i % 2, sticky="nsew", padx=5, pady=4)
            ctk.CTkLabel(cell, text=T(key).upper(), text_color=p["quiet"],
                         font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=11, pady=(8, 2))
            value_color = p["danger"] if key == "Uteslutna ord" else p["text"]
            value_label = ctk.CTkLabel(
                cell, text=value, text_color=value_color, anchor="w",
                justify="left", wraplength=300, font=ctk.CTkFont(size=13),
            )
            value_label.pack(anchor="w", fill="x", padx=11, pady=(0, 9))
            app.bind_wrap(value_label, cell, inset=32, minimum=140)

        apply = [x for x in (det.get("apply_url"), det.get("apply_email"), det.get("apply_info")) if x]
        if apply:
            application = ctk.CTkFrame(info_scroll, fg_color=p["surface_alt"], corner_radius=9)
            application.pack(fill="x", pady=(0, 10))
            ctk.CTkLabel(application, text=T("Ansökningsinformation"),
                         text_color=p["quiet"], font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=12, pady=(8, 2))
            apply_label = ctk.CTkLabel(
                application, text="  ·  ".join(a[:100] for a in apply),
                text_color=p["muted"], wraplength=680, justify="left",
                font=ctk.CTkFont(size=13),
            )
            apply_label.pack(anchor="w", fill="x", padx=12, pady=(0, 9))
            app.bind_wrap(apply_label, application, inset=34, minimum=220)

        actions = ctk.CTkFrame(info_scroll, fg_color="transparent")
        actions.pack(fill="x", pady=(0, 8))

        def action(parent, label, command, primary=False, danger=False, width=None):
            options = {"height": 40, "corner_radius": 9, "font": ctk.CTkFont(size=13, weight="bold")}
            if primary:
                options.update(fg_color=p["accent"], hover_color=p["accent_hover"], text_color=p["on_accent"])
            elif danger:
                options.update(fg_color=p["danger_surface"], hover_color=p["danger"], text_color=p["danger"])
            else:
                options.update(fg_color=p["surface_alt"], hover_color=p["surface_hover"], text_color=p["text"])
            if width:
                options["width"] = width
            return ctk.CTkButton(parent, text=label, command=command, **options)

        action(actions, "Öppna annons", lambda: webbrowser.open(j["url"]) if j["url"] else None, primary=True).pack(side="left")
        if det.get("apply_url") and det["apply_url"] != j["url"]:
            action(actions, "Ansökningslänk", lambda: webbrowser.open(det["apply_url"])).pack(side="left", padx=5)
        action(actions, "Kopiera länk", lambda: self.copy(j["url"])).pack(side="left", padx=5)
        if det.get("apply_email"):
            action(actions, "Kopiera e-post", lambda: self.copy(det["apply_email"])).pack(side="left", padx=5)
        if j["company"]:
            self.fbtn = action(actions,
                "★ Följer arbetsgivaren" if app.is_followed(j["company"]) else "☆ Följ arbetsgivaren",
                self.toggle_follow_btn)
            self.fbtn.pack(side="left", padx=5)
        action(actions, "Dölj annons", self.hide, danger=True).pack(side="right")

        secondary = ctk.CTkFrame(info_scroll, fg_color="transparent")
        secondary.pack(fill="x", pady=(0, 10))
        tr = app.track.get(j["url"])
        self.tbtn = action(secondary, f"📋 I ansökningar: {tr['status']}" if tr else "📋 Spåra ansökan",
                           self.track_click, primary=not bool(tr))
        self.tbtn.pack(side="left")
        if det.get("deadline"):
            action(secondary, "📅 Sista dag i kalendern",
                   lambda: app.deadline_to_calendar(j)).pack(side="left", padx=5)
        if app.home and j["place"]:
            for label, mode in (("🚗 Vägbeskrivning", "driving"), ("🚆 Kollektivt", "transit")):
                url = (f"https://www.google.com/maps/dir/?api=1&origin={quote_plus(app.home['name'] + ', Sverige')}"
                       f"&destination={quote_plus(j['place'].split(',')[0] + ', Sverige')}&travelmode={mode}")
                action(secondary, label, lambda u=url: webbrowser.open(u)).pack(side="left", padx=5)

        body = ctk.CTkFrame(root, fg_color=p["surface"], corner_radius=14,
                            border_width=1, border_color=p["border"])
        body.pack(fill="both", expand=True)
        ctk.CTkLabel(body, text="ANNONSTEXT", text_color=p["quiet"],
                     font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=15, pady=(12, 4))
        text_area = ctk.CTkFrame(body, fg_color="transparent")
        text_area.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        box = TkText(text_area, wrap="word", bg=p["surface_alt"], fg=p["text"],
                     insertbackground=p["text"], relief="flat", padx=16, pady=14,
                     font=("Segoe UI", 12), selectbackground=p["accent"])
        sb = ctk.CTkScrollbar(text_area, command=box.yview)
        box.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        box.pack(side="left", fill="both", expand=True)
        text = det.get("text") or ((j["snippet"] + "\n\n") if j["snippet"] else "") + f"Hela annonstexten finns hos {j['source']} – tryck på “Öppna annons”."
        if j["source"] == "JobAd Links":
            text = (text.rstrip() + "\n\n" if text.strip() else "") + T("JobAd Links visar en kort förhandsvisning. Öppna originalannonsen för hela annonstexten.")
        box.insert("1.0", text)
        box.tag_configure("hit", background=p["warning_surface"], foreground=p["text"])
        box.tag_configure("bad", background=p["danger_surface"], foreground=p["text"])
        for tag, pats in (("hit", [x[1] for x in app.matcher.want]), ("bad", [x[1] for x in app.matcher.excl])):
            for rx in pats:
                for mm in rx.finditer(text):
                    box.tag_add(tag, f"1.0+{mm.start()}c", f"1.0+{mm.end()}c")
        box.configure(state="disabled")
        self.lift()
        self.focus()
        bring_front(self)

    def track_click(self):
        if self.j["url"] in self.app.track:
            self.app.open_track()
            return
        self.app.track_add(self.j)
        self.tbtn.configure(text="📋 I ansökningar: Intressant")

    def toggle_follow_btn(self):
        on = self.app.toggle_follow(self.j["company"])
        self.fbtn.configure(text="★ Följer arbetsgivaren" if on else "☆ Följ arbetsgivaren")

    def copy(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)

    def hide(self):
        self.app.remember_hidden(self.j)
        self.app.render()
        self.destroy()


class MyDialog(ctk.CTkToplevel):
    """Matchningsinställningar och följda arbetsgivare."""

    def __init__(self, app):
        super().__init__(app)
        self.app, self.ui = app, app.ui
        p = self.ui
        self.title("Min matchning & arbetsgivare")
        self.geometry("900x780")
        self.minsize(760, 640)
        self.configure(fg_color=p["canvas"])

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=22, pady=(18, 12))
        ctk.CTkLabel(header, text="Matchning & arbetsgivare",
                     font=ctk.CTkFont(size=22, weight="bold"),
                     text_color=p["text"]).pack(anchor="w")
        ctk.CTkLabel(header, text="Styr vilka annonser som lyfts fram och vilka arbetsgivare du vill följa.",
                     text_color=p["muted"], font=ctk.CTkFont(size=13)).pack(anchor="w", pady=(3, 0))

        tabs = ctk.CTkTabview(self, fg_color=p["surface"],
                              segmented_button_selected_color=p["accent"],
                              segmented_button_selected_hover_color=p["accent_hover"],
                              segmented_button_unselected_color=p["surface_alt"],
                              segmented_button_unselected_hover_color=p["surface_hover"],
                              text_color=p["text"])
        tabs.pack(fill="both", expand=True, padx=22, pady=(0, 12))
        t1 = ctk.CTkScrollableFrame(tabs.add("🎯 Matchning"), fg_color="transparent")
        t2 = ctk.CTkScrollableFrame(tabs.add("⭐ Arbetsgivare"), fg_color="transparent")
        m = app.match_cfg

        def editor(parent, title, hint, text, height):
            card = ctk.CTkFrame(parent, fg_color=p["surface_alt"], corner_radius=10,
                                border_width=1, border_color=p["border"])
            card.pack(fill="x", padx=8, pady=7)
            ctk.CTkLabel(card, text=title, font=ctk.CTkFont(size=13, weight="bold"),
                         text_color=p["text"]).pack(anchor="w", padx=13, pady=(11, 2))
            hint_label = ctk.CTkLabel(
                card, text=hint, text_color=p["muted"], font=ctk.CTkFont(size=13),
                wraplength=640, justify="left",
            )
            hint_label.pack(anchor="w", fill="x", padx=13)
            app.bind_wrap(hint_label, card, inset=40, minimum=220)
            tb = ctk.CTkTextbox(card, height=height, corner_radius=8,
                                fg_color=p["surface"], border_color=p["border"],
                                text_color=p["text"])
            tb.pack(fill="x", padx=12, pady=10)
            tb.insert("1.0", text)
            return tb

        self.want = editor(t1, "Önskade ord",
            "Ett per rad eller med komma. Orden räknas som början på ord: “rekryter” matchar rekrytering och rekryterare. Träff i rubriken ger full poäng, träff i texten 70 %. Poängen visas på varje annons.",
            "\n".join(m["want"]), 118)
        self.key = editor(t1, "Extra viktiga ord · viktas ×3",
            "Lägg till sådant du särskilt vill prioritera, till exempel yrkesområde, system eller kompetens.",
            "\n".join(m["key"]), 82)
        self.excl = editor(t1, "Uteslutna ord",
            "Annonser med dessa ord markeras och kan döljas helt. Exempel: bemanning, säljare eller nattarbete.",
            "\n".join(m["excl"]), 82)
        options = ctk.CTkFrame(t1, fg_color=p["surface_alt"], corner_radius=10)
        options.pack(fill="x", padx=8, pady=7)
        self.hide = tk.BooleanVar(value=m.get("hide_excl", True))
        ctk.CTkSwitch(options, text="Dölj annonser med uteslutna ord helt",
                      variable=self.hide, progress_color=p["accent"],
                      button_hover_color=p["surface_hover"],
                      text_color=p["text"]).pack(anchor="w", padx=13, pady=12)

        intro = ctk.CTkFrame(t2, fg_color=p["surface_alt"], corner_radius=10,
                             border_width=1, border_color=p["border"])
        intro.pack(fill="x", padx=8, pady=7)
        ctk.CTkLabel(intro, text="Arbetsgivare jag följer",
                     font=ctk.CTkFont(size=13, weight="bold"), text_color=p["text"]).pack(anchor="w", padx=13, pady=(11, 2))
        follow_hint = ctk.CTkLabel(
            intro, text="Ett namn per rad. Det räcker med en del av namnet. Deras annonser markeras med en stjärna och kan filtreras fram i sökresultaten.",
            text_color=p["muted"], font=ctk.CTkFont(size=13), wraplength=640,
            justify="left",
        )
        follow_hint.pack(anchor="w", fill="x", padx=13)
        app.bind_wrap(follow_hint, intro, inset=40, minimum=220)
        self.follow = ctk.CTkTextbox(intro, height=145, corner_radius=8,
                                     fg_color=p["surface"], border_color=p["border"],
                                     text_color=p["text"])
        self.follow.pack(fill="x", padx=12, pady=10)
        self.follow.insert("1.0", "\n".join(app.follow))

        top = Counter(j["company"] for j in app.jobs if j["company"]).most_common(12)
        if top:
            suggestions = ctk.CTkFrame(t2, fg_color=p["surface"], corner_radius=10,
                                        border_width=1, border_color=p["border"])
            suggestions.pack(fill="x", padx=8, pady=7)
            ctk.CTkLabel(suggestions, text="Vanliga arbetsgivare i senaste sökningen",
                         text_color=p["text"], font=ctk.CTkFont(size=13, weight="bold")).pack(anchor="w", padx=13, pady=(10, 4))
            fl = ctk.CTkFrame(suggestions, fg_color="transparent")
            fl.pack(fill="x", padx=8, pady=(0, 10))
            for i, (name, n) in enumerate(top):
                btn = ctk.CTkButton(
                    fl, text=f"{name}  ·  {n}", height=36,
                    corner_radius=8, fg_color=p["surface_alt"],
                    hover_color=p["surface_hover"], text_color=p["text"],
                    font=ctk.CTkFont(size=13),
                    command=lambda name=name: self.add_follow(name),
                )
                btn.grid(row=i // 2, column=i % 2, padx=5, pady=5, sticky="ew")
            for col in range(2):
                fl.grid_columnconfigure(col, weight=1)

        footer = ctk.CTkFrame(self, fg_color=p["sidebar"], corner_radius=0,
                              border_width=1, border_color=p["border"])
        footer.pack(fill="x", side="bottom")
        ctk.CTkButton(footer, text="Avbryt", width=104, height=36,
                      fg_color=p["surface_alt"], hover_color=p["surface_hover"],
                      text_color=p["text"], command=self.destroy).pack(side="right", padx=(6, 20), pady=12)
        ctk.CTkButton(footer, text="Spara ändringar", width=144, height=36,
                      fg_color=p["accent"], hover_color=p["accent_hover"],
                      command=self.save).pack(side="right", pady=12)
        self.lift()
        self.focus()
        bring_front(self)

    def add_follow(self, name):
        cur = self.follow.get("1.0", "end").strip()
        if norm(name) not in norm(cur):
            self.follow.insert("end", ("\n" if cur else "") + name)

    def save(self):
        g = lambda tb: parse_words(tb.get("1.0", "end"))
        self.app.set_my({"want": g(self.want), "key": g(self.key), "excl": g(self.excl),
                         "hide_excl": self.hide.get()},
                        [x.strip() for x in self.follow.get("1.0", "end").splitlines() if x.strip()])
        self.destroy()


class EntryDialog(ctk.CTkToplevel):
    """Redigera eller skapa en ansökan med en tydlig, jämn formulärlayout."""

    def __init__(self, app, e, new=False):
        super().__init__(app)
        self.app, self.e, self.new, self.ui = app, e, new, app.ui
        p = self.ui
        self.title("Ny ansökan" if new else e["title"][:80])
        self.geometry("780x850")
        self.minsize(680, 700)
        self.configure(fg_color=p["canvas"])

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=22, pady=(18, 10))
        ctk.CTkLabel(header, text="Ny ansökan" if new else "Redigera ansökan",
                     font=ctk.CTkFont(size=21, weight="bold"), text_color=p["text"]).pack(anchor="w")
        ctk.CTkLabel(header, text="Håll ihop annons, status, uppföljning och egna anteckningar.",
                     font=ctk.CTkFont(size=13), text_color=p["muted"]).pack(anchor="w", pady=(3, 0))

        content = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        content.pack(fill="both", expand=True, padx=14, pady=(0, 10))

        def field(parent, label, value, column=None):
            wrap = ctk.CTkFrame(parent, fg_color="transparent")
            if column is None:
                wrap.pack(fill="x", padx=8, pady=5)
            else:
                wrap.grid(row=0, column=column, sticky="ew", padx=5, pady=5)
            ctk.CTkLabel(wrap, text=label, text_color=p["muted"],
                         font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", pady=(0, 4))
            widget = ctk.CTkEntry(wrap, height=36, corner_radius=8,
                                  fg_color=p["surface"], border_color=p["border"],
                                  text_color=p["text"])
            widget.pack(fill="x")
            widget.insert(0, value or "")
            return widget

        details = ctk.CTkFrame(content, fg_color=p["surface"], corner_radius=12,
                                border_width=1, border_color=p["border"])
        details.pack(fill="x", padx=8, pady=7)
        ctk.CTkLabel(details, text="ANNONSUPPGIFTER", text_color=p["quiet"],
                     font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=13, pady=(12, 3))
        row = ctk.CTkFrame(details, fg_color="transparent")
        row.pack(fill="x", padx=7)
        row.grid_columnconfigure(0, weight=1)
        row.grid_columnconfigure(1, weight=1)
        self.t = field(row, "Titel", e["title"], 0)
        self.c = field(row, "Arbetsgivare", e["company"], 1)
        self.u = field(details, "Länk till annonsen", e["url"])

        workflow = ctk.CTkFrame(content, fg_color=p["surface"], corner_radius=12,
                                 border_width=1, border_color=p["border"])
        workflow.pack(fill="x", padx=8, pady=7)
        ctk.CTkLabel(workflow, text="STATUS OCH DATUM", text_color=p["quiet"],
                     font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=13, pady=(12, 3))
        row = ctk.CTkFrame(workflow, fg_color="transparent")
        row.pack(fill="x", padx=7, pady=(2, 10))
        row.grid_columnconfigure(0, weight=1)
        row.grid_columnconfigure(1, weight=1)
        row.grid_columnconfigure(2, weight=1)
        status_wrap = ctk.CTkFrame(row, fg_color="transparent")
        status_wrap.grid(row=0, column=0, sticky="ew", padx=5, pady=5)
        ctk.CTkLabel(status_wrap, text="Status", text_color=p["muted"],
                     font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", pady=(0, 4))
        self.status = tk.StringVar(value=T(e["status"]))
        ctk.CTkOptionMenu(status_wrap, values=[T(x) for x in STAGES], variable=self.status,
                          height=36, fg_color=p["accent"], button_color=p["accent"],
                          button_hover_color=p["accent_hover"]).pack(fill="x")
        self.follow = field(row, "Följ upp · ÅÅÅÅ-MM-DD", e.get("follow") or "", 1)
        self.deadline = field(row, "Sista ansökningsdag · ÅÅÅÅ-MM-DD", e.get("deadline") or "", 2)

        notes_card = ctk.CTkFrame(content, fg_color=p["surface"], corner_radius=12,
                                  border_width=1, border_color=p["border"])
        notes_card.pack(fill="x", padx=8, pady=7)
        ctk.CTkLabel(notes_card, text="ANTECKNINGAR", text_color=p["quiet"],
                     font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=13, pady=(12, 3))
        self.notes = ctk.CTkTextbox(notes_card, height=135, corner_radius=8,
                                    fg_color=p["surface_alt"], border_color=p["border"],
                                    text_color=p["text"])
        self.notes.pack(fill="x", padx=12, pady=(0, 10))
        self.notes.insert("1.0", e.get("notes", ""))
        ctk.CTkLabel(notes_card, text="KONTAKTPERSON / REFERENS", text_color=p["quiet"],
                     font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=13, pady=(2, 3))
        self.contact = ctk.CTkTextbox(notes_card, height=65, corner_radius=8,
                                      fg_color=p["surface_alt"], border_color=p["border"],
                                      text_color=p["text"])
        self.contact.pack(fill="x", padx=12, pady=(0, 12))
        self.contact.insert("1.0", e.get("contact", ""))

        if e.get("log"):
            history = ctk.CTkFrame(content, fg_color=p["surface_alt"], corner_radius=9)
            history.pack(fill="x", padx=8, pady=7)
            ctk.CTkLabel(history, text="STATUSHISTORIK",
                         text_color=p["quiet"], font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=12, pady=(9, 2))
            ctk.CTkLabel(history, text="  →  ".join(f"{s} ({d})" for d, s in e["log"][-6:]),
                         text_color=p["muted"], wraplength=590, justify="left",
                         font=ctk.CTkFont(size=13)).pack(anchor="w", padx=12, pady=(0, 9))

        footer = ctk.CTkFrame(self, fg_color=p["sidebar"], corner_radius=0,
                              border_width=1, border_color=p["border"])
        footer.pack(fill="x", side="bottom")
        ctk.CTkButton(footer, text="Spara ändringar", width=142, height=36,
                      fg_color=p["accent"], hover_color=p["accent_hover"],
                      command=self.save).pack(side="left", padx=20, pady=12)
        if e.get("url"):
            ctk.CTkButton(footer, text="Öppna annons", width=120, height=36,
                          fg_color=p["surface_alt"], hover_color=p["surface_hover"],
                          text_color=p["text"], command=lambda: webbrowser.open(e["url"])).pack(side="left")
        if not new:
            ctk.CTkButton(footer, text="Ta bort", width=90, height=36,
                          fg_color=p["danger_surface"], hover_color=p["danger"],
                          text_color=p["danger"], command=self.delete).pack(side="right", padx=(6, 20), pady=12)
        ctk.CTkButton(footer, text="Avbryt", width=90, height=36,
                      fg_color=p["surface_alt"], hover_color=p["surface_hover"],
                      text_color=p["text"], command=self.destroy).pack(side="right", padx=6, pady=12)
        self.lift()
        self.focus()
        bring_front(self)

    def save(self):
        e, app = self.e, self.app
        e["title"] = self.t.get().strip() or "(utan titel)"
        e["company"], e["url"] = self.c.get().strip(), self.u.get().strip()
        old_follow, new_status = e.get("follow"), U(self.status.get())
        if self.new:
            e["id"] = e["url"] or f"{e['title']}|{e['company']}|{time.time()}"
            e["status"], e["log"], e["added"] = "Intressant", [[iso_today(), "Intressant"]], iso_today()
            app.track[e["id"]] = e
        app.track_set_status(e, new_status)
        for key, w, old in (("follow", self.follow, old_follow), ("deadline", self.deadline, e.get("deadline"))):
            v = w.get().strip()
            try:
                if v:
                    e[key] = dt.date.fromisoformat(v).isoformat()
                elif old:
                    e[key] = None
            except ValueError:
                pass
        e["notes"], e["contact"] = self.notes.get("1.0", "end").strip(), self.contact.get("1.0", "end").strip()
        app.after_track_change()
        self.destroy()

    def delete(self):
        self.app.track.pop(self.e["id"], None)
        self.app.after_track_change()
        self.destroy()


class TrackerDialog(ctk.CTkToplevel):
    """Ansökningsspårare med en ren och balanserad Kanban-layout."""

    def __init__(self, app):
        super().__init__(app)
        self.app, self.ui = app, app.ui
        p = self.ui
        self.title("Mina ansökningar")
        self.geometry("1480x860")
        self.minsize(1100, 700)
        self.configure(fg_color=p["canvas"])

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=22, pady=(18, 7))
        title_area = ctk.CTkFrame(top, fg_color="transparent")
        title_area.pack(side="left")
        ctk.CTkLabel(title_area, text="Mina ansökningar",
                     font=ctk.CTkFont(size=23, weight="bold"),
                     text_color=p["text"]).pack(anchor="w")
        ctk.CTkLabel(title_area, text="Följ varje möjlighet från första intresse till avslut.",
                     text_color=p["muted"], font=ctk.CTkFont(size=13)).pack(anchor="w", pady=(3, 0))
        ctk.CTkButton(top, text="＋ Lägg till manuellt", width=152, height=36,
                      fg_color=p["accent"], hover_color=p["accent_hover"],
                      command=self.add).pack(side="right")
        ctk.CTkButton(top, text="Spara som CSV", width=120, height=36,
                      fg_color=p["surface_alt"], hover_color=p["surface_hover"],
                      text_color=p["text"], command=self.export).pack(side="right", padx=7)
        ctk.CTkButton(top, text="Kalender (.ics)", width=120, height=36,
                      fg_color=p["surface_alt"], hover_color=p["surface_hover"],
                      text_color=p["text"], command=app.export_ics).pack(side="right", padx=7)

        stats = ctk.CTkFrame(self, fg_color="transparent")
        stats.pack(fill="x", padx=18, pady=(7, 8))
        self.stat_values = {}
        for i, (key, label, stages, color) in enumerate((
            ("active", "Aktiva", {"Intressant", "Ansökt", "Intervju"}, p["accent_text"]),
            ("interview", "Intervjuer", {"Intervju"}, "#8b5cf6"),
            ("offers", "Erbjudanden", {"Erbjudande"}, p["success"]),
            ("closed", "Avslutade", {"Avslag", "Ej aktuell"}, p["quiet"]),
        )):
            card = ctk.CTkFrame(stats, fg_color=p["surface"], corner_radius=10,
                                border_width=1, border_color=p["border"])
            card.grid(row=0, column=i, sticky="ew", padx=4)
            stats.grid_columnconfigure(i, weight=1)
            ctk.CTkLabel(card, text=label.upper(), text_color=p["quiet"],
                         font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=12, pady=(9, 1))
            value = ctk.CTkLabel(card, text="0", text_color=color,
                                 font=ctk.CTkFont(size=21, weight="bold"))
            value.pack(anchor="w", padx=12, pady=(0, 8))
            self.stat_values[key] = (value, stages)

        self.due = ctk.CTkLabel(self, text="", height=0, text_color=p["warning"],
                                fg_color="transparent", corner_radius=8,
                                anchor="w", justify="left", wraplength=1000)
        self.due.pack(fill="x", padx=22, pady=(0, 9))

        board = ctk.CTkFrame(self, fg_color="transparent")
        board.pack(fill="both", expand=True, padx=14, pady=(0, 16))
        self.head, self.body = {}, {}
        for i, (name, _) in enumerate(COLUMNS):
            board.grid_columnconfigure(i, weight=1, uniform="kanban")
            board.grid_rowconfigure(0, weight=1)
            column = ctk.CTkFrame(board, fg_color=p["surface"], corner_radius=11,
                                  border_width=1, border_color=p["border"])
            column.grid(row=0, column=i, sticky="nsew", padx=4)
            header = ctk.CTkFrame(column, fg_color="transparent")
            header.pack(fill="x", padx=10, pady=(10, 5))
            accent = STAGE_COLOR.get(name, p["quiet"])
            title_label = ctk.CTkLabel(header, text=T(name),
                                       font=ctk.CTkFont(size=13, weight="bold"),
                                       text_color=accent)
            title_label.pack(side="left")
            count_label = ctk.CTkLabel(header, text="0", width=26, height=22,
                                        corner_radius=6, fg_color=p["surface_alt"],
                                        text_color=p["muted"], font=ctk.CTkFont(size=12, weight="bold"))
            count_label.pack(side="right")
            self.head[name] = (title_label, count_label)
            ctk.CTkFrame(column, height=1, fg_color=p["border"]).pack(fill="x", padx=9)
            self.body[name] = ctk.CTkScrollableFrame(column, fg_color="transparent", corner_radius=0)
            self.body[name].pack(fill="both", expand=True, padx=3, pady=5)

        self.refresh()
        self.lift()
        self.focus()
        bring_front(self)

    def sort_key(self, e):
        d = days_to(e.get("follow") or e.get("deadline") or "")
        return (d is None, d if d is not None else 0, e.get("added", ""))

    def info(self, e):
        p = self.ui
        out = []
        if e["status"] == "Intressant":
            d = days_to(e.get("deadline") or "")
            if d is not None:
                out.append((f"⏰ Sista ansökningsdag {'har gått ut' if d < 0 else 'idag' if d == 0 else f'om {d} d'}",
                            p["danger"] if d <= 2 else p["warning"] if d <= 7 else p["quiet"]))
        if e["status"] in ("Ansökt", "Intervju"):
            a = days_to(e.get("applied") or "")
            if a is not None and e["status"] == "Ansökt":
                out.append((f"Ansökt för {-a} d sedan", p["quiet"]))
            d = days_to(e.get("follow") or "")
            if d is not None:
                out.append((f"📞 {'Försenad ' + str(-d) + ' d' if d < 0 else 'Följ upp idag' if d == 0 else f'Följ upp om {d} d'}",
                            p["danger"] if d < 0 else p["warning"] if d == 0 else p["muted"]))
        if e["status"] == "Erbjudande":
            out.append(("Erbjudande!", p["success"]))
        if e.get("notes"):
            out.append(("“" + e["notes"].replace("\n", " ")[:70] + "”", p["quiet"]))
        return out

    def refresh(self):
        p = self.ui
        for name, stages in COLUMNS:
            for w in self.body[name].winfo_children():
                w.destroy()
            items = sorted([e for e in self.app.track.values() if e["status"] in stages], key=self.sort_key)
            title_label, count_label = self.head[name]
            title_label.configure(text=T(name))
            count_label.configure(text=str(len(items)))
            for e in items:
                self.card(self.body[name], e)
        for key, (value, stages) in self.stat_values.items():
            value.configure(text=str(sum(1 for e in self.app.track.values() if e["status"] in stages)))
        due = self.app.track_due()
        if due:
            self.due.configure(
                text="  ⏰  " + "   ·   ".join(t for _, t in due[:4]) +
                     (f"   (+{len(due) - 4} till)" if len(due) > 4 else ""),
                fg_color=p["warning_surface"], height=34,
            )
        else:
            self.due.configure(text="", fg_color="transparent", height=0)

    def card(self, parent, e):
        p = self.ui
        c = ctk.CTkFrame(parent, fg_color=p["surface_alt"], corner_radius=9,
                         border_width=1, border_color=p["border"])
        c.pack(fill="x", padx=4, pady=5)
        title_label = ctk.CTkLabel(
            c, text=e["title"], font=ctk.CTkFont(size=13, weight="bold"),
            text_color=p["text"], wraplength=180, justify="left", anchor="w",
        )
        title_label.pack(anchor="w", fill="x", padx=10, pady=(10, 3))
        self.app.bind_wrap(title_label, c, inset=34, minimum=125)
        who = " · ".join(x for x in (e["company"], e["place"]) if x)
        if who:
            who_label = ctk.CTkLabel(
                c, text=who, text_color=p["muted"], font=ctk.CTkFont(size=13),
                wraplength=180, justify="left",
            )
            who_label.pack(anchor="w", fill="x", padx=10, pady=(0, 5))
            self.app.bind_wrap(who_label, c, inset=34, minimum=125)
        for text, color in self.info(e):
            info_label = ctk.CTkLabel(
                c, text=text, text_color=color, font=ctk.CTkFont(size=13),
                wraplength=180, justify="left",
            )
            info_label.pack(anchor="w", fill="x", padx=10, pady=2)
            self.app.bind_wrap(info_label, c, inset=34, minimum=125)
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x", padx=8, pady=(8, 9))
        menu = ctk.CTkOptionMenu(row, values=[T(x) for x in STAGES], width=112,
                                 height=28, corner_radius=7,
                                 fg_color=p["accent"], button_color=p["accent"],
                                 button_hover_color=p["accent_hover"],
                                 command=lambda status, e=e: self.move(e, U(status)))
        menu.set(T(e["status"]))
        menu.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(row, text="✎", width=30, height=28, corner_radius=7,
                      fg_color=p["surface"], hover_color=p["surface_hover"],
                      text_color=p["text"], command=lambda e=e: EntryDialog(self.app, e)).pack(side="left", padx=(4, 0))
        if e.get("url"):
            ctk.CTkButton(row, text="↗", width=30, height=28, corner_radius=7,
                          fg_color=p["surface"], hover_color=p["surface_hover"],
                          text_color=p["text"], command=lambda u=e["url"]: webbrowser.open(u)).pack(side="left", padx=(4, 0))

    def move(self, e, status):
        self.app.track_set_status(e, status)
        self.app.after_track_change()

    def add(self):
        EntryDialog(self.app, {"id": "", "url": "", "title": "", "company": "", "place": "",
                               "source": "Manuell", "status": "Ansökt", "added": iso_today(),
                               "applied": None, "follow": None, "deadline": None, "notes": "",
                               "contact": "", "log": []}, new=True)

    def export(self):
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="ansokningar.csv",
                                            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow([T(x) for x in ["Status", "Titel", "Arbetsgivare", "Plats", "Ansökt",
                                      "Följ upp", "Sista ansökningsdag", "Anteckningar",
                                      "Kontakt", "Länk"]])
            for e in sorted(self.app.track.values(), key=lambda x: STAGES.index(x["status"])):
                w.writerow([T(e["status"]), e["title"], e["company"], e["place"], e.get("applied") or "",
                            e.get("follow") or "", e.get("deadline") or "",
                            e.get("notes", "").replace("\n", " "),
                            e.get("contact", "").replace("\n", " "), e["url"]])


class RadarDialog(ctk.CTkToplevel):
    """A calm, animated market overview built from the user's collected job history."""

    def __init__(self, app):
        super().__init__(app)
        self.app, self.ui = app, app.ui
        self.title("Marknadsradar")
        self.geometry("1200x840")
        self.minsize(940, 700)
        self.configure(fg_color=self.ui["canvas"])
        self._radar_angle = 0
        self._radar_after = None
        self._chart_progress = 0.0
        self._chart_after = None
        self._chart_data = []

        p = self.ui
        shell = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        shell.pack(fill="both", expand=True, padx=26, pady=22)

        header = ctk.CTkFrame(
            shell, fg_color=p["surface"], corner_radius=18,
            border_width=1, border_color=p["border"],
        )
        header.pack(fill="x", pady=(0, 18))
        title_area = ctk.CTkFrame(header, fg_color="transparent")
        title_area.pack(side="left", fill="x", expand=True, padx=24, pady=22)
        ctk.CTkLabel(
            title_area, text=T("MARKNADSÖVERSIKT"),
            font=ctk.CTkFont(size=11, weight="bold"), text_color=p["accent_text"],
        ).pack(anchor="w", pady=(0, 6))
        ctk.CTkLabel(
            title_area, text="Marknadsradar",
            font=ctk.CTkFont(size=28, weight="bold"), text_color=p["text"],
        ).pack(anchor="w")
        radar_intro = ctk.CTkLabel(
            title_area, text="Se mönster, aktivitet och förändringar i annonserna som dina sökningar fångar upp.",
            font=ctk.CTkFont(size=13), text_color=p["muted"],
            wraplength=640, justify="left",
        )
        radar_intro.pack(anchor="w", fill="x", pady=(6, 0))
        app.bind_wrap(radar_intro, title_area, inset=42, minimum=240)
        radar_wrap = ctk.CTkFrame(
            header, fg_color=p["surface_alt"], corner_radius=18,
            border_width=1, border_color=p["border"], width=142, height=142,
        )
        radar_wrap.pack(side="right", padx=18, pady=14)
        radar_wrap.pack_propagate(False)
        self.radar_canvas = TkCanvas(
            radar_wrap, width=136, height=136,
            bg=p["surface_alt"], highlightthickness=0, bd=0,
        )
        self.radar_canvas.pack(expand=True, fill="both")

        hist, today = app.hist, dt.date.today()
        if not hist:
            self._section(shell, "Din marknad börjar här")
            empty = ctk.CTkFrame(shell, fg_color=p["surface"], corner_radius=14,
                                 border_width=1, border_color=p["border"])
            empty.pack(fill="x", pady=(0, 12))
            ctk.CTkLabel(empty, text="Ingen historik ännu",
                         font=ctk.CTkFont(size=17, weight="bold"),
                         text_color=p["text"]).pack(anchor="w", padx=20, pady=(20, 5))
            empty_help = ctk.CTkLabel(
                empty,
                text="När du söker efter jobb samlar Nornix statistik över annonser, arbetsgivare, orter och ord i rubriker. "
                     "Efter några sökningar börjar den här vyn visa mönster och förändringar.",
                text_color=p["muted"], wraplength=740, justify="left",
                font=ctk.CTkFont(size=13),
            )
            empty_help.pack(anchor="w", fill="x", padx=20, pady=(0, 20))
            app.bind_wrap(empty_help, empty, inset=48, minimum=260)
            self._start_radar()
            self._bring_forward()
            return

        oldest = min(v[0] for v in hist.values())
        days = [today - dt.timedelta(days=i) for i in range(13, -1, -1)]
        by_day = Counter(v[0] for v in hist.values())
        lim14 = (today - dt.timedelta(days=13)).isoformat()
        lim7 = (today - dt.timedelta(days=6)).isoformat()
        last14 = [v for v in hist.values() if v[0] >= lim14]
        recent = [v for v in hist.values() if v[0] >= lim7]
        prev = [v for v in hist.values() if lim14 <= v[0] < lim7]
        sources = Counter(v[3] for v in last14)
        employers = Counter(v[1] for v in last14 if v[1])
        places = Counter((v[4] or "").split(",")[0].strip() for v in last14 if v[4])
        words = lambda rows: Counter(
            w for v in rows for w in set(re.findall(r"[a-zåäö][a-zåäö\-]{2,}", v[2].lower()))
            if w not in STOP
        )
        wr, wp = words(recent), words(prev)

        summary = ctk.CTkFrame(shell, fg_color="transparent")
        summary.pack(fill="x", pady=(0, 16))
        metrics = (
            (f"{len(hist):,}".replace(",", " "), "Totalt i historiken", "accent_text"),
            (f"{len(last14):,}".replace(",", " "), "Senaste 14 dagarna", "success"),
            (str(len(sources)), "Aktiva källor", "muted"),
        )
        for i, (value, label, tone) in enumerate(metrics):
            card = ctk.CTkFrame(summary, fg_color=p["surface"], corner_radius=12,
                                border_width=1, border_color=p["border"])
            card.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0))
            summary.grid_columnconfigure(i, weight=1)
            ctk.CTkLabel(card, text=label, text_color=p["muted"],
                         font=ctk.CTkFont(size=13)).pack(anchor="w", padx=17, pady=(13, 3))
            ctk.CTkLabel(card, text=value, text_color=p[tone],
                         font=ctk.CTkFont(size=25, weight="bold")).pack(anchor="w", padx=17, pady=(0, 13))

        ctk.CTkLabel(
            shell, text=f"Insamling sedan {oldest}  ·  Baserat på annonser som dina sökningar har hittat",
            text_color=p["quiet"], font=ctk.CTkFont(size=12)
        ).pack(anchor="w", pady=(0, 8))

        activity = self._panel(shell, "Annonsaktivitet", "Antal annonser per dag · senaste 14 dagarna")
        self._chart_data = [(f"{d:%d/%m}", by_day.get(d.isoformat(), 0)) for d in days]
        self.chart = TkCanvas(activity, height=226, bg=p["surface"], highlightthickness=0, bd=0)
        self.chart.pack(fill="x", expand=True, padx=4, pady=(0, 4))
        self.chart.bind("<Configure>", lambda _e: self._draw_chart())

        lower = ctk.CTkFrame(shell, fg_color="transparent")
        lower.pack(fill="x", pady=(12, 0))
        for column in (0, 1):
            lower.grid_columnconfigure(column, weight=1, uniform="radar")
        self._rows_panel(lower, 0, 0, "Jobbkällor", sources.most_common(7))
        self._rows_panel(lower, 0, 1, "Arbetsgivare med flest annonser", employers.most_common(8))
        self._rows_panel(lower, 1, 0, "Vanligaste orter", places.most_common(8))
        self._rows_panel(lower, 1, 1, "Ord som återkommer i rubriker", wr.most_common(8))

        trend = self._panel(shell, "Förändringar", "Ord som ökar jämfört med föregående vecka")
        if len(prev) >= 30 and len(recent) >= 30:
            rising = sorted(
                ((w, round(100 * (n / len(recent)) /
                 max(0.3, (wp.get(w, 0) / len(prev))) - 100))
                 for w, n in wr.items() if n >= 3),
                key=lambda x: -x[1]
            )[:8]
            rising = [(w, pct) for w, pct in rising if pct > 0]
            if rising:
                self._rank_rows(trend, [(f"{w}  ·  +{pct} %", pct) for w, pct in rising])
            else:
                ctk.CTkLabel(trend, text="Inga tydliga ökningar just nu.",
                             text_color=p["muted"]).pack(anchor="w", padx=8, pady=8)
        else:
            trend_help = ctk.CTkLabel(
                trend,
                text="Det behövs fler annonser över flera dagar för att jämföra veckorna på ett meningsfullt sätt.",
                text_color=p["muted"], wraplength=720, justify="left",
                font=ctk.CTkFont(size=13),
            )
            trend_help.pack(anchor="w", fill="x", padx=8, pady=8)
            app.bind_wrap(trend_help, trend, inset=36, minimum=240)

        self._start_radar()
        self._animate_chart()
        self._bring_forward()

    def _section(self, parent, title):
        ctk.CTkLabel(parent, text=title, font=ctk.CTkFont(size=15, weight="bold"),
                     text_color=self.ui["text"]).pack(anchor="w", pady=(6, 8))

    def _panel(self, parent, title, subtitle=None):
        p = self.ui
        card = ctk.CTkFrame(parent, fg_color=p["surface"], corner_radius=13,
                            border_width=1, border_color=p["border"])
        card.pack(fill="x", pady=6)
        self._section(card, title)
        # Reposition title padding consistently inside the panel.
        for child in card.winfo_children():
            if isinstance(child, ctk.CTkLabel):
                child.pack_configure(padx=16, pady=(14, 2))
                break
        if subtitle:
            ctk.CTkLabel(card, text=subtitle, text_color=p["quiet"],
                         font=ctk.CTkFont(size=12)).pack(anchor="w", padx=16, pady=(0, 6))
        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="x", padx=12, pady=(0, 12))
        return body

    def _rows_panel(self, parent, row, column, title, items):
        panel = ctk.CTkFrame(parent, fg_color=self.ui["surface"], corner_radius=13,
                             border_width=1, border_color=self.ui["border"])
        panel.grid(row=row, column=column, sticky="nsew",
                   padx=(0, 6) if column == 0 else (6, 0), pady=6)
        ctk.CTkLabel(panel, text=title, text_color=self.ui["text"],
                     font=ctk.CTkFont(size=14, weight="bold")).pack(anchor="w", padx=16, pady=(14, 10))
        body = ctk.CTkFrame(panel, fg_color="transparent")
        body.pack(fill="x", padx=12, pady=(0, 12))
        self._rank_rows(body, items)

    def _rank_rows(self, parent, items):
        p = self.ui
        if not items:
            ctk.CTkLabel(parent, text="Ingen data för perioden.",
                         text_color=p["quiet"], font=ctk.CTkFont(size=13)).pack(anchor="w", padx=4, pady=5)
            return
        maximum = max((value for _, value in items), default=1) or 1
        for name, value in items:
            row = ctk.CTkFrame(parent, fg_color="transparent")
            row.pack(fill="x", pady=4)
            name_label = ctk.CTkLabel(
                row, text=str(name), width=174, anchor="w", justify="left",
                wraplength=174, text_color=p["text"], font=ctk.CTkFont(size=13),
            )
            name_label.pack(side="left", fill="y")
            self.app.bind_wrap(name_label, row, inset=230, minimum=125)
            bar = ctk.CTkProgressBar(row, height=7, progress_color=p["accent"],
                                     fg_color=p["surface_alt"], corner_radius=4)
            bar.set(value / maximum)
            bar.pack(side="left", fill="x", expand=True, padx=(8, 10))
            ctk.CTkLabel(row, text=str(value), width=34, anchor="e",
                         text_color=p["muted"], font=ctk.CTkFont(size=12)).pack(side="right")

    def _draw_chart(self):
        if not hasattr(self, "chart") or not self.chart.winfo_exists():
            return
        p = self.ui
        canvas = self.chart
        width = max(480, canvas.winfo_width())
        height = max(190, canvas.winfo_height())
        canvas.delete("all")
        data = self._chart_data
        maximum = max((value for _, value in data), default=0) or 1
        left, right, top, base = 26, width - 18, 24, height - 38
        plot_h = base - top
        for step in range(4):
            y = top + plot_h * step / 3
            canvas.create_line(left, y, right, y, fill=p["border"], dash=(2, 4))
        count = max(1, len(data))
        slot = (right - left) / count
        progress = self._chart_progress
        for i, (label, value) in enumerate(data):
            delay = i * 0.035
            local = max(0.0, min(1.0, (progress - delay) / 0.72))
            eased = 1 - (1 - local) ** 3
            x0 = left + i * slot + slot * 0.22
            x1 = left + (i + 1) * slot - slot * 0.22
            bar_h = plot_h * (value / maximum) * eased
            y0 = base - bar_h
            if value:
                canvas.create_rectangle(x0, y0, x1, base, fill=p["accent"], outline="")
            if progress >= 0.78:
                canvas.create_text((x0 + x1) / 2, max(top - 5, y0 - 10),
                                   text=str(value), fill=p["muted"], font=("Segoe UI", 8))
            canvas.create_text((x0 + x1) / 2, height - 16, text=label,
                               fill=p["quiet"], font=("Segoe UI", 8))

    def _animate_chart(self):
        if not hasattr(self, "chart") or not self.chart.winfo_exists():
            return
        self._chart_progress = min(1.0, self._chart_progress + 0.055)
        self._draw_chart()
        if self._chart_progress < 1.0:
            self._chart_after = self.after(34, self._animate_chart)
        else:
            self._chart_after = None

    @staticmethod
    def _blend_colour(background, foreground, amount):
        """Blend two #RRGGBB colours for a lightweight Canvas sweep gradient."""
        bg = tuple(int(background[i:i + 2], 16) for i in (1, 3, 5))
        fg = tuple(int(foreground[i:i + 2], 16) for i in (1, 3, 5))
        values = tuple(round(a + (b - a) * amount) for a, b in zip(bg, fg))
        return "#" + "".join(f"{value:02x}" for value in values)

    def _draw_radar(self):
        """Draw the static radar grid once; animation updates only the sweep layer."""
        if not self.winfo_exists() or not self.radar_canvas.winfo_exists():
            return
        canvas = self.radar_canvas
        p = self.ui
        width = max(80, canvas.winfo_width())
        height = max(80, canvas.winfo_height())
        canvas.delete("all")
        self._radar_cx, self._radar_cy = width / 2, height / 2
        self._radar_radius = min(width, height) * 0.39
        cx, cy, radius = self._radar_cx, self._radar_cy, self._radar_radius
        for scale in (1.0, 0.66, 0.33):
            r = radius * scale
            canvas.create_oval(cx-r, cy-r, cx+r, cy+r, outline=p["border"], width=1, tags="grid")
        canvas.create_line(cx-radius, cy, cx+radius, cy, fill=p["border"], tags="grid")
        canvas.create_line(cx, cy-radius, cx, cy+radius, fill=p["border"], tags="grid")
        # A few fixed signal points make the radar feel connected to real activity.
        for angle, distance in ((42, .62), (218, .76), (292, .42)):
            import math
            a = math.radians(angle)
            x, y = cx + radius * distance * math.cos(a), cy - radius * distance * math.sin(a)
            canvas.create_oval(x-2, y-2, x+2, y+2, fill=p["success"], outline="", tags="grid")
        self._draw_radar_sweep()

    def _draw_radar_sweep(self):
        if not self.winfo_exists() or not self.radar_canvas.winfo_exists():
            return
        import math
        canvas, p = self.radar_canvas, self.ui
        cx, cy, radius = self._radar_cx, self._radar_cy, self._radar_radius
        canvas.delete("sweep")
        # Layered sectors create a soft trailing glow without requiring image assets.
        angle = math.radians(self._radar_angle)
        spread = math.radians(54)
        steps = 12
        for i in range(steps):
            a0 = angle - spread * (i + 1) / steps
            a1 = angle - spread * i / steps
            strength = 0.025 + (1 - i / steps) * 0.105
            fill = self._blend_colour(p["surface"], p["accent"], strength)
            points = [cx, cy]
            for j in range(5):
                a = a0 + (a1 - a0) * j / 4
                points.extend((cx + radius * math.cos(a), cy - radius * math.sin(a)))
            canvas.create_polygon(*points, fill=fill, outline="", tags="sweep")
        ex, ey = cx + radius * math.cos(angle), cy - radius * math.sin(angle)
        canvas.create_line(cx, cy, ex, ey, fill=p["accent_text"], width=2, tags="sweep")
        pulse = 2.5 + (math.sin(math.radians(self._radar_pulse)) + 1) * 1.2
        canvas.create_oval(cx-pulse, cy-pulse, cx+pulse, cy+pulse,
                           fill=p["accent"], outline="", tags="sweep")

    def _start_radar(self):
        self._radar_pulse = 0
        self._draw_radar()
        self._radar_after = self.after(85, self._tick_radar)
        self.radar_canvas.bind("<Configure>", lambda _e: self._draw_radar())
        self.bind("<Destroy>", self._stop_radar, add="+")

    def _tick_radar(self):
        if not self.winfo_exists() or not self.radar_canvas.winfo_exists():
            return
        self._radar_angle = (self._radar_angle - 2.2) % 360
        self._radar_pulse = (self._radar_pulse + 12) % 360
        self._draw_radar_sweep()
        self._radar_after = self.after(85, self._tick_radar)

    def _stop_radar(self, event=None):
        if event is not None and event.widget is not self:
            return
        for attr in ("_radar_after", "_chart_after"):
            callback = getattr(self, attr, None)
            if callback:
                try:
                    self.after_cancel(callback)
                except Exception:
                    pass
                setattr(self, attr, None)

    def _bring_forward(self):
        self.lift()
        self.focus()
        bring_front(self)


class CustomDialog(ctk.CTkToplevel):
    """Lägg till och testa arbetsgivares publika karriärsidor."""

    def __init__(self, app):
        super().__init__(app)
        self.app, self.msgs, self.busy, self.ui = app, [], False, app.ui
        p = self.ui
        self.title("Egna jobbsidor")
        self.geometry("920x820")
        self.minsize(760, 650)
        self.configure(fg_color=p["canvas"])

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=22, pady=(18, 8))
        ctk.CTkLabel(header, text="Egna jobbsidor",
                     font=ctk.CTkFont(size=22, weight="bold"),
                     text_color=p["text"]).pack(anchor="w")
        ctk.CTkLabel(header, text="Anslut arbetsgivares publika karriärsidor till dina sökningar.",
                     text_color=p["muted"], font=ctk.CTkFont(size=13)).pack(anchor="w", pady=(3, 0))

        info = ctk.CTkFrame(self, fg_color=p["surface"], corner_radius=10,
                            border_width=1, border_color=p["border"])
        info.pack(fill="x", padx=22, pady=7)
        source_intro = ctk.CTkLabel(
            info,
            text="En rad per sida: Namn | adress. Klistra in adressen till en arbetsgivares karriärsida eller jobblista. "
                 "Nornix känner igen Teamtailor, Lever, Greenhouse, Workable, Ashby, SmartRecruiters, Recruitee, Personio "
                 "och Varbi, samt RSS och annonsdata för Google (JSON-LD). Har arbetsgivaren en egen domän kan du skriva "
                 "till exempel teamtailor:namn. Sidor som ritas av JavaScript går tyvärr inte att läsa. Använd Testa för att "
                 "kontrollera vilka sidor som fungerar.",
            text_color=p["muted"], wraplength=640, justify="left",
            font=ctk.CTkFont(size=13),
        )
        source_intro.pack(anchor="w", fill="x", padx=14, pady=12)
        app.bind_wrap(source_intro, info, inset=38, minimum=220)

        editor = ctk.CTkFrame(self, fg_color=p["surface"], corner_radius=10,
                              border_width=1, border_color=p["border"])
        editor.pack(fill="x", padx=22, pady=7)
        ctk.CTkLabel(editor, text="KÄLLOR",
                     text_color=p["quiet"], font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=12, pady=(10, 4))
        self.box = ctk.CTkTextbox(editor, height=150, corner_radius=8,
                                  fg_color=p["surface_alt"], border_color=p["border"],
                                  text_color=p["text"])
        self.box.pack(fill="x", padx=12, pady=(0, 12))
        self.box.insert("1.0", "\n".join(f"{c['name']} | {c['url']}" for c in app.custom_sources))

        suggestions = ctk.CTkFrame(self, fg_color=p["surface"], corner_radius=10,
                                   border_width=1, border_color=p["border"])
        suggestions.pack(fill="x", padx=22, pady=7)
        ctk.CTkLabel(suggestions, text="FÖRSLAG PÅ ARBETSGIVARE",
                     text_color=p["quiet"], font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=12, pady=(10, 4))
        fr = ctk.CTkFrame(suggestions, fg_color="transparent")
        fr.pack(fill="x", padx=8, pady=(0, 10))
        for i, (name, url) in enumerate(SUGGESTED_EMPLOYERS):
            button = ctk.CTkButton(
                fr, text=name, height=38, width=120, corner_radius=9,
                fg_color=p["surface_alt"], hover_color=p["surface_hover"],
                text_color=p["text"], font=ctk.CTkFont(size=12),
                command=lambda name=name, url=url: self.add(name, url),
            )
            button.grid(row=i // 5, column=i % 5, padx=4, pady=4, sticky="ew")
        for col in range(5):
            fr.grid_columnconfigure(col, weight=1)

        status = ctk.CTkFrame(self, fg_color=p["surface_alt"], corner_radius=9)
        status.pack(fill="both", expand=True, padx=22, pady=7)
        ctk.CTkLabel(status, text="TESTRESULTAT",
                     text_color=p["quiet"], font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=12, pady=(9, 3))
        self.out = ctk.CTkLabel(
            status, text="Testa dina sidor för att se vilka som kan läsas.",
            justify="left", anchor="nw", wraplength=640, text_color=p["muted"],
            font=ctk.CTkFont(size=13),
        )
        self.out.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        app.bind_wrap(self.out, status, inset=36, minimum=220)

        footer = ctk.CTkFrame(self, fg_color=p["sidebar"], corner_radius=0,
                              border_width=1, border_color=p["border"])
        footer.pack(fill="x", side="bottom")
        ctk.CTkButton(footer, text="Testa", width=90, height=36,
                      fg_color=p["surface_alt"], hover_color=p["surface_hover"],
                      text_color=p["text"], command=self.test).pack(side="left", padx=20, pady=11)
        ctk.CTkButton(footer, text="Spara", width=110, height=36,
                      fg_color=p["accent"], hover_color=p["accent_hover"],
                      command=self.save).pack(side="right", padx=(6, 20), pady=11)
        ctk.CTkButton(footer, text="Avbryt", width=90, height=36,
                      fg_color="transparent", border_width=1, border_color=p["border"],
                      text_color=p["muted"], command=self.destroy).pack(side="right", padx=6, pady=11)
        self.lift()
        self.focus()
        bring_front(self)

    def add(self, name, url):
        current = self.box.get("1.0", "end").strip()
        if url not in current:
            self.box.insert("end", ("\n" if current else "") + f"{name} | {url}")

    def items(self):
        out = []
        for line in self.box.get("1.0", "end").splitlines():
            line = line.strip()
            if not line:
                continue
            name, _, url = line.partition("|") if "|" in line else ("", "", line)
            url = url.strip()
            if url and not url.startswith("http") and not re.match(r"^[a-z]+:[^/\s]", url, re.I):
                url = "https://" + url
            if url:
                out.append({"name": name.strip() or re.sub(r"^https?://(www\.)?", "", url).split("/")[0], "url": url})
        return out

    def test(self):
        if self.busy:
            return
        self.busy, self.msgs = True, [T("Testar…")]
        self.out.configure(text="Testar sidorna…", text_color=self.ui["muted"])
        threading.Thread(target=self._test, args=(self.items(),), daemon=True).start()
        self.after(300, self.poll)

    def _test(self, items):
        for item in items:
            try:
                jobs, fmt = read_custom(item["name"], item["url"])
                self.msgs.append(T(f"✔ {item['name']}: {len(jobs)} annonser ({T(fmt)})"))
            except Exception as e:
                self.msgs.append(T(f"✖ {item['name']}: {T(str(e))}"))
        self.busy = False

    def poll(self):
        try:
            self.out.configure(text="\n".join(self.msgs))
            if self.busy:
                self.after(300, self.poll)
        except tk.TclError:
            pass

    def save(self):
        self.app.custom_sources = self.items()
        self.app.save_settings()
        self.app.status.configure(
            text=f"{len(self.app.custom_sources)} egna jobbsidor sparade – bocka i “Egna sidor” och sök.",
            text_color=self.ui["success"],
        )
        self.destroy()


TRANSIT_VER = []  # vilken Transitous-version som svarar ("v6" eller "v5") – upptäcks vid första anropet
TRANSIT_DAILY_LIMIT = 250  # håller oss långt under Transitous gräns på ca 720 ruttförfrågningar per dygn
SKILLS = """excel,word,powerpoint,outlook,office 365,microsoft 365,visma,sap,workday,hogia,fortnox,agda,hr-system,hris,teamtailor,jobylon,reachmee,
varbi,linkedin,lönehantering,lönespecialist,löneadministration,rekrytering,onboarding,offboarding,introduktion,arbetsrätt,kollektivavtal,
anställningsavtal,förhandling,medarbetarsamtal,personalansvar,arbetsmiljö,rehabilitering,sjukfrånvaro,kompetensutveckling,utbildning,intervju,
urval,annonsering,employer branding,analys,rapportering,statistik,power bi,sql,python,handläggning,ärendehantering,diarieföring,offentlig sektor,
myndighet,kommun,projektledning,koordinering,administration,kundservice,dokumentation,budget,upphandling,gdpr,personal,hr,engelska""".replace("\n", "").split(",")
CV_STOP = set("""arbete arbetat arbetade arbetar ansvarade ansvar ansvarig erfarenhet erfarenheter kunskaper kunskap goda mycket samt även
 inom under mellan genom bland dessa detta andra annat andras olika flera samarbete samarbeta ansvarar jobbade jobbar tidigare nuvarande
 telefon epost e-post adress personnummer referenser lämnas begäran svenska körkort""".split())


def fmt_min(m):
    return f"{m} min" if m < 60 else (f"{m // 60} h {m % 60} min" if m % 60 else f"{m // 60} h")


def next_weekday_utc(hour=8):
    """Nästa vardag kl 08:00 lokal tid, som UTC-sträng (en rimlig 'pendlingstid' att räkna restid till)."""
    d = dt.date.today() + dt.timedelta(days=1)
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return dt.datetime.combine(d, dt.time(hour)).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def plan_minutes(data):
    """Tolkar ett MOTIS/Transitous-svar: kortaste kollektivtrafikresan, annars (kort) promenad."""
    def secs(it):
        if it.get("duration") is not None:
            return float(it["duration"])
        p = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return (p(it["endTime"]) - p(it["startTime"])).total_seconds()
    best = None
    for it in data.get("itineraries") or []:
        try:
            s = secs(it)
        except Exception:
            continue
        best = s if best is None else min(best, s)
    if best is not None:
        return round(best / 60), "transit"
    walks = []
    for it in data.get("direct") or []:
        try:
            walks.append(secs(it))
        except Exception:
            pass
    if walks and min(walks) <= 45 * 60:
        return round(min(walks) / 60), "walk"
    return None, "none"


def transit_plan(home, dest, ua):
    """Restid med kollektivtrafik via Transitous (öppen tjänst, ingen nyckel). Returnerar (minuter, läge)."""
    last = None
    for ver in ([TRANSIT_VER[0]] if TRANSIT_VER else ["v6", "v5"]):
        r = requests.get(f"https://api.transitous.org/api/{ver}/plan",
                         params={"fromPlace": f"{home[0]},{home[1]}", "toPlace": f"{dest[0]},{dest[1]}", "time": next_weekday_utc(),
                                 "arriveBy": "true", "numItineraries": 3, "maxTransfers": 4, "maxTravelTime": 240},
                         headers={"User-Agent": ua}, timeout=40)
        if r.status_code in (404, 405):
            last = r
            continue
        if r.status_code == 429:
            raise Blocked("Transitous begränsar just nu (HTTP 429)")
        r.raise_for_status()
        if not TRANSIT_VER:
            TRANSIT_VER.append(ver)
        return plan_minutes(r.json())
    raise RuntimeError(f"Transitous plan-API hittades inte (HTTP {last.status_code if last is not None else '?'})")


def ics_text(events):
    """events: (uid, datum, rubrik, beskrivning) -> iCalendar-text med heldagshändelser och en påminnelse kl 09:00."""
    esc = lambda s: str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    def fold(line):
        b, out = line.encode("utf-8"), []
        while len(b) > 73:
            cut = 73
            while (b[cut] & 0xC0) == 0x80:
                cut -= 1
            out.append(b[:cut].decode("utf-8"))
            b = b[cut:]
        out.append(b.decode("utf-8"))
        return "\r\n ".join(out)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Nornix//SV", "CALSCALE:GREGORIAN", "METHOD:PUBLISH"]
    for uid, day, title, desc in events:
        lines += ["BEGIN:VEVENT", f"UID:{uid}@nornix", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
                  f"DTEND;VALUE=DATE:{day + dt.timedelta(days=1):%Y%m%d}", f"SUMMARY:{esc(title)}", f"DESCRIPTION:{esc(desc)}",
                  "BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{esc(title)}", "TRIGGER:PT9H", "END:VALARM", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(x) for x in lines) + "\r\n"


def read_cv(path):
    """Läser text ur PDF, Word (.docx) eller textfil. Allt sker lokalt."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        if not importable("pypdf"):
            if getattr(sys, "frozen", False):
                raise RuntimeError("PDF-läsning (pypdf) ingår inte i den här .exe-filen – spara CV:t som Word (.docx) eller text.")
            pip_install(["pypdf"])
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(path).pages)
    if ext == ".docx":
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "ignore")
        return html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"</w:p>", "\n", xml)))
    with open(path, encoding="utf-8", errors="ignore") as f:
        return f.read()


def cv_suggest(text):
    """Föreslår nyckelord: kända kompetenser som finns i CV:t + vanliga ord."""
    skills = [s for s in SKILLS if (r := word_re(s)) and r[0].search(text)]
    words = Counter(w for w in re.findall(r"[a-zåäö][a-zåäö\-]{4,}", text.lower()) if w not in STOP and w not in CV_STOP)
    known = {norm(s) for s in skills}
    common = [w for w, n in words.most_common(60) if n >= 2 and norm(w) not in known][:25]
    return skills, common


def selftest():
    """Snabba kontroller av kärnlogiken (körs av diagnosknappen och med --selftest)."""
    res = []

    def t(name, fn):
        try:
            res.append((name, bool(fn())))
        except Exception as e:
            res.append((f"{name} ({type(e).__name__}: {e})", False))
    jb = lambda **k: job(k.pop("title", "x"), k.pop("company", ""), k.pop("place", ""), None, "u", "X", **k)
    t("UI-paletter", lambda: (lambda dark, light: set(dark) == set(light) and
        dark["canvas"] != light["canvas"] and all(k in dark for k in ("accent", "accent_text", "surface", "danger", "success")))(
        palette_for("dark"), palette_for("light")))
    def pillow_available():
        image_module = import_module("PIL.Image")
        draw_module = import_module("PIL.ImageDraw")
        image = image_module.new("RGBA", (2, 2), (0, 0, 0, 0))
        draw_module.Draw(image).point((0, 0), fill=(255, 255, 255, 255))
        return image.getpixel((0, 0)) == (255, 255, 255, 255)
    t("Pillow för navigeringsikoner", pillow_available)
    def light_theme_mapping():
        global APPEARANCE_MODE
        previous = APPEARANCE_MODE
        try:
            APPEARANCE_MODE = "light"
            converted = _theme_kwargs({
                "text_color": "#c3c9d9", "fg_color": "#14161c",
                "bg_color": "#4ade80", "foreground": "#f87171",
            })
            return converted == {
                "text_color": "#334155", "fg_color": "#edf1f7",
                "bg_color": "#15803d", "foreground": "#be123c",
            }
        finally:
            APPEARANCE_MODE = previous
    t("Light mode maps legacy widget colours", light_theme_mapping)
    t("norm", lambda: norm("HR-Generalist, Västerås") == "hr generalist västerås")
    t("titelmatchning", lambda: matches(jb(title="Senior HR Generalist"), "HR-generalist") and not matches(jb(title="Kock"), "Rekryterare"))
    t("rekryter-stam", lambda: matches(jb(title="Rekryteringsansvarig"), "Rekryterare"))
    t("290 kommuner / 21 län", lambda: len(KOM2LAN) == 290 and len(LAN) == 21)
    t("platsfilter", lambda: make_loc_filter(["Uppsala län"], ["Västerås"])(jb(place="Knivsta")) and not make_loc_filter(["Uppsala län"], [])(jb(place="Stockholm")))
    t("datum Idag/Igår", lambda: lj_date("Idag") is not None and lj_date("Igår") < lj_date("Idag"))
    t("sista ansökningsdag", lambda: deadline_days(jb(det={"deadline": dt.datetime.now() + dt.timedelta(days=3)})) == 3)
    t("vikariat", lambda: emp_kind(jb(title="Vikariat HR")) == "Vikariat")
    t("matchning", lambda: Matcher({"want": ["rekryter"], "key": [], "excl": ["bemanning"]}).score(jb(title="Rekryterare"))["pct"] == 100)
    t("uteslutna ord", lambda: Matcher({"want": [], "key": [], "excl": ["bemanning"]}).score(jb(title="x", snippet="Bemanning AB"))["excl"] == ["bemanning"])
    t("fågelväg Sthlm–Gbg", lambda: 380 < haversine((59.33, 18.07), (57.71, 11.97)) < 410)
    t("restid: kortaste resa", lambda: plan_minutes({"itineraries": [{"duration": 3000}, {"duration": 2400}]}) == (40, "transit"))
    t("restid: ingen förbindelse", lambda: plan_minutes({"itineraries": [], "direct": []}) == (None, "none"))
    t("tidsformat", lambda: fmt_min(45) == "45 min" and fmt_min(80) == "1 h 20 min" and fmt_min(120) == "2 h")
    t("kalenderfil", lambda: "BEGIN:VEVENT" in ics_text([("a", dt.date(2027, 1, 5), "Följ upp åäö; test, 1", "x" * 200)]) and all(len(l.encode()) <= 75 for l in ics_text([("a", dt.date(2027, 1, 5), "å" * 80, "x")]).split("\r\n")))
    t("CV-nyckelord", lambda: "excel" in cv_suggest("Jag kan Excel och rekrytering, Excel dagligen")[0])
    t("översättning", lambda: U(T("Alla källor")) == "Alla källor" and T("Idag") in ("Idag", "Today"))
    t("distans/hybrid", lambda: work_mode(jb(snippet="Vi erbjuder hybridarbete")) == "Hybrid" and work_mode(jb(title="Remote HR")) == "Distans" and work_mode(jb(title="Kock")) is None)
    t("källstandard", lambda: set(MAIN_SOURCES) <= set(SOURCES) and not set(MAIN_SOURCES) & set(EXPERIMENTAL))
    t("JobAd Links normalisering", lambda: (lambda j: bool(j and j["title"] == "HR-administratör" and j["company"] == "Exempel AB" and j["place"] == "Stockholm" and j["url"] == "https://example.se/jobb/1"))(
        jobadlink_job({"headline": "HR-administratör", "employer": {"name": "Exempel AB"}, "workplace_address": {"municipality": "Stockholm"}, "publication_date": "2026-12-01", "url": "https://example.se/jobb/1"})))
    t("JobAd Links Elasticsearch-träff", lambda: (lambda j: bool(j and j["title"] == "Controller" and j["url"] == "https://example.se/controller"))(
        jobadlink_job({"_source": {"headline": "Controller", "source_links": [{"url": "https://example.se/controller"}]}})))
    t("JobAd Links väljer URL, inte källnamn", lambda: (lambda j: bool(j and j["url"] == "https://example.se/job/1"))(
        jobadlink_job({"headline": "Administratör", "source_links": {"label": "Indeed", "url": "https://example.se/job/1"}})))
    def english_ui_copy():
        global LANG
        previous = LANG
        try:
            LANG = "en"
            phrases = (
                "Fler filter ▾", "Så funkar det", "🔎 Sök jobb", "ARBETSYTA",
                "ANNONSINFORMATION", "ANNONSTEXT", "VAD ÄR NYTT", "TESTRESULTAT",
                "FÖRSLAG PÅ ARBETSGIVARE", "Välj arbetsområde", "SPRÅK", "STATUS OCH DATUM",
                "STATUSHISTORIK", "Spara ändringar", "Redigera ansökan",
                "VILKA JOBBTITLAR SÖKER DU?", "VAR VILL DU JOBBA?",
                "SÅ GÅR NORNIX FÖRSIKTIGT FRAM", "Vad är nytt",
                "Sök", "Inställn.", "Sparat", "Sökresultat", "Sök jobb",
                "Sök, filtrera och hitta relevanta möjligheter.",
                "Arbetsflöde", "Organisera", "Preferenser",
                "Dina verktyg för att organisera och förfina jobbsökningen.",
                "Anpassa hur Nornix fungerar på den här datorn.",
            )
            return all(T(phrase) != phrase for phrase in phrases)
        finally:
            LANG = previous
    t("nya texter översätts", english_ui_copy)
    t("versionsjämförelse", lambda: is_newer("1.10", "1.9") and not is_newer("v1.0", "1.0") and not is_newer("senaste", "1.0") and parse_version("v2.1.3") == (2, 1, 3))
    t("rekryteringssystem", lambda: detect_ats("https://jobs.lever.co/spotify") == ("lever", "spotify") and detect_ats("teamtailor:polestar") == ("teamtailor", "polestar")
      and detect_ats("https://acme.recruitee.com/") == ("recruitee", "acme") and detect_ats("https://ki.varbi.com")[0] == "varbi" and detect_ats("https://example.com") is None)
    t("distansjobb för Sverige", lambda: remote_location_ok("Worldwide") and remote_location_ok("Europe") and not remote_location_ok("USA only") and remote_location_ok(""))
    t("ISO-datum med tidszon", lambda: parse_date("2026-01-01T12:30:45.123+02:00") == dt.datetime.fromisoformat("2026-01-01T12:30:45.123+02:00").astimezone().replace(tzinfo=None))
    t("ISO-datum med Z", lambda: parse_date("2026-01-01T12:30:45Z") == dt.datetime.fromisoformat("2026-01-01T12:30:45+00:00").astimezone().replace(tzinfo=None))
    t("datum utan klockslag", lambda: parse_date("2026-01-01") == dt.datetime(2026, 1, 1))
    t("dubbletter skiljer på ort", lambda: job_dedupe_keys({"title":"Administratör","company":"Kommunen","place":"Strängnäs","url":""}) != job_dedupe_keys({"title":"Administratör","company":"Kommunen","place":"Eskilstuna","url":""}))
    t("olika annonslänkar hålls isär", lambda: job_dedupe_keys({"title":"Administratör","company":"Kommunen","place":"Strängnäs","url":"https://example.com/job/1"}) != job_dedupe_keys({"title":"Administratör","company":"Kommunen","place":"Strängnäs","url":"https://example.com/job/2"}))
    t("samma annonslänk dedupliceras", lambda: job_dedupe_keys({"title":"A","company":"B","place":"C","url":"https://example.com/job/1"}) == job_dedupe_keys({"title":"X","company":"Y","place":"Z","url":"https://example.com/job/1"}))
    t("API-nyckel maskeras", lambda: "[REDACTED]" in redact_sensitive("https://jooble.org/api/test-secret") and "test-secret" not in redact_sensitive("https://jooble.org/api/test-secret"))
    def storage_roundtrip():
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "state.json")
            payload = {"jobs": [{"title": "Administratör"}], "count": 1}
            return save_json(path, payload) and load_json(path, {}) == payload
    t("JSON-lagring i separat modul", storage_roundtrip)
    t("Credential Manager-modul kan läsas", lambda: isinstance(read_credential(), str))
    def cache_singleflight():
        calls, calls_lock = [0], threading.Lock()
        cache_key = ("selftest-singleflight", time.monotonic_ns())
        def loader():
            with calls_lock:
                calls[0] += 1
            time.sleep(0.03)
            return [{"id": 1}]
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: cached(cache_key, loader), range(6)))
        return calls[0] == 1 and all(result == [{"id": 1}] for result in results)
    t("Cache samordnar samtidiga hämtningar", cache_singleflight)
    return res


class HiddenDialog(ctk.CTkToplevel):
    """Dolda annonser – ångra enskilda eller alla."""

    def __init__(self, app):
        super().__init__(app)
        self.app, self.ui = app, app.ui
        p = self.ui
        self.title("Dolda annonser")
        self.geometry("820x700")
        self.minsize(620, 520)
        self.configure(fg_color=p["canvas"])
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=20, pady=(18, 10))
        self.count = ctk.CTkLabel(top, text="", font=ctk.CTkFont(size=20, weight="bold"),
                                  text_color=p["text"])
        self.count.pack(side="left")
        ctk.CTkButton(top, text="Ångra alla", width=110, height=34,
                      fg_color=p["danger_surface"], hover_color=p["danger"],
                      text_color=p["danger"], command=self.all).pack(side="right")
        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        self.refresh()
        self.lift()
        self.focus()
        bring_front(self)

    def refresh(self):
        p = self.ui
        for w in self.body.winfo_children():
            w.destroy()
        urls = sorted(self.app.hidden, key=lambda u: norm((self.app.hidden_info.get(u) or {}).get("t", u)))
        self.count.configure(text=f"{len(urls)} dolda annonser")
        if not urls:
            empty = ctk.CTkFrame(self.body, fg_color=p["surface"], corner_radius=10)
            empty.pack(fill="x", padx=5, pady=8)
            ctk.CTkLabel(empty, text="Inga dolda annonser",
                         font=ctk.CTkFont(size=14, weight="bold"),
                         text_color=p["text"]).pack(anchor="w", padx=14, pady=(13, 2))
            ctk.CTkLabel(empty, text="Annonser du döljer visas här och kan återställas när som helst.",
                         text_color=p["muted"]).pack(anchor="w", padx=14, pady=(0, 13))
            return
        for u in urls[:300]:
            info = self.app.hidden_info.get(u) or {}
            row = ctk.CTkFrame(self.body, fg_color=p["surface"], corner_radius=9,
                               border_width=1, border_color=p["border"])
            row.pack(fill="x", padx=5, pady=4)
            text = (info.get("t") or u) + (f"  ·  {info['c']}" if info.get("c") else "")
            hidden_label = ctk.CTkLabel(
                row, text=text, anchor="w", justify="left",
                wraplength=560, text_color=p["text"], font=ctk.CTkFont(size=13),
            )
            hidden_label.pack(side="left", fill="x", expand=True, padx=12, pady=10)
            self.app.bind_wrap(hidden_label, row, inset=126, minimum=220)
            ctk.CTkButton(row, text="Ångra", width=76, height=30,
                          fg_color=p["surface_alt"], hover_color=p["surface_hover"],
                          text_color=p["text"], command=lambda u=u: self.one(u)).pack(side="right", padx=10)

    def one(self, u):
        self.app.unhide(u)
        self.refresh()

    def all(self):
        self.app.unhide_all()
        self.refresh()


class CVDialog(ctk.CTkToplevel):
    """Importera CV lokalt och välj vilka nyckelord som ska användas i matchningen."""

    def __init__(self, app):
        super().__init__(app)
        self.app, self.result, self.vars, self.ui = app, None, {}, app.ui
        p = self.ui
        self.title("Importera CV")
        self.geometry("900x800")
        self.minsize(720, 620)
        self.configure(fg_color=p["canvas"])
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=22, pady=(18, 8))
        ctk.CTkLabel(header, text="Importera CV",
                     font=ctk.CTkFont(size=22, weight="bold"),
                     text_color=p["text"]).pack(anchor="w")
        ctk.CTkLabel(header, text="CV:t läses lokalt. Endast de nyckelord du väljer läggs till i matchningen.",
                     text_color=p["muted"], font=ctk.CTkFont(size=13)).pack(anchor="w", pady=(3, 0))
        select_card = ctk.CTkFrame(self, fg_color=p["surface"], corner_radius=10,
                                   border_width=1, border_color=p["border"])
        select_card.pack(fill="x", padx=22, pady=8)
        ctk.CTkButton(select_card, text="Välj CV-fil…", width=140, height=36,
                      fg_color=p["accent"], hover_color=p["accent_hover"],
                      command=self.pick).pack(side="left", padx=12, pady=12)
        self.msg = ctk.CTkLabel(select_card, text="PDF, Word (.docx) eller textfil",
                                text_color=p["muted"], wraplength=620,
                                justify="left", anchor="w")
        self.msg.pack(side="left", fill="x", expand=True, padx=5)
        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=15, pady=(0, 8))
        footer = ctk.CTkFrame(self, fg_color=p["sidebar"], corner_radius=0,
                              border_width=1, border_color=p["border"])
        footer.pack(fill="x", side="bottom")
        self.dest = tk.StringVar(value="want")
        ctk.CTkRadioButton(footer, text="Önskade ord", variable=self.dest, value="want",
                           text_color=p["text"], fg_color=p["accent"],
                           hover_color=p["accent_hover"]).pack(side="left", padx=(18, 8), pady=13)
        ctk.CTkRadioButton(footer, text="Extra viktiga (×3)", variable=self.dest, value="key",
                           text_color=p["text"], fg_color=p["accent"],
                           hover_color=p["accent_hover"]).pack(side="left", padx=8, pady=13)
        ctk.CTkButton(footer, text="Lägg till valda ord", height=36, width=160,
                      fg_color=p["accent"], hover_color=p["accent_hover"],
                      command=self.add).pack(side="right", padx=18, pady=11)
        self.lift()
        self.focus()
        bring_front(self)

    def pick(self):
        path = filedialog.askopenfilename(filetypes=[("CV", "*.pdf *.docx *.txt *.md"), ("Alla filer", "*.*")])
        if path:
            self.result = None
            self.msg.configure(text="Läser filen…")
            threading.Thread(target=self._read, args=(path,), daemon=True).start()
            self.after(300, self.poll)

    def _read(self, path):
        try:
            self.result = ("ok", read_cv(path))
        except Exception as e:
            log_error("Läsa CV", e)
            self.result = ("err", str(e))

    def poll(self):
        try:
            if self.result is None:
                self.after(300, self.poll)
            elif self.result[0] == "err":
                self.msg.configure(text=f"Kunde inte läsa filen: {self.result[1]}", text_color=self.ui["danger"])
            else:
                self.show(self.result[1])
        except tk.TclError:
            pass

    def show(self, text):
        p = self.ui
        for w in self.body.winfo_children():
            w.destroy()
        self.vars = {}
        skills, common = cv_suggest(text)
        self.msg.configure(text=f"Läste {len(text)} tecken. Kontrollera de förvalda orden och välj bort sådant som inte stämmer.",
                           text_color=p["success"])

        def group(title, words, on):
            if not words:
                return
            card = ctk.CTkFrame(self.body, fg_color=p["surface"], corner_radius=10,
                                border_width=1, border_color=p["border"])
            card.pack(fill="x", padx=6, pady=6)
            ctk.CTkLabel(card, text=title, font=ctk.CTkFont(size=13, weight="bold"),
                         text_color=p["text"]).pack(anchor="w", padx=12, pady=(10, 4))
            grid = ctk.CTkFrame(card, fg_color="transparent")
            grid.pack(fill="x", padx=8, pady=(0, 10))
            for i, word in enumerate(words):
                v = tk.BooleanVar(value=on)
                self.vars[word] = v
                ctk.CTkCheckBox(grid, text=word, variable=v, text_color=p["text"],
                                fg_color=p["accent"], hover_color=p["accent_hover"],
                                border_color=p["border"]).grid(row=i // 3, column=i % 3,
                                                               sticky="w", padx=7, pady=4)
            for col in range(3):
                grid.grid_columnconfigure(col, weight=1)

        group("Kompetenser som finns i ditt CV", skills, True)
        group("Vanliga ord i ditt CV · välj själv", common, False)

    def add(self):
        chosen = [word for word, variable in self.vars.items() if variable.get()]
        if chosen:
            self.app.add_match_words(chosen, self.dest.get() == "key")
        self.destroy()


class WelcomeDialog(ctk.CTkToplevel):
    """Första start: hjälp användaren välja språk, jobbtitlar och område."""

    def __init__(self, app):
        super().__init__(app)
        self.app, self.ui = app, app.ui
        p = self.ui
        self.title("Välkommen till Nornix")
        self.geometry("620x820")
        self.minsize(540, 700)
        self.configure(fg_color=p["canvas"])

        content = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        content.pack(fill="both", expand=True, padx=18, pady=(18, 8))
        hero = ctk.CTkFrame(content, fg_color=p["surface"], corner_radius=13,
                            border_width=1, border_color=p["border"])
        hero.pack(fill="x", padx=5, pady=5)
        ctk.CTkLabel(hero, text="Välkommen till Nornix",
                     font=ctk.CTkFont(size=24, weight="bold"),
                     text_color=p["text"]).pack(anchor="w", padx=16, pady=(16, 4))
        welcome_intro = ctk.CTkLabel(
            hero, text="Samla nya jobbannonser från flera källor och håll ordning på nästa steg.",
            text_color=p["muted"], wraplength=460, justify="left", font=ctk.CTkFont(size=13),
        )
        welcome_intro.pack(anchor="w", fill="x", padx=16, pady=(0, 15))
        app.bind_wrap(welcome_intro, hero, inset=42, minimum=220)

        language = ctk.CTkFrame(content, fg_color=p["surface"], corner_radius=10)
        language.pack(fill="x", padx=5, pady=6)
        ctk.CTkLabel(language, text="SPRÅK", text_color=p["quiet"],
                     font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=12, pady=(9, 2))
        lang_row = ctk.CTkFrame(language, fg_color="transparent")
        lang_row.pack(fill="x", padx=10, pady=(0, 9))
        ctk.CTkOptionMenu(lang_row, values=["Svenska", "English"], variable=app.lang_var,
                          command=app.change_language, width=150,
                          fg_color=p["surface_alt"], button_color=p["surface_alt"],
                          button_hover_color=p["surface_hover"],
                          text_color=p["text"]).pack(side="left")

        titles = ctk.CTkFrame(content, fg_color=p["surface"], corner_radius=10)
        titles.pack(fill="x", padx=5, pady=6)
        ctk.CTkLabel(titles, text="VILKA JOBBTITLAR SÖKER DU?",
                     text_color=p["quiet"], font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=12, pady=(10, 2))
        title_help = ctk.CTkLabel(
            titles, text="Skriv en titel per rad eller separera med komma, till exempel Projektledare, Ekonom.",
            text_color=p["muted"], wraplength=460, justify="left",
            font=ctk.CTkFont(size=13),
        )
        title_help.pack(anchor="w", fill="x", padx=12)
        app.bind_wrap(title_help, titles, inset=36, minimum=220)
        self.box = ctk.CTkTextbox(titles, height=100, corner_radius=8,
                                  fg_color=p["surface_alt"], border_color=p["border"],
                                  text_color=p["text"])
        self.box.pack(fill="x", padx=12, pady=10)

        location = ctk.CTkFrame(content, fg_color=p["surface"], corner_radius=10)
        location.pack(fill="x", padx=5, pady=6)
        ctk.CTkLabel(location, text="VAR VILL DU JOBBA?",
                     text_color=p["quiet"], font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=12, pady=(10, 5))
        ctk.CTkButton(location, text="📍 Välj län och kommuner", height=34,
                      fg_color=p["surface_alt"], hover_color=p["surface_hover"],
                      text_color=p["text"], command=lambda: LocDialog(app)).pack(anchor="w", padx=12, pady=(0, 12))

        steps = ctk.CTkFrame(content, fg_color=p["surface_alt"], corner_radius=10,
                             border_width=1, border_color=p["border"])
        steps.pack(fill="x", padx=5, pady=6)
        ctk.CTkLabel(steps, text="SÅ FUNKAR DET",
                     text_color=p["quiet"], font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=13, pady=(10, 4))
        for line in (
            "1. Välj jobbtitlar och plats under Sök jobb i sidomenyn.",
            "2. Tryck på Sök nya jobb längst ner i sidomenyn.",
            "3. Öppna en annons för mer information, följ arbetsgivare eller spara ansökan.",
        ):
            step_label = ctk.CTkLabel(
                steps, text=line, text_color=p["muted"],
                wraplength=460, justify="left", font=ctk.CTkFont(size=13),
            )
            step_label.pack(anchor="w", fill="x", padx=13, pady=3)
            app.bind_wrap(step_label, steps, inset=36, minimum=220)

        footer = ctk.CTkFrame(self, fg_color=p["sidebar"], corner_radius=0,
                              border_width=1, border_color=p["border"])
        footer.pack(fill="x", side="bottom")
        ctk.CTkButton(footer, text="ℹ Källor och rättvis användning",
                      fg_color="transparent", hover_color=p["surface_hover"],
                      text_color=p["muted"],
                      command=lambda: SourcesInfoDialog(app)).pack(side="left", padx=16, pady=12)
        ctk.CTkButton(footer, text="Kom igång", width=130, height=38,
                      fg_color=p["accent"], hover_color=p["accent_hover"],
                      font=ctk.CTkFont(size=13, weight="bold"),
                      command=self.go).pack(side="right", padx=16, pady=10)
        self.lift()
        self.focus()
        bring_front(self)

    def go(self):
        for title in parse_words(self.box.get("1.0", "end")):
            self.app.add_title(title.strip(), True)
        self.app.settings["welcomed"] = True
        self.app.save_settings()
        self.app.status.configure(text="Välkommen! Tryck på Sök när du är redo.",
                                  text_color=self.ui["success"])
        self.destroy()


class HelpDialog(ctk.CTkToplevel):
    """Kort, visuellt strukturerad handledning."""

    def __init__(self, app):
        super().__init__(app)
        self.ui = app.ui
        p = self.ui
        self.title("Så funkar det")
        self.geometry("780x760")
        self.minsize(640, 580)
        self.configure(fg_color=p["canvas"])
        sc = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        sc.pack(fill="both", expand=True, padx=20, pady=18)
        ctk.CTkLabel(sc, text="Så funkar det",
                     font=ctk.CTkFont(size=23, weight="bold"),
                     text_color=p["text"]).pack(anchor="w", padx=6, pady=(2, 3))
        ctk.CTkLabel(sc, text="En snabb genomgång av Nornix viktigaste arbetsflöde.",
                     text_color=p["muted"], font=ctk.CTkFont(size=13)).pack(anchor="w", padx=6, pady=(0, 10))
        for number, (heading, body) in enumerate(HELP_STEPS, 1):
            card = ctk.CTkFrame(sc, fg_color=p["surface"], corner_radius=10,
                                border_width=1, border_color=p["border"])
            card.pack(fill="x", padx=5, pady=5)
            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=13, pady=(11, 3))
            marker = ctk.CTkLabel(row, text=str(number), width=25, height=25,
                                  corner_radius=7, fg_color=p["accent_soft"],
                                  text_color=p["accent_text"], font=ctk.CTkFont(size=13, weight="bold"))
            marker.pack(side="left")
            ctk.CTkLabel(row, text=T(heading), font=ctk.CTkFont(size=13, weight="bold"),
                         text_color=p["text"]).pack(side="left", padx=9)
            body_label = ctk.CTkLabel(
                card, text=T(body), text_color=p["muted"],
                wraplength=520, justify="left", font=ctk.CTkFont(size=13),
            )
            body_label.pack(anchor="w", fill="x", padx=49, pady=(0, 13))
            app.bind_wrap(body_label, card, inset=76, minimum=220)
        ctk.CTkButton(sc, text="ℹ Källor och rättvis användning",
                      fg_color=p["surface_alt"], hover_color=p["surface_hover"],
                      text_color=p["text"],
                      command=lambda: SourcesInfoDialog(app)).pack(anchor="w", padx=5, pady=12)
        self.lift()
        self.focus()
        bring_front(self)


class SourcesInfoDialog(ctk.CTkToplevel):
    """Öppen information om datakällor, begränsningar och ansvarsfull användning."""

    def __init__(self, app):
        super().__init__(app)
        self.ui = app.ui
        p = self.ui
        self.title("Källor och rättvis användning")
        self.geometry("860x860")
        self.minsize(700, 620)
        self.configure(fg_color=p["canvas"])
        sc = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        sc.pack(fill="both", expand=True, padx=20, pady=18)
        ctk.CTkLabel(sc, text="Källor och rättvis användning",
                     font=ctk.CTkFont(size=23, weight="bold"),
                     text_color=p["text"]).pack(anchor="w", padx=5, pady=(2, 3))
        info_intro = ctk.CTkLabel(
            sc, text="Så hämtar Nornix annonser, vad varje källa tillför och vilka begränsningar som gäller.",
            text_color=p["muted"], wraplength=600, justify="left",
            font=ctk.CTkFont(size=13),
        )
        info_intro.pack(anchor="w", fill="x", padx=5, pady=(0, 12))
        app.bind_wrap(info_intro, sc, inset=30, minimum=240)
        for name, badge, description in SOURCE_INFO:
            card = ctk.CTkFrame(sc, fg_color=p["surface"], corner_radius=10,
                                border_width=1, border_color=p["border"])
            card.pack(fill="x", padx=5, pady=5)
            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=13, pady=(10, 2))
            ctk.CTkLabel(top, text=T(name), font=ctk.CTkFont(size=13, weight="bold"),
                         text_color=p["text"]).pack(side="left")
            status_color = p["warning"] if badge[0] in "⚠🚫" else p["success"]
            ctk.CTkLabel(top, text=T(badge), text_color=status_color,
                         font=ctk.CTkFont(size=12, weight="bold")).pack(side="right")
            description_label = ctk.CTkLabel(
                card, text=T(description), text_color=p["muted"],
                wraplength=600, justify="left", font=ctk.CTkFont(size=13),
            )
            description_label.pack(anchor="w", fill="x", padx=13, pady=(2, 11))
            app.bind_wrap(description_label, card, inset=38, minimum=220)

        fair = ctk.CTkFrame(sc, fg_color=p["surface_alt"], corner_radius=10,
                            border_width=1, border_color=p["border"])
        fair.pack(fill="x", padx=5, pady=(12, 5))
        ctk.CTkLabel(fair, text="SÅ GÅR NORNIX FÖRSIKTIGT FRAM",
                     text_color=p["quiet"], font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=13, pady=(11, 5))
        for line in FAIR_USE:
            fair_label = ctk.CTkLabel(
                fair, text="•  " + T(line), text_color=p["muted"],
                wraplength=600, justify="left", font=ctk.CTkFont(size=13),
            )
            fair_label.pack(anchor="w", fill="x", padx=13, pady=3)
            app.bind_wrap(fair_label, fair, inset=38, minimum=220)
        ctk.CTkLabel(fair, text="", height=5).pack()
        self.lift()
        self.focus()
        bring_front(self)


def parse_version(v):
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", str(v or ""))
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def is_newer(latest, current=APP_VERSION):
    a, b = parse_version(latest), parse_version(current)
    return bool(a and b and a > b)


def fetch_latest_release():
    """Hämtar releaseinformation och SHA-256-kontrollsumman för installationsfilen."""
    r = requests.get(f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest",
                     headers={"Accept": "application/vnd.github+json", "User-Agent": f"Nornix/{APP_VERSION}"}, timeout=12)
    r.raise_for_status()
    d = r.json()
    ver = parse_version(d.get("tag_name")) or parse_version(d.get("name"))
    assets = d.get("assets") or []
    setup = next((a for a in assets if a.get("name") == "Nornix-Setup.exe"), None)
    checksum = next((a for a in assets if a.get("name") == "Nornix-Setup.exe.sha256"), None)
    asset_url = (setup or {}).get("browser_download_url") or f"https://github.com/{GITHUB_REPO}/releases/latest/download/Nornix-Setup.exe"
    digest = (setup or {}).get("digest") or ""
    sha256 = digest.split(":", 1)[1].strip().lower() if digest.lower().startswith("sha256:") else ""
    if not sha256 and checksum:
        cr = requests.get(checksum.get("browser_download_url"), timeout=12)
        cr.raise_for_status()
        match = re.search(r"\b([a-fA-F0-9]{64})\b", cr.text)
        sha256 = match.group(1).lower() if match else ""
    return {"version": ".".join(map(str, ver)) if ver else None, "notes": (d.get("body") or "").strip()[:1500],
            "page": d.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases",
            "asset": asset_url, "sha256": sha256 or None}


class UpdateDialog(ctk.CTkToplevel):
    """Uppdateringsdialog med samma visuella grund som resten av Nornix."""

    def __init__(self, app, info):
        super().__init__(app)
        self.app, self.info, self.ui = app, info, app.ui
        p = self.ui
        self.title("Ny version av Nornix")
        self.geometry("680x620")
        self.minsize(580, 500)
        self.configure(fg_color=p["canvas"])

        root = ctk.CTkFrame(self, fg_color="transparent")
        root.pack(fill="both", expand=True, padx=22, pady=20)
        hero = ctk.CTkFrame(root, fg_color=p["surface"], corner_radius=12,
                            border_width=1, border_color=p["border"])
        hero.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(hero, text=f"Nornix {info['version']} finns!",
                     font=ctk.CTkFont(size=22, weight="bold"),
                     text_color=p["text"]).pack(anchor="w", padx=16, pady=(15, 3))
        ctk.CTkLabel(hero, text=f"Du har version {APP_VERSION}.",
                     text_color=p["muted"], font=ctk.CTkFont(size=13)).pack(anchor="w", padx=16, pady=(0, 14))

        notes_card = ctk.CTkFrame(root, fg_color=p["surface"], corner_radius=10,
                                  border_width=1, border_color=p["border"])
        notes_card.pack(fill="both", expand=True)
        ctk.CTkLabel(notes_card, text="VAD ÄR NYTT",
                     text_color=p["quiet"], font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=13, pady=(11, 3))
        text_area = ctk.CTkFrame(notes_card, fg_color="transparent")
        text_area.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        box = TkText(text_area, wrap="word", bg=p["surface_alt"], fg=p["text"],
                     insertbackground=p["text"], selectbackground=p["accent"],
                     relief="flat", padx=14, pady=12, height=11,
                     font=("Segoe UI", 10))
        box.pack(fill="both", expand=True)
        box.insert("1.0", info["notes"] or T("Det finns inga nyhetsanteckningar för den här versionen."))
        box.configure(state="disabled")

        self.msg = ctk.CTkLabel(root, text="", text_color=p["muted"],
                                wraplength=500, justify="left")
        self.msg.pack(anchor="w", pady=(10, 0))
        self.bar = ctk.CTkProgressBar(root, progress_color=p["accent"],
                                      fg_color=p["surface_alt"])
        self.bar.set(0)
        bar = ctk.CTkFrame(root, fg_color="transparent")
        bar.pack(fill="x", pady=(14, 0))
        primary_text = "⬇ Ladda ner och installera" if getattr(sys, "frozen", False) else "⬇ Öppna nedladdningssidan"
        self.main = ctk.CTkButton(bar, text=primary_text, height=36,
                                  fg_color=p["accent"], hover_color=p["accent_hover"],
                                  command=self.go)
        self.main.pack(side="left")
        ctk.CTkButton(bar, text="Vad är nytt", height=36,
                      fg_color=p["surface_alt"], hover_color=p["surface_hover"],
                      text_color=p["text"], command=lambda: webbrowser.open(info["page"])).pack(side="left", padx=7)
        ctk.CTkButton(bar, text="Senare", height=36, fg_color="transparent",
                      border_width=1, border_color=p["border"],
                      text_color=p["muted"], command=self.destroy).pack(side="right")
        ctk.CTkButton(bar, text="Hoppa över version", height=36,
                      fg_color="transparent", hover_color=p["surface_hover"],
                      text_color=p["muted"],
                      command=lambda: (app.skip_version(info["version"]), self.destroy())).pack(side="right", padx=6)
        self.lift()
        self.focus()
        bring_front(self)

    def go(self):
        if getattr(sys, "frozen", False) and sys.platform.startswith("win"):
            self.main.configure(state="disabled")
            self.bar.pack(fill="x", pady=(10, 0))
            self.app.install_update(self.info, self)
        else:
            # macOS-distributionen är en .app-zip; lämna användaren på releasen
            # så att hen kan hämta och ersätta appen manuellt.
            webbrowser.open(self.info["asset"] if sys.platform.startswith("win") else self.info["page"])


# ───────────────────────── Huvudfönster ─────────────────────────
ctk.set_appearance_mode(APPEARANCE_MODE)
ctk.set_default_color_theme("blue")
PAGE = 60  # färre widgets vid första visningen ger snabbare och jämnare list-rendering


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.ui = UI_PALETTE
        self.configure(fg_color=self.ui["canvas"])
        self.title("Nornix")
        self.geometry("1440x900")
        try:
            self.iconbitmap(resource_path("nornix.ico"))
        except Exception:
            pass
        self.minsize(1240, 740)
        self.q = queue.Queue()
        self.searching, self.cancel = False, threading.Event()
        self.jobs, self.vis, self.last_titles, self.last_args = [], [], [], {"rest": [], "full": [], "hours": 48}
        self.src_lbl, self.unknown_hidden, self.searched = {}, 0, False
        self.title_vars, self.source_vars = {}, {}
        self.settings = load_json(SETTINGS_FILE, {})
        self.appearance_mode = APPEARANCE_MODE
        # Migrate legacy plaintext keys into the native credential store when possible.
        legacy_key = self.settings.get("jooble_key", "")
        if (sys.platform.startswith("win") or sys.platform == "darwin") and legacy_key and not read_credential():
            if write_credential(legacy_key):
                self.settings.pop("jooble_key", None)
                save_json(SETTINGS_FILE, self.settings)
        g = self.settings.get("geometry") or ""
        if re.match(r"^\d+x\d+", g):
            self.geometry(re.match(r"^\d+x\d+", g).group(0))  # minns fönstrets storlek (inte position – kan hamna utanför skärmen)
        self.contact, self.transit, self.transit_busy, self.last_hidden = self.settings.get("contact", ""), load_json(RESTID_FILE, {}), False, []
        self.match_cfg = {"want": [], "key": [], "excl": [], "hide_excl": True, **self.settings.get("match", {})}
        self.follow = list(self.settings.get("follow", []))
        self.matcher, self.excl_hidden, self.card_refs = Matcher(self.match_cfg), 0, []
        self.update_info, self.update_dlg = None, None
        self.skipped_version, self.last_update_check = self.settings.get("skipped_version", ""), self.settings.get("last_update_check", 0)
        self.track = {e["id"]: e for e in load_json(ANSOK_FILE, []) if isinstance(e, dict) and e.get("id")}
        self.track_win, self.hist, self.geo, self.geo_busy = None, load_json(HIST_FILE, {}), load_json(GEO_FILE, {}), False
        self.home, self.custom_sources = self.settings.get("home"), list(self.settings.get("custom", []))
        self.store = load_json(STATE_FILE, {"seen": {}, "hidden": []})
        self.hidden = set(self.store.get("hidden", []))
        self.hidden_info = dict(self.store.get("hidden_info", {}))
        self.selected = {k for k in self.settings.get("kommuner", []) if k in KOM2LAN}
        self.token, self.shown, self.more, self._deb = 0, 0, None, None
        self.f_title = ctk.CTkFont(size=16, weight="bold")
        self.f_body, self.f_small = ctk.CTkFont(size=14), ctk.CTkFont(size=13)
        self.f_badge = ctk.CTkFont(size=13, weight="bold")
        self.report_callback_exception = self.on_tk_error
        self.build()
        self.refresh_loc()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.bind("<F5>", lambda e: None if self.searching else self.start())
        self.bind("<Control-f>", lambda e: self.focus_filter_entry())
        self.bind("<Control-Shift-F>", lambda e: self.toggle_toolbar())
        self.bind("<Control-z>", lambda e: self.undo_hide() if self.focus_get() is not getattr(self.fq_entry, "_entry", None) else None)
        self.bind("<Escape>", lambda e: self.fq.set(""))
        self.refresh_status()
        self.refresh_my()
        self.refresh_track_label()
        self.refresh_home()
        self.after(100, self.poll)
        self.after(700, self.announce_due)
        self.after(600, self.maybe_welcome)
        self.after(3000, self.auto_update_check)
        self.after(80, self.render)
        self.after(1800, self.auto_start)

    def save_settings(self):
        s = {"titles": {t: v.get() for t, v in self.title_vars.items()},
             "sources2": {t: v.get() for t, v in self.source_vars.items()},
             "hours": self.hours.get(), "strict": self.strict.get(),
             "undated": self.undated.get(), "kommuner": sorted(self.selected), "general": self.general.get(),
             "filters": {"dead": U(self.fdead.get()), "emp": U(self.femp.get()), "hrs": U(self.fhrs.get()), "mt": U(self.fmatch.get()), "dist": U(self.fdist.get()), "wm": U(self.fwork.get())},
             "match": self.match_cfg, "follow": self.follow, "home": self.home, "custom": self.custom_sources,
             "contact": self.contact, "auto": self.auto.get(), "transit": self.use_transit.get(), "remote_any": self.remote_any.get(),
             "update_check": self.update_auto.get(), "last_update_check": self.last_update_check, "skipped_version": self.skipped_version,
             "more_filters": self.filters_open, "filters_expanded_v2": self.filters_open,
             "hide_toolbar": not self.toolbar_open,
              "appearance_mode": self.appearance_mode, "lang": self.lang, "welcomed": self.settings.get("welcomed", False),
             "geometry": (g if isinstance(g := self.geometry(), str) else ""),
             "profiles": self.settings.get("profiles", {}), "profile": self.profile.get()}
        api_key = self.key.get().strip() if hasattr(self, "key") else ""
        key_warning = False
        credential_platform = sys.platform.startswith("win") or sys.platform == "darwin"
        if sys.platform == "darwin":
            key_warning_text = "Kunde inte spara API-nyckeln i macOS-nyckelringen. Den används tills programmet stängs."
            key_delete_warning_text = "Kunde inte ta bort API-nyckeln från macOS-nyckelringen."
        else:
            key_warning_text = "Kunde inte spara API-nyckeln i Windows Autentiseringshanteraren. Den används tills programmet stängs."
            key_delete_warning_text = "Kunde inte ta bort API-nyckeln från Windows Autentiseringshanteraren."
        if credential_platform:
            if api_key:
                key_warning = not write_credential(api_key)
                if not key_warning:
                    self._credential_key_loaded = api_key
                    s.pop("jooble_key", None)
                elif self.settings.get("jooble_key"):
                    # Preserve an existing legacy key if the native store is unavailable.
                    s["jooble_key"] = self.settings["jooble_key"]
            elif getattr(self, "_credential_key_loaded", ""):
                if delete_credential():
                    self._credential_key_loaded = ""
                    s.pop("jooble_key", None)
                else:
                    key_warning = True
                    key_warning_text = key_delete_warning_text
            else:
                # The user may be clearing a legacy plaintext setting.
                s.pop("jooble_key", None)
        else:
            # Keep source-code use on other platforms compatible.
            s["jooble_key"] = api_key
        self.settings = s
        if not save_json(SETTINGS_FILE, s):
            self.status.configure(text=T("Kunde inte spara inställningarna. Kontrollera diskutrymmet och skrivbehörigheten."), text_color="#f87171")
        elif key_warning:
            self.status.configure(text=T(key_warning_text), text_color="#fbbf24")

    def save_state(self):
        self.store["hidden"] = sorted(self.hidden)
        self.store["hidden_info"] = {u: self.hidden_info[u] for u in self.hidden if u in self.hidden_info}
        if not save_json(STATE_FILE, self.store):
            self.q.put(("storage_error", T("Kunde inte spara lokala data. Dina senaste ändringar kan gå förlorade.")))

    def on_tk_error(self, exc_type, exc, tb):
        log_error("Fel i gränssnittet", exc)
        self.status.configure(text=f"⚠ Ett fel inträffade – se felrapport.txt ({exc})", text_color="#f87171")

    def section(self, parent, text):
        """A consistent, legible section label with enough separation to scan."""
        ctk.CTkLabel(
            parent, text=T(text),
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=self.ui["accent_text"],
        ).pack(anchor="w", padx=14, pady=(20, 9))

    @staticmethod
    def bind_wrap(label, container, inset=32, minimum=180):
        """Keep explanatory text inside its real parent width when the window changes."""
        def update(_event=None):
            try:
                width = container.winfo_width()
                if width > 1 and label.winfo_exists():
                    label.configure(wraplength=max(minimum, width - inset))
            except (tk.TclError, AttributeError):
                pass
        container.bind("<Configure>", update, add="+")
        label.bind("<Map>", update, add="+")
        label.after_idle(update)
        return label

    def _update_nav_styles(self):
        if not hasattr(self, "nav_items"):
            return
        due = bool(self.track_due()) if hasattr(self, "track") else False
        p = self.ui
        for key, item in self.nav_items.items():
            active = item["page"] == getattr(self, "current_sidebar_page", None)
            warning = key == "saved" and due
            if warning:
                bg, border, icon, text_fg = p["warning_surface"], p["warning"], item["icon_warning"], p["warning"]
            elif active:
                bg, border, icon, text_fg = p["accent_soft"], p["accent"], item["icon_active"], p["accent_text"]
            else:
                bg, border, icon, text_fg = p["surface"], p["border"], item["icon_normal"], p["muted"]
            item["button"].configure(
                fg_color=bg, border_color=border, text_color=text_fg, image=icon,
            )

    def set_sidebar_page(self, page):
        """Switch between the application's distinct workspaces."""
        if page not in self.sidebar_pages:
            return
        self.sidebar_pages[page].tkraise()
        titles = {
            "search": ("Sök jobb", "Sök, filtrera och hitta relevanta möjligheter."),
            "tools": ("Verktyg", "Dina verktyg för att organisera och förfina jobbsökningen."),
            "settings": ("Inställningar", "Anpassa hur Nornix fungerar på den här datorn."),
        }
        title, caption = titles[page]
        self.workspace_title.configure(text=T(title))
        self.workspace_caption.configure(text=T(caption))
        if page == "search":
            self.nav_start.grid()
        else:
            self.nav_start.grid_remove()
        self.current_sidebar_page = page
        self._update_nav_styles()

    def search_now(self):
        """The global primary action always returns to the search workspace."""
        self.set_sidebar_page("search")
        self.start()

    def build(self):
        st = self.settings
        p = self.ui
        self.grid_columnconfigure(0, weight=0, minsize=164)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)

        # ---------- Slim application rail: navigation is persistent but quiet.
        rail = ctk.CTkFrame(
            self, width=164, corner_radius=0, fg_color=p["sidebar"],
            border_width=0,
        )
        rail.grid(row=0, column=0, rowspan=2, sticky="nsw")
        rail.grid_propagate(False)
        rail.grid_columnconfigure(0, weight=1)
        rail.grid_rowconfigure(1, weight=1)

        brand = ctk.CTkFrame(rail, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="ew", padx=12, pady=(14, 14))
        brand.grid_columnconfigure(1, weight=1)
        mark = ctk.CTkFrame(
            brand, width=46, height=46, corner_radius=14,
            fg_color=p["accent"],
        )
        mark.grid(row=0, column=0, rowspan=2, sticky="w")
        mark.grid_propagate(False)
        ctk.CTkLabel(
            mark, text="N", font=ctk.CTkFont(size=24, weight="bold"),
            text_color=p["on_accent"],
        ).place(relx=0.5, rely=0.5, anchor="center")
        ctk.CTkLabel(
            brand, text="Nornix", font=ctk.CTkFont(size=17, weight="bold"),
            text_color=p["text"],
        ).grid(row=0, column=1, sticky="sw", padx=(10, 0), pady=(2, 0))
        ctk.CTkLabel(
            brand, text="JOBBÖVERSIKT", font=ctk.CTkFont(size=12, weight="bold"),
            text_color=p["quiet"],
        ).grid(row=1, column=1, sticky="nw", padx=(10, 0), pady=(2, 0))

        self.sidebar_page_buttons = {}
        self.nav_items = {}
        from PIL import Image, ImageDraw

        def make_nav_icon(kind, colour):
            """Small, consistent vector-style navigation symbols rendered at runtime."""
            image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            draw = ImageDraw.Draw(image)
            width = 5
            if kind == "search":
                draw.ellipse((8, 7, 42, 41), outline=colour, width=width)
                draw.line((37, 37, 56, 56), fill=colour, width=6)
            elif kind == "saved":
                draw.rounded_rectangle((12, 6, 51, 58), radius=6, outline=colour, width=width)
                draw.line((21, 21, 42, 21), fill=colour, width=4)
                draw.line((21, 31, 42, 31), fill=colour, width=4)
                draw.line((21, 41, 36, 41), fill=colour, width=4)
            elif kind == "radar":
                draw.ellipse((6, 6, 58, 58), outline=colour, width=width)
                draw.ellipse((19, 19, 45, 45), outline=colour, width=3)
                draw.ellipse((29, 29, 35, 35), fill=colour)
                draw.line((32, 32, 51, 13), fill=colour, width=4)
            elif kind == "tools":
                draw.line((13, 51, 43, 21), fill=colour, width=8)
                draw.ellipse((7, 45, 21, 59), outline=colour, width=4)
                draw.line((38, 17, 47, 8), fill=colour, width=7)
                draw.line((46, 8, 56, 18), fill=colour, width=7)
                draw.line((47, 18, 57, 8), fill=colour, width=7)
            elif kind == "settings":
                import math
                cx = cy = 32
                for angle in range(0, 360, 45):
                    a = math.radians(angle)
                    x1, y1 = cx + 20 * math.cos(a), cy + 20 * math.sin(a)
                    x2, y2 = cx + 29 * math.cos(a), cy + 29 * math.sin(a)
                    draw.line((x1, y1, x2, y2), fill=colour, width=6)
                draw.ellipse((13, 13, 51, 51), outline=colour, width=5)
                draw.ellipse((25, 25, 39, 39), outline=colour, width=4)
            return ctk.CTkImage(light_image=image, dark_image=image, size=(23, 23))

        self.nav_icon_images = []

        def nav_button(parent, key, label, command, page=None):
            normal_icon = make_nav_icon(key, p["muted"])
            active_icon = make_nav_icon(key, p["accent_text"])
            warning_icon = make_nav_icon(key, p["warning"])
            self.nav_icon_images.extend((normal_icon, active_icon, warning_icon))
            button = ctk.CTkButton(
                parent, text=T(label), image=normal_icon, compound="left",
                width=140, height=58, corner_radius=10,
                fg_color=p["surface"], hover_color=p["surface_hover"],
                border_width=1, border_color=p["border"], border_spacing=6,
                text_color=p["muted"], font=ctk.CTkFont(size=13, weight="bold"),
                command=command,
            )
            button.pack(fill="x", padx=10, pady=3)
            self.nav_items[key] = {
                "button": button, "page": page,
                "icon_normal": normal_icon, "icon_active": active_icon,
                "icon_warning": warning_icon,
            }
            if page:
                self.sidebar_page_buttons[page] = button
            return button

        rail_nav = ctk.CTkFrame(rail, fg_color="transparent")
        rail_nav.grid(row=1, column=0, sticky="new")
        ctk.CTkLabel(
            rail_nav, text=T("Arbetsflöde"), anchor="w",
            font=ctk.CTkFont(size=12, weight="bold"), text_color=p["quiet"],
        ).pack(fill="x", padx=17, pady=(0, 7))
        self.nav_search = nav_button(rail_nav, "search", "Sök",
                                     lambda: self.set_sidebar_page("search"), "search")
        self.track_btn = nav_button(rail_nav, "saved", "Sparat", self.open_track)
        self.nav_radar = nav_button(rail_nav, "radar", "Radar", lambda: RadarDialog(self))
        separator = ctk.CTkFrame(rail_nav, height=1, fg_color=p["border"], corner_radius=0)
        separator.pack(fill="x", padx=16, pady=(9, 8))
        ctk.CTkLabel(
            rail_nav, text=T("Organisera"), anchor="w",
            font=ctk.CTkFont(size=11, weight="bold"), text_color=p["quiet"],
        ).pack(fill="x", padx=17, pady=(0, 5))
        self.nav_tools = nav_button(rail_nav, "tools", "Verktyg",
                                    lambda: self.set_sidebar_page("tools"), "tools")
        ctk.CTkFrame(rail_nav, height=1, fg_color=p["border"], corner_radius=0).pack(
            fill="x", padx=16, pady=(8, 8)
        )
        ctk.CTkLabel(
            rail_nav, text=T("Preferenser"), anchor="w",
            font=ctk.CTkFont(size=11, weight="bold"), text_color=p["quiet"],
        ).pack(fill="x", padx=17, pady=(0, 5))
        self.nav_settings = nav_button(
            rail_nav, "settings", "Inställningar",
            lambda: self.set_sidebar_page("settings"), "settings",
        )
        # ---------- Workspace header: context on the left, one primary action on the right.
        topbar = ctk.CTkFrame(
            self, height=68, corner_radius=0, fg_color=p["canvas"],
            border_width=0,
        )
        topbar.grid(row=0, column=1, sticky="ew")
        topbar.grid_propagate(False)
        topbar.grid_columnconfigure(0, weight=1)
        heading = ctk.CTkFrame(topbar, fg_color="transparent")
        heading.grid(row=0, column=0, sticky="w", padx=25, pady=10)
        self.workspace_title = ctk.CTkLabel(
            heading, text=T("Sök jobb"),
            font=ctk.CTkFont(size=21, weight="bold"), text_color=p["text"],
        )
        self.workspace_title.pack(anchor="w")
        self.workspace_caption = ctk.CTkLabel(
            heading, text=T("Sök, filtrera och hitta relevanta möjligheter."),
            font=ctk.CTkFont(size=13), text_color=p["muted"],
        )
        self.workspace_caption.pack(anchor="w", pady=(2, 0))
        self.bind_wrap(self.workspace_caption, topbar, inset=220, minimum=170)

        self.nav_start = ctk.CTkButton(
            topbar, text=T("Sök nu"), command=self.search_now, height=38, width=142,
            corner_radius=10, fg_color=p["accent"], hover_color=p["accent_hover"],
            text_color=p["on_accent"], font=ctk.CTkFont(size=13, weight="bold"),
        )
        self.nav_start.grid(row=0, column=1, sticky="e", padx=24, pady=14)

        # ---------- Independent workspaces. Each primary navigation item owns
        # its own content surface so stale search content never sits behind tools/settings.
        work_area = ctk.CTkFrame(self, fg_color=p["canvas"], corner_radius=0)
        work_area.grid(row=1, column=1, sticky="nsew")
        work_area.grid_columnconfigure(0, weight=1)
        work_area.grid_rowconfigure(0, weight=1)

        self.search_page = ctk.CTkFrame(work_area, fg_color=p["canvas"], corner_radius=0)
        self.tools_page = ctk.CTkFrame(work_area, fg_color=p["canvas"], corner_radius=0)
        self.settings_page = ctk.CTkFrame(work_area, fg_color=p["canvas"], corner_radius=0)
        for page in (self.search_page, self.tools_page, self.settings_page):
            page.grid(row=0, column=0, sticky="nsew")
        self.sidebar_pages = {
            "search": self.search_page,
            "tools": self.tools_page,
            "settings": self.settings_page,
        }

        # Search is the only two-pane workspace: a bounded setup panel and
        # a separate results surface with a real, visible gutter.
        self.search_page.grid_columnconfigure(1, weight=1)
        self.search_page.grid_rowconfigure(0, weight=1)
        left = ctk.CTkFrame(
            self.search_page, width=372, corner_radius=16, fg_color=p["surface"],
            border_width=1, border_color=p["border"],
        )
        left.grid(row=0, column=0, sticky="nsew", padx=(20, 16), pady=18)
        left.grid_propagate(False)
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(1, weight=1)

        panel_head = ctk.CTkFrame(left, fg_color="transparent")
        panel_head.grid(row=0, column=0, sticky="ew", padx=17, pady=(15, 6))
        self.panel_title = ctk.CTkLabel(
            panel_head, text=T("Sökinställningar"),
            font=ctk.CTkFont(size=18, weight="bold"), text_color=p["text"],
        )
        self.panel_title.pack(anchor="w")
        panel_caption = ctk.CTkLabel(
            panel_head, text=T("Anpassa vad Nornix ska leta efter."),
            font=ctk.CTkFont(size=13), text_color=p["muted"],
        )
        panel_caption.pack(anchor="w", pady=(4, 0))
        self.bind_wrap(panel_caption, left, inset=46, minimum=190)

        control_area = ctk.CTkFrame(left, fg_color="transparent")
        control_area.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 4))
        control_area.grid_rowconfigure(0, weight=1)
        control_area.grid_columnconfigure(0, weight=1)
        s1 = ctk.CTkScrollableFrame(control_area, fg_color="transparent", corner_radius=0)
        s1.grid(row=0, column=0, sticky="nsew")

        # Tools and settings are full-page workspaces. Their contents are
        # grouped into two balanced columns rather than squeezed into the search sidebar.
        tools_scroll = ctk.CTkScrollableFrame(self.tools_page, fg_color="transparent", corner_radius=0)
        tools_scroll.pack(fill="both", expand=True, padx=22, pady=18)
        tools_head = ctk.CTkFrame(tools_scroll, fg_color="transparent")
        tools_head.pack(fill="x", padx=8, pady=(3, 18))
        ctk.CTkLabel(tools_head, text=T("Verktyg"),
                     font=ctk.CTkFont(size=25, weight="bold"), text_color=p["text"]).pack(anchor="w")
        ctk.CTkLabel(tools_head, text=T("Personliga verktyg och genvägar för din jobbsökning."),
                     font=ctk.CTkFont(size=13), text_color=p["muted"]).pack(anchor="w", pady=(4, 0))
        tools_grid = ctk.CTkFrame(tools_scroll, fg_color="transparent")
        tools_grid.pack(fill="x", padx=8)
        tools_grid.grid_columnconfigure(0, weight=1, uniform="tools")
        tools_grid.grid_columnconfigure(1, weight=1, uniform="tools")
        s2 = ctk.CTkFrame(tools_grid, fg_color=p["surface"], corner_radius=14,
                          border_width=1, border_color=p["border"])
        s2.grid(row=0, column=0, sticky="nsew", padx=(0, 10), pady=(0, 14))
        s2r = ctk.CTkFrame(tools_grid, fg_color=p["surface"], corner_radius=14,
                           border_width=1, border_color=p["border"])
        s2r.grid(row=0, column=1, sticky="nsew", padx=(10, 0), pady=(0, 14))

        settings_scroll = ctk.CTkScrollableFrame(self.settings_page, fg_color="transparent", corner_radius=0)
        settings_scroll.pack(fill="both", expand=True, padx=22, pady=18)
        settings_head = ctk.CTkFrame(settings_scroll, fg_color="transparent")
        settings_head.pack(fill="x", padx=8, pady=(3, 18))
        ctk.CTkLabel(settings_head, text=T("Inställningar"),
                     font=ctk.CTkFont(size=25, weight="bold"), text_color=p["text"]).pack(anchor="w")
        ctk.CTkLabel(settings_head, text=T("Styr hur Nornix fungerar och ser ut på den här datorn."),
                     font=ctk.CTkFont(size=13), text_color=p["muted"]).pack(anchor="w", pady=(4, 0))
        settings_grid = ctk.CTkFrame(settings_scroll, fg_color="transparent")
        settings_grid.pack(fill="x", padx=8)
        settings_grid.grid_columnconfigure(0, weight=1, uniform="settings")
        settings_grid.grid_columnconfigure(1, weight=1, uniform="settings")
        settings_left = ctk.CTkFrame(settings_grid, fg_color=p["surface"], corner_radius=14,
                                     border_width=1, border_color=p["border"])
        settings_left.grid(row=0, column=0, sticky="nsew", padx=(0, 10), pady=(0, 14))
        settings_right = ctk.CTkFrame(settings_grid, fg_color=p["surface"], corner_radius=14,
                                      border_width=1, border_color=p["border"])
        settings_right.grid(row=0, column=1, sticky="nsew", padx=(10, 0), pady=(0, 14))
        settings_bottom = ctk.CTkFrame(settings_grid, fg_color=p["surface"], corner_radius=14,
                                       border_width=1, border_color=p["border"])
        settings_bottom.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 14))
        s3 = settings_left

        def panel_button(parent, text, command, **kwargs):
            options = {
                "height": 44,
                "corner_radius": 9,
                "fg_color": p["surface_alt"],
                "hover_color": p["surface_hover"],
                "text_color": p["text"],
                "font": ctk.CTkFont(size=14, weight="bold"),
            }
            options.update(kwargs)
            return ctk.CTkButton(parent, text=text, command=command, **options)

        menu_style = {
            "fg_color": p["surface_alt"],
            "button_color": p["surface"],
            "button_hover_color": p["surface_hover"],
            "text_color": p["text"],
            "dropdown_fg_color": p["surface"],
            "dropdown_hover_color": p["surface_hover"],
            "dropdown_text_color": p["text"],
            "font": ctk.CTkFont(size=13),
            "dropdown_font": ctk.CTkFont(size=13),
            "corner_radius": 9,
        }

        # ---------- fliken Sök
        self.section(s1, "Sökprofil")
        self.profile = tk.StringVar(value=st.get("profile") if st.get("profile") in st.get("profiles", {}) else T(PROFILE_NONE))
        self.profile_menu = ctk.CTkOptionMenu(s1, values=self.profile_names(), variable=self.profile, command=self.on_profile, height=40, **menu_style)
        self.profile_menu.pack(fill="x", padx=8)
        pr = ctk.CTkFrame(s1, fg_color="transparent")
        pr.pack(fill="x", padx=8, pady=6)
        panel_button(pr, "💾 Spara som…", self.save_profile, width=130).pack(side="left")
        panel_button(pr, "🗑", self.delete_profile, width=40).pack(side="left", padx=6)
        self.general = tk.BooleanVar(value=st.get("general", False))
        ctk.CTkSwitch(s1, text="Sök generellt (alla jobb)", variable=self.general).pack(anchor="w", padx=8, pady=(10, 0))
        general_help = ctk.CTkLabel(
            s1, text="Ignorerar titlarna – visar alla nya annonser på vald plats",
            text_color=p["muted"], font=ctk.CTkFont(size=13),
            wraplength=278, justify="left",
        )
        general_help.pack(anchor="w", padx=10)
        self.bind_wrap(general_help, left, inset=48, minimum=190)
        self.section(s1, "Jobbtitlar")
        self.titles_box = ctk.CTkFrame(s1, fg_color="transparent")
        self.titles_box.pack(fill="x", padx=4, pady=(0, 2))
        for t, checked in st.get("titles", {}).items():
            self.add_title(t, checked)
        row = ctk.CTkFrame(s1, fg_color="transparent")
        row.pack(fill="x", padx=8, pady=6)
        self.custom = ctk.CTkEntry(row, height=36, placeholder_text="Lägg till egen titel…", fg_color=p["surface_alt"], border_color=p["border"], text_color=p["text"], placeholder_text_color=p["quiet"])
        self.custom.pack(side="left", fill="x", expand=True)
        self.custom.bind("<Return>", lambda e: self.add_custom())
        ctk.CTkButton(row, text="+", width=34, height=36, command=self.add_custom).pack(side="left", padx=(6, 0))
        self.section(s1, "Plats")
        self.loc_label = ctk.CTkLabel(
            s1, text="", wraplength=278, justify="left", text_color=p["muted"],
            font=ctk.CTkFont(size=13),
        )
        self.loc_label.pack(anchor="w", padx=10)
        self.bind_wrap(self.loc_label, left, inset=48, minimum=190)
        panel_button(s1, "📍 Välj län & kommuner…", lambda: LocDialog(self)).pack(fill="x", padx=8, pady=6)
        self.section(s1, "Webbplatser")
        self.sources_open = False
        self.source_box = ctk.CTkFrame(s1, fg_color="transparent")
        self.adv_open = False
        self.adv_src = ctk.CTkFrame(self.source_box, fg_color="transparent")
        for source in MAIN_SOURCES:
            self._source_row(self.source_box, source, st, True)
        self.adv_btn = ctk.CTkButton(
            self.source_box, text="Visa fler källor ▾", height=30,
            fg_color="transparent", text_color=p["quiet"], anchor="w",
            command=self.toggle_adv_sources,
        )
        self.adv_btn.pack(fill="x", padx=4, pady=(4, 0))
        for source in SOURCES:
            if source not in MAIN_SOURCES:
                self._source_row(self.adv_src, source, st, False)
        if any(self.source_vars[source].get() for source in SOURCES if source not in MAIN_SOURCES):
            self.toggle_adv_sources()
        self.sources_btn = ctk.CTkButton(
            s1, text=self._sources_button_text(), height=34, corner_radius=8,
            fg_color=p["surface_alt"], hover_color=p["surface_hover"],
            text_color=p["text"], anchor="w", command=self.toggle_sources,
        )
        self.sources_btn.pack(fill="x", padx=8, pady=(0, 4))
        ctk.CTkButton(s1, text="🩺 Testa alla källor", fg_color="transparent", border_width=1, text_color=p["quiet"],
                      command=lambda: self.start(probe=True)).pack(fill="x", padx=8, pady=(4, 0))
        self.section(s1, "Filter")
        self.hours = tk.StringVar(value=st.get("hours", "48"))
        ctk.CTkSegmentedButton(s1, values=["24", "48", "72", "168"], variable=self.hours,
                               selected_color=p["accent"], selected_hover_color=p["accent_hover"],
                               unselected_color=p["surface_alt"], unselected_hover_color=p["surface_hover"],
                               text_color=p["text"]).pack(fill="x", padx=8)
        ctk.CTkLabel(s1, text="Senaste antal timmar (168 = 7 dygn)", text_color=p["quiet"], font=ctk.CTkFont(size=13)).pack(anchor="w", padx=10, pady=(2, 8))
        self.strict = tk.BooleanVar(value=st.get("strict", True))
        ctk.CTkCheckBox(s1, text="Titeln måste matcha annonsen", variable=self.strict).pack(anchor="w", padx=8, pady=3)
        self.undated = tk.BooleanVar(value=st.get("undated", True))
        ctk.CTkCheckBox(s1, text="Visa även annonser utan datum", variable=self.undated).pack(anchor="w", padx=8, pady=3)

        # ---------- Verktyg: matchning och plats
        self.section(s2, "Min matchning")
        self.my_label = ctk.CTkLabel(
            s2, text="", text_color=p["muted"], justify="left", wraplength=560,
            font=ctk.CTkFont(size=13),
        )
        self.my_label.pack(anchor="w", padx=14, pady=(0, 4))
        self.bind_wrap(self.my_label, s2, inset=44, minimum=220)
        panel_button(s2, "🎯 Matchning & arbetsgivare…", self.open_my).pack(fill="x", padx=8, pady=(6, 0))
        panel_button(s2, "📄 Importera CV…", lambda: CVDialog(self)).pack(fill="x", padx=8, pady=6)
        self.section(s2, "Hemort & avstånd")
        self.home_label = ctk.CTkLabel(
            s2, text="", text_color=p["muted"], wraplength=560,
            justify="left", font=ctk.CTkFont(size=13),
        )
        self.home_label.pack(anchor="w", padx=14, pady=(0, 4))
        self.bind_wrap(self.home_label, s2, inset=44, minimum=220)
        panel_button(s2, "🏠 Sätt hemort…", self.set_home).pack(fill="x", padx=8, pady=6)
        self.section(s2r, "Listor")
        panel_button(s2r, "Spara lista som CSV", self.export).pack(fill="x", padx=12, pady=(0, 6))
        panel_button(s2r, "🙈 Dolda annonser…", lambda: HiddenDialog(self)).pack(fill="x", padx=12, pady=3)
        self.section(s2r, "Egna jobbkällor")
        source_help = ctk.CTkLabel(
            s2r, text=T("Lägg till arbetsgivares publika karriärsidor och testa vilka som går att läsa."),
            text_color=p["muted"], wraplength=560, justify="left",
            font=ctk.CTkFont(size=13),
        )
        source_help.pack(anchor="w", padx=14, pady=(0, 9))
        self.bind_wrap(source_help, s2r, inset=46, minimum=200)
        panel_button(s2r, "➕ Egna jobbsidor…", lambda: CustomDialog(self)).pack(fill="x", padx=12, pady=3)
        self.section(s2r, "Hjälp och information")
        panel_button(s2r, "❓ Så funkar det", lambda: HelpDialog(self)).pack(fill="x", padx=12, pady=3)
        panel_button(s2r, "ℹ Källor och rättvis användning", lambda: SourcesInfoDialog(self)).pack(fill="x", padx=12, pady=3)

        # ---------- Inställningar: preferenser och beteende
        self.section(s3, "Språk")
        self.lang = LANG
        self.lang_var = tk.StringVar(value="English" if LANG == "en" else "Svenska")
        ctk.CTkOptionMenu(s3, values=["Svenska", "English"], variable=self.lang_var, command=self.change_language, height=40, **menu_style).pack(fill="x", padx=8)
        self.section(s3, "Utseende")
        self.appearance_var = tk.StringVar(value=T("Ljust") if self.appearance_mode == "light" else T("Mörkt"))
        ctk.CTkOptionMenu(s3, values=[T("Mörkt"), T("Ljust")], variable=self.appearance_var,
                          command=self.change_appearance, height=40, **menu_style).pack(fill="x", padx=8)
        theme_help = ctk.CTkLabel(
            s3, text="Appen startar om när du byter tema.",
            text_color=p["muted"], font=ctk.CTkFont(size=13),
            wraplength=480, justify="left",
        )
        theme_help.pack(anchor="w", padx=14, pady=(4, 10))
        self.bind_wrap(theme_help, settings_left, inset=48, minimum=200)
        self.section(s3, "Sökning")
        self.auto = tk.BooleanVar(value=st.get("auto", False))
        ctk.CTkSwitch(s3, text="Sök automatiskt när appen startar", variable=self.auto).pack(anchor="w", padx=8, pady=(0, 8))
        self.remote_any = tk.BooleanVar(value=st.get("remote_any", False))
        ctk.CTkSwitch(s3, text="Ta med distansjobb var som helst i landet", variable=self.remote_any).pack(anchor="w", padx=8)
        remote_help = ctk.CTkLabel(
            s3, text="Distansjobb visas även om de ligger utanför vald plats.",
            text_color=p["muted"], font=ctk.CTkFont(size=13),
            wraplength=480, justify="left",
        )
        remote_help.pack(anchor="w", padx=14, pady=(0, 8))
        self.bind_wrap(remote_help, settings_left, inset=48, minimum=200)
        s3 = settings_right
        self.section(s3, "Avstånd")
        self.use_transit = tk.BooleanVar(value=st.get("transit", False))
        ctk.CTkSwitch(s3, text="Visa restid med kollektivtrafik (experimentell)", variable=self.use_transit, command=self.transit_toggle).pack(anchor="w", padx=8)
        transit_help = ctk.CTkLabel(
            s3, text="Visar restid i stället för fågelväg. Hämtas från en gratis öppen tjänst och kan vara långsam eller ofullständig.",
            text_color=p["muted"], font=ctk.CTkFont(size=13),
            wraplength=480, justify="left",
        )
        transit_help.pack(anchor="w", padx=14, pady=(0, 5))
        self.bind_wrap(transit_help, settings_right, inset=48, minimum=200)
        transit_source = ctk.CTkLabel(
            s3, text="Restider: Transitous (transitous.org/sources) · OpenStreetMap",
            text_color=p["quiet"], font=ctk.CTkFont(size=13),
            wraplength=480, justify="left",
        )
        transit_source.pack(anchor="w", padx=14, pady=(2, 4))
        self.bind_wrap(transit_source, settings_right, inset=48, minimum=200)
        self.section(s3, "Jooble API-nyckel (valfritt)")
        self.key = ctk.CTkEntry(s3, show="•", placeholder_text="Klistra in nyckel…", fg_color=p["surface_alt"], border_color=p["border"], text_color=p["text"], placeholder_text_color=p["quiet"])
        self.key.pack(fill="x", padx=8)
        self._credential_key_loaded = read_credential()
        saved_key = self._credential_key_loaded or st.get("jooble_key", "")
        if saved_key:
            self.key.insert(0, saved_key)
        key_storage_note = ("Nyckeln sparas i Windows Autentiseringshanteraren." if sys.platform.startswith("win")
                            else "Nyckeln sparas i macOS-nyckelringen." if sys.platform == "darwin"
                            else "Nyckeln sparas lokalt i inställningsfilen på denna plattform.")
        key_help = ctk.CTkLabel(
            s3, text=T(key_storage_note), text_color=p["muted"],
            font=ctk.CTkFont(size=13), wraplength=480, justify="left",
        )
        key_help.pack(anchor="w", padx=14, pady=(4, 10))
        self.bind_wrap(key_help, settings_right, inset=48, minimum=200)
        s3 = settings_bottom
        self.section(s3, "Underhåll")
        maintenance_actions = ctk.CTkFrame(s3, fg_color="transparent")
        maintenance_actions.pack(fill="x", padx=8, pady=(0, 10))
        for label, command in (("Öppna felrapport", self.open_log), ("🩺 Diagnosfil", self.make_diagnostics),
                               ("💾 Säkerhetskopia…", self.backup), ("♻ Återställ…", self.restore)):
            panel_button(maintenance_actions, label, command, fg_color="transparent", border_width=1,
                         text_color=p["muted"]).pack(side="left", padx=(0, 8), pady=2)
        self.section(s3, "Uppdateringar")
        self.update_auto = tk.BooleanVar(value=st.get("update_check", True))
        ctk.CTkSwitch(s3, text="Sök efter uppdateringar automatiskt", variable=self.update_auto).pack(anchor="w", padx=8, pady=(0, 6))
        panel_button(s3, "Sök efter uppdatering nu", lambda: self.check_updates(manual=True)).pack(fill="x", padx=8, pady=3)
        ctk.CTkLabel(s3, text=f"Nornix {APP_VERSION}  ·  Skapad av {AUTHOR}",
                     font=ctk.CTkFont(size=13), text_color=p["quiet"]).pack(side="left", padx=12, pady=(0, 12))
        ctk.CTkButton(s3, text="🌐 Webbplats och källkod", fg_color="transparent", text_color=p["accent_text"], anchor="w",
                      command=lambda: webbrowser.open(SITE_URL)).pack(side="right", padx=12, pady=(0, 12))
        ctk.CTkLabel(s3, text="F5 söker · Ctrl+F filtrerar · Ctrl+Z ångrar dölj",
                     text_color=p["quiet"], font=ctk.CTkFont(size=13)).pack(anchor="w", padx=12, pady=(0, 12))

        # Results remain visually separate from setup, with generous gutters.
        main = ctk.CTkFrame(
            self.search_page, fg_color="transparent", corner_radius=0,
        )
        main.grid(row=0, column=1, sticky="nsew", padx=(0, 24), pady=18)
        content = ctk.CTkFrame(main, fg_color="transparent")
        content.pack(fill="both", expand=True, padx=12, pady=7)
        content.grid_columnconfigure(0, weight=1)
        content.grid_rowconfigure(7, weight=1)

        self.header = ctk.CTkLabel(
            content, text=T("Sökresultat"),
            font=ctk.CTkFont(size=18, weight="bold"), text_color=p["text"],
        )
        self.header.grid(row=0, column=0, sticky="w")
        self.update_btn = ctk.CTkButton(
            content, text="⬆ Ny version finns", fg_color=p["success"],
            hover_color=p["success"], text_color="#ffffff", command=self.show_update,
        )
        self.update_btn.grid(row=0, column=0, sticky="e")
        self.update_btn.grid_remove()

        sub = ctk.CTkFrame(content, fg_color="transparent")
        sub.grid(row=1, column=0, sticky="ew", pady=(3, 7))
        sub.grid_columnconfigure(0, weight=1)
        self.status = ctk.CTkLabel(
            sub, text=T("Redo. Välj titlar och plats i panelen till vänster."),
            text_color=p["muted"], anchor="w", justify="left", wraplength=900,
            font=ctk.CTkFont(size=13),
        )
        self.status.grid(row=0, column=0, sticky="ew")
        self.bind_wrap(self.status, sub, inset=28, minimum=180)
        self.bar = ctk.CTkProgressBar(sub, progress_color=p["accent"], fg_color=p["surface_alt"])
        self.bar.set(0)
        self.bar.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        self.bar.grid_remove()
        self.digest = ctk.CTkLabel(
            sub, text="", anchor="w", text_color=p["quiet"], wraplength=900,
            justify="left", font=ctk.CTkFont(size=13),
        )
        self.digest.grid(row=2, column=0, sticky="ew", pady=(4, 0))
        self.bind_wrap(self.digest, sub, inset=28, minimum=180)

        self.notice = ctk.CTkFrame(
            content, corner_radius=10, fg_color=p["surface_alt"],
            border_width=1, border_color=p["border"],
        )
        self.notice.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        self.notice.grid_remove()

        # Primary controls are grouped into one restrained toolbar.
        tb = ctk.CTkFrame(content, fg_color="transparent")
        tb.grid(row=3, column=0, sticky="ew", pady=(0, 4))
        self.fq = tk.StringVar()
        self.fq.trace_add("write", lambda *_: self.debounce())
        self.fq_entry = ctk.CTkEntry(
            tb, textvariable=self.fq, placeholder_text=T("Filtrera resultat…"),
            width=220, height=42, corner_radius=10,
            fg_color=p["surface_alt"], border_color=p["border"],
            text_color=p["text"], placeholder_text_color=p["quiet"],
        )
        self.fq_entry.pack(side="left", fill="x", expand=True)
        self.fsrc = tk.StringVar(value=T("Alla källor"))
        ctk.CTkOptionMenu(
            tb, values=[T("Alla källor")] + [T(source) for source in SOURCES] + [T("🏛 Offentliga")],
            variable=self.fsrc, width=140, height=38, command=lambda _: self.render(),
            **menu_style,
        ).pack(side="left", padx=(10, 0))
        self.fsort = tk.StringVar(value=T("Nyast först"))
        ctk.CTkOptionMenu(
            tb, values=[T(value) for value in SORT_OPTS], variable=self.fsort,
            width=150, height=38, command=lambda _: self.render(),
            **menu_style,
        ).pack(side="left", padx=(10, 0))
        self.fnew = tk.BooleanVar()
        ctk.CTkSwitch(tb, text="Bara nya", variable=self.fnew, command=self.render).pack(side="left", padx=(14, 4))

        toolbar_actions = ctk.CTkFrame(content, fg_color="transparent")
        toolbar_actions.grid(row=4, column=0, sticky="ew", pady=(0, 8))
        self.more_btn = ctk.CTkButton(
            toolbar_actions, text="Fler filter ▾", width=132, height=38,
            corner_radius=8, fg_color=p["surface_alt"], hover_color=p["surface_hover"],
            text_color=p["text"], command=self.toggle_filters,
        )
        self.more_btn.pack(side="left")
        self.count = ctk.CTkLabel(toolbar_actions, text="", text_color=p["quiet"])
        self.count.pack(side="right")
        self.hide_toolbar_btn = ctk.CTkButton(
            toolbar_actions, text="Dölj filter", width=108, height=38,
            corner_radius=8, fg_color="transparent", border_width=1,
            border_color=p["border"], text_color=p["muted"], command=self.toggle_toolbar,
        )
        self.hide_toolbar_btn.pack(side="right", padx=(0, 8))
        self.collapsed_toolbar = ctk.CTkFrame(content, fg_color="transparent")
        self.collapsed_toolbar.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        self.show_toolbar_btn = ctk.CTkButton(
            self.collapsed_toolbar, text="Visa filter och sortering ▾", width=230,
            fg_color=p["surface_alt"], hover_color=p["surface_hover"],
            text_color=p["text"], command=self.toggle_toolbar,
        )
        self.show_toolbar_btn.pack(side="left")
        self.collapsed_count = ctk.CTkLabel(self.collapsed_toolbar, text="", text_color=p["quiet"])
        self.collapsed_count.pack(side="right")
        self.collapsed_toolbar.grid_remove()
        self.tb, self.toolbar_actions = tb, toolbar_actions

        tb2 = ctk.CTkFrame(content, fg_color="transparent")
        tb2.grid(row=5, column=0, sticky="ew", pady=(0, 8))
        flt = st.get("filters", {})
        pick = lambda key, opts: flt.get(key) if flt.get(key) in opts else opts[0]
        self.fdead = tk.StringVar(value=T(pick("dead", DEAD_OPTS)))
        self.femp = tk.StringVar(value=T(pick("emp", EMP_OPTS)))
        self.fhrs = tk.StringVar(value=T(pick("hrs", HRS_OPTS)))
        self.fmatch = tk.StringVar(value=T(pick("mt", MATCH_OPTS)))
        filter_specs = (
            (self.fdead, DEAD_OPTS, 168),
            (self.femp, EMP_OPTS, 145),
            (self.fhrs, HRS_OPTS, 120),
            (self.fmatch, MATCH_OPTS, 120),
        )
        for column, (variable, values, width) in enumerate(filter_specs):
            tb2.grid_columnconfigure(column, weight=1 if column == 0 else 0)
            ctk.CTkOptionMenu(
                tb2, values=[T(value) for value in values], variable=variable,
                width=width, command=lambda _: self.render(),
                **menu_style,
            ).grid(row=0, column=column, sticky="w", padx=(0, 8))
        self.ffav = tk.BooleanVar()
        ctk.CTkSwitch(
            tb2, text="⭐ Bara mina arbetsgivare", variable=self.ffav,
            command=self.render,
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(7, 0))

        tb3 = ctk.CTkFrame(content, fg_color="transparent")
        tb3.grid(row=6, column=0, sticky="ew", pady=(0, 8))
        self.fwork = tk.StringVar(value=T(pick("wm", WORK_OPTS)))
        ctk.CTkOptionMenu(
            tb3, values=[T(value) for value in WORK_OPTS], variable=self.fwork,
            width=165, command=lambda _: self.render(),
            **menu_style,
        ).pack(side="left", padx=(0, 8))
        distance_options = DIST_MIN_OPTS if self.use_transit.get() else DIST_KM_OPTS
        self.fdist = tk.StringVar(value=T(pick("dist", distance_options)))
        self.dist_menu = ctk.CTkOptionMenu(
            tb3, values=[T(value) for value in distance_options],
            variable=self.fdist, width=145, command=lambda _: self.render(),
            **menu_style,
        )
        self.dist_menu.pack(side="left")
        self.home_info = ctk.CTkLabel(
            tb3, text="", text_color=p["muted"], wraplength=250,
            justify="left", font=ctk.CTkFont(size=13),
        )
        self.home_info.pack(side="left", fill="x", expand=True, padx=12)
        self.bind_wrap(self.home_info, tb3, inset=430, minimum=160)
        ctk.CTkButton(
            tb3, text="Återställ filter", width=112, height=32,
            fg_color="transparent", border_width=1,
            border_color=p["border"], text_color=p["muted"],
            command=self.reset_filters,
        ).pack(side="right")
        self.tb2, self.tb3 = tb2, tb3
        # Advanced filters start collapsed even for profiles saved by older UI builds.
        self.filters_open = bool(st.get("filters_expanded_v2", False))
        self.toolbar_open = not bool(st.get("hide_toolbar", False))
        self.apply_filter_bar()

        self.list = FastList(content, background=p["canvas"])
        self.list.grid(row=7, column=0, sticky="nsew")

        # Start on Search; tools and settings are independent pages.
        self.set_sidebar_page("search")

    def add_title(self, t, checked=True):
        if t in self.title_vars:
            return
        v = tk.BooleanVar(value=checked)
        self.title_vars[t] = v
        row = ctk.CTkFrame(self.titles_box, fg_color="transparent", height=30)
        row.pack(fill="x", pady=1)
        row.pack_propagate(False)
        ctk.CTkCheckBox(row, text=t, variable=v, height=26).pack(side="left", padx=4, pady=1)
        ctk.CTkButton(row, text="×", width=26, height=22, fg_color="transparent", hover_color="#7f1d1d", text_color="#8b93a7",
                      command=lambda: self.remove_title(t, row)).pack(side="right")

    def remove_title(self, t, row):
        self.title_vars.pop(t, None)
        row.destroy()

    def maybe_welcome(self):
        if not self.settings.get("welcomed") and not self.title_vars:
            WelcomeDialog(self)

    def change_language(self, label):
        new = "en" if label == "English" else "sv"
        if new == self.lang:
            return
        if not messagebox.askyesno(T("Byt språk"), T("Appen startar om för att byta språk. Fortsätta?")):
            self.lang_var.set("English" if self.lang == "en" else "Svenska")
            return
        self.lang = new
        self.save_settings()
        self.restart()

    def change_appearance(self, label):
        new_mode = "light" if U(label) == "Ljust" else "dark"
        if new_mode == self.appearance_mode:
            return
        if not messagebox.askyesno(T("Utseende"), T("Appen startar om för att byta tema. Fortsätta?")):
            self.appearance_var.set(T("Ljust") if self.appearance_mode == "light" else T("Mörkt"))
            return
        self.appearance_mode = new_mode
        self.save_settings()
        self.restart()

    def restart(self):
        try:
            subprocess.Popen([sys.executable] + ([] if getattr(sys, "frozen", False) else sys.argv))
        except Exception as e:
            log_error("Starta om", e)
            messagebox.showinfo("Nornix", T("Starta om appen manuellt för att byta språk."))
            return
        self.on_close()

    def add_custom(self):
        t = self.custom.get().strip().rstrip(".")
        if t:
            self.add_title(t)
            self.custom.delete(0, "end")

    def refresh_loc(self):
        full, rest = analyse(self.selected)
        parts = full + rest
        txt = "Hela Sverige" if not parts else ", ".join(parts)
        if len(txt) > 90:
            txt = f"{len(full)} län + {len(rest)} kommuner valda"
        self.loc_label.configure(text=txt)

    def open_log(self):
        if not os.path.exists(LOG_FILE):
            with open(LOG_FILE, "w", encoding="utf-8") as f:
                f.write("Inga fel har rapporterats.\n")
        try:
            if sys.platform.startswith("win"):
                os.startfile(LOG_FILE)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", LOG_FILE])
            else:
                subprocess.Popen(["xdg-open", LOG_FILE])
        except Exception as e:
            log_error("Öppna felrapport", e)

    def export(self):
        rows = self.vis or self.jobs
        if not rows:
            self.status.configure(text="Det finns ingen lista att spara än.", text_color="#fbbf24")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="jobb.csv", filetypes=[("CSV", "*.csv")])
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow([T(x) for x in ["Titel", "Arbetsgivare", "Plats", "Publicerad", "Sista ansökningsdag", "Anställning", "Omfattning", "Källa", "Länk"]])
            for j in rows:
                w.writerow([j["title"], j["company"], j["place"], T(age_text(j)), f"{j['det']['deadline']:%Y-%m-%d}" if (j.get("det") or {}).get("deadline") else "",
                            T(emp_kind(j) or ""), T(hours_kind(j) or ""), T(j["source"]), j["url"]])
        self.status.configure(text=f"Sparade {len(rows)} annonser i {path}", text_color="#4ade80")

    def unhide_all(self):
        self.hidden.clear()
        self.hidden_info.clear()
        self.save_state()
        self.render()

    # --- sökning
    def start(self, probe=False, quiet=False):
        if self.searching:
            self.cancel.set()
            self.status.configure(text="Avbryter… visar det som hunnit hittas.", text_color="#fbbf24")
            return
        general = self.general.get() and not probe
        titles = [""] if general else [t for t, v in self.title_vars.items() if v.get()]
        sources = [s for s in SOURCES if s not in EXPERIMENTAL or self.source_vars[s].get()] if probe else [s for s, v in self.source_vars.items() if v.get()]
        if quiet:  # automatisk sökning vid start är extra försiktig: inga experimentella källor
            sources = [s for s in sources if s not in EXPERIMENTAL]
        if probe:  # källtest: en titel, 24 h, hela landet, alla sajter
            titles = titles[:1] or ["Administratör"]
        if not self.custom_sources and len(sources) > 1:
            sources = [x for x in sources if x != "Egna sidor"]
        if not titles or not sources:
            self.status.configure(text="Välj minst en titel och en webbplats.", text_color="#fbbf24")
            return
        self.save_settings()
        full, rest = analyse(set() if probe else self.selected)
        units = [f"{k}, Sweden" for k in rest] + [f"{lan_stem(l).title()}, Sweden" for l in full]
        hours = 24 if probe else int(self.hours.get())
        a = dict(hours=hours, cutoff=dt.datetime.now() - dt.timedelta(hours=hours), strict=self.strict.get() and not general,
                 general=general, probe=probe, remote_any=self.remote_any.get(), custom=list(self.custom_sources), _locks={}, undated=self.undated.get(), full=full, rest=rest,
                 jooble_key=self.key.get().strip(), locf=make_loc_filter(full, rest),
                 regions=sorted({LAN[l][0] for l in full} | {LAN[KOM2LAN[k]][0] for k in rest}),
                 locs=units if 0 < len(units) <= 3 else [])
        if not probe:
            self.last_titles, self.last_args = titles, a
        self.searching = True
        self.cancel.clear()
        self.nav_start.configure(text=T("Avbryt sökning"), fg_color=self.ui["danger"], hover_color=self.ui["danger"])
        self.token += 1
        if not probe:
            self.list.clear()
            self.notice.grid_remove()
            self.header.configure(text="Söker…")
            self.count.configure(text="")
        self.status.configure(text="", text_color=self.ui["muted"])
        self.bar.set(0)
        self.bar.grid()
        threading.Thread(target=self.worker, args=(titles, sources, a), daemon=True).start()

    def worker(self, titles, sources, a):
        t0 = time.time()
        try:
            lock = threading.Lock()
            total, done = len(titles) * len(sources), [0]
            found, failed, warns = [], set(), []
            stat = {s: {"raw": 0, "err": 0, "blocked": False, "tries": 0, "msg": ""} for s in sources}

            def run(s):
                stop = threading.Event()
                left = self.cooldown_left(s)
                if left:  # källan sa ifrån nyligen – låt den vila
                    with lock:
                        warns.append(T(f"⏸ {s} pausas – sajten begränsade oss nyligen (försök igen om {left} min)"))
                        done[0] += len(titles)
                    return

                def one(t):
                    if self.cancel.is_set() or stop.is_set():
                        with lock:
                            done[0] += 1
                        return
                    self.q.put(("progress", f"Söker {('“' + t + '”') if t else 'alla jobb'} på {s}…", done[0] / total))
                    try:
                        stat[s]["tries"] += 1
                        keep = []
                        res = FUNCS[s](t, a)
                        stat[s]["raw"] += len(res)
                        for j in res:
                            if a["strict"] and not matches(j, t):
                                continue
                            w = in_window(j, a["cutoff"])
                            if w is False or (w is None and not a["undated"]):
                                continue
                            if not a["locf"](j) and not (a.get("remote_any") and work_mode(j) == "Distans"):
                                continue
                            j["query"] = t
                            keep.append(j)
                        with lock:
                            found.extend(keep)
                    except Blocked as e:
                        log_error(f"Källa blockerad: {s} / sökord: {t}", e)
                        stop.set()
                        stat[s]["blocked"], stat[s]["msg"] = True, str(e)
                        if s in EXPERIMENTAL:
                            self.store.setdefault("cooldown", {})[s] = time.time() + 60 * COOLDOWN_MIN
                        with lock:
                            if s not in failed:
                                warns.append("⚠ " + T(str(e)))
                            failed.add(s)
                    except Exception as e:
                        log_error(f"Källa: {s} / sökord: {t}", e)
                        safe_error = redact_sensitive(str(e))
                        stat[s]["err"] += 1
                        stat[s]["msg"] = safe_error
                        with lock:
                            warns.append(f"⚠ {s} / {t}: " + T(safe_error))
                    with lock:
                        done[0] += 1

                with ThreadPoolExecutor(WORKERS.get(s, 1)) as ex:
                    list(ex.map(one, titles))

            with ThreadPoolExecutor(len(sources)) as ex:
                list(ex.map(run, sources))

            self.update_source_status(stat, sources)
            if a.get("probe"):  # källtest: spara bara statusen, rör inte resultatlistan
                self.save_state()
                self.q.put(("probed",))
                return
            counts = Counter(j["source"] for j in found)
            found.sort(key=lambda j: SOURCES.index(j["source"]))  # prioritet vid dubbletter
            seen_keys, uniq = set(), []
            for j in found:
                keys = job_dedupe_keys(j)
                if any(k in seen_keys for k in keys):
                    continue
                seen_keys.update(keys)
                uniq.append(j)
            uniq.sort(key=lambda j: j["date"] or dt.datetime(1970, 1, 1), reverse=True)
            self.annotate(uniq)
            today = dt.date.today().isoformat()
            for j in uniq:  # historik till marknadsradarn
                if j["url"] and j["url"] not in self.hist:
                    self.hist[j["url"]] = [j["date"].date().isoformat() if j["date"] else today, j["company"], j["title"], j["source"], j["place"]]
            keep_from = (dt.date.today() - dt.timedelta(days=90)).isoformat()
            self.hist = dict(sorted(((u, v) for u, v in self.hist.items() if v[0] >= keep_from), key=lambda x: x[1][0])[-60000:])
            save_json(HIST_FILE, self.hist, indent=None)
            # markera nya annonser sedan förra sökningen
            seen = self.store.setdefault("seen", {})
            first = not seen
            now = dt.datetime.now().isoformat(timespec="seconds")
            limit = (dt.datetime.now() - dt.timedelta(days=30)).isoformat(timespec="seconds")
            for j in uniq:
                j["new"] = (not first) and j["url"] not in seen
            for j in uniq:
                seen.setdefault(j["url"], now)
            self.store["seen"] = {u: t for u, t in seen.items() if t >= limit}
            self.save_state()
            summary = T(f"Klart på {time.time() - t0:.1f} s") + (T(" (avbruten)") if self.cancel.is_set() else "")
            if counts:
                summary += "  ·  " + "  ·  ".join(f"{T(k)} {v}" for k, v in counts.items())
            self.q.put(("results", uniq, sorted(failed), warns, summary))
        except Exception as e:
            log_error("Sökning (worker)", e)
            self.q.put(("results", [], [], [f"⚠ Oväntat fel: {e}"], "Fel"))

    def poll(self):
        try:
            while True:
                kind, *rest = self.q.get_nowait()
                if kind == "progress":
                    if self.searching:
                        self.status.configure(text=rest[0], text_color="#8b93a7")
                        self.bar.set(min(1, rest[1]))
                elif kind == "results":
                    self.show(*rest)
                elif kind == "probed":
                    self.searching = False
                    self.nav_start.configure(text=T("Sök nu"), fg_color=self.ui["accent"], hover_color=self.ui["accent_hover"])
                    self.bar.set(1)
                    self.bar.grid_remove()
                    self.refresh_status()
                    self.status.configure(text="Källtest klart – status visas under Webbplatser (tryck på en rad för detaljer).", text_color="#4ade80")
                elif kind == "update":
                    self.on_update_info(*rest)
                elif kind == "download":
                    self.on_download(*rest)
                elif kind == "storage_error":
                    self.status.configure(text=rest[0], text_color="#f87171")
                elif kind == "home":
                    name, c = rest
                    if c:
                        self.home = {"name": name, "coords": c}
                        self.save_settings()
                        self.refresh_home()
                        self.apply_distances()
                        self.start_geo()
                        self.start_transit()
                        self.render()
                        self.status.configure(text=f"Hemort satt till {name}. Avstånd räknas nu på annonserna.", text_color="#4ade80")
                    else:
                        self.status.configure(text=f"Hittade inte “{name}” – prova en annan stavning eller en större ort.", text_color="#f87171")
                elif kind == "geo":
                    done, total, final = rest
                    if final:
                        self.apply_distances()
                        self.start_transit()
                        self.render()
                    if not self.searching:
                        self.status.configure(text="📍 Orter uppslagna." if final else f"📍 Slår upp orter… {done}/{total}", text_color="#8b93a7")
                elif kind == "transit":
                    done, total, final = rest
                    if final:
                        self.apply_distances()
                        self.render()
                    msgs = {"budget": f"🚆 Dagens kvot för restidsuppslag ({TRANSIT_DAILY_LIMIT}) är slut – resten hämtas i morgon.",
                            "blocked": "🚆 Restidstjänsten (Transitous) begränsar just nu – försök igen senare.",
                            "error": "🚆 Kunde inte hämta restider – se felrapport.txt."}
                    if not self.searching:
                        self.status.configure(text=msgs.get(final) or ("🚆 Restider uppdaterade." if final else f"🚆 Hämtar restider… {done}/{total}"),
                                              text_color="#fbbf24" if isinstance(final, str) else "#8b93a7")
        except queue.Empty:
            pass
        except Exception as e:
            log_error("Uppdatera gränssnitt", e)
        self.after(100, self.poll)

    def open_blocked(self, source):
        for t in self.last_titles[:7]:
            webbrowser.open(BROWSER_URL[source](t, self.last_args))
            time.sleep(0.3)

    # --- visa resultat
    def show(self, jobs, failed, warns, summary):
        self.searching = False
        self.searched = True
        self.refresh_status()
        self.apply_distances()
        self.jobs = jobs
        self.nav_start.configure(text=T("Sök nu"), fg_color=self.ui["accent"], hover_color=self.ui["accent_hover"])
        self.bar.set(1)
        self.bar.grid_remove()
        n_new = sum(1 for j in jobs if j.get("new"))
        self.header.configure(text=T(f"{len(jobs)} annonser hittades" if jobs else "Inga annonser hittades")
                              + T(f"  ·  {n_new} nya sedan förra sökningen" if n_new else ""))
        txt = summary + ("\n" + "\n".join(warns) if warns else "")
        self.status.configure(text=txt, text_color="#fbbf24" if warns else "#4ade80")
        self.set_notice(failed)
        self.digest.configure(text=self.digest_text(jobs))
        self.render()
        self.start_geo()
        self.start_transit()

    def set_notice(self, failed):
        for w in self.notice.winfo_children():
            w.destroy()
        has = False
        if failed:
            has = True
            ctk.CTkLabel(self.notice, text="Blockerat – öppna i webbläsaren:").pack(side="left", padx=(12, 6), pady=8)
            for s in failed:
                ctk.CTkButton(self.notice, text=s, fg_color=BADGE[s], width=110, command=lambda s=s: self.open_blocked(s)).pack(side="left", padx=3)
        ks = self.last_args.get("rest", [])
        if 0 < len(ks) <= 8 and not self.last_args.get("full"):
            has = True
            ctk.CTkLabel(self.notice, text="   Kommunernas egna jobbsidor:").pack(side="left", padx=(12, 6), pady=8)
            for k in ks:
                ctk.CTkButton(self.notice, text=k, width=100, fg_color="#be185d", command=lambda k=k: webbrowser.open(
                    f"https://www.google.com/search?q={quote_plus(k + ' kommun lediga jobb')}")).pack(side="left", padx=3)
        if has:
            self.notice.grid()
        else:
            self.notice.grid_remove()

    def debounce(self):
        if self._deb:
            self.after_cancel(self._deb)
        self._deb = self.after(250, self.render)

    def visible(self):
        q, src, only_new = norm(self.fq.get()), U(self.fsrc.get()), self.fnew.get()
        dead, emp, hrs = U(self.fdead.get()), U(self.femp.get()), U(self.fhrs.get())
        lim = {"Går ut inom 3 dagar": 3, "Går ut inom 7 dagar": 7, "Går ut inom 14 dagar": 14}.get(dead)
        want_emp = {"Bara tillsvidare": "Tillsvidare", "Bara tidsbegränsat": "Tidsbegränsad", "Bara vikariat": "Vikariat"}.get(emp)
        mt = {"Match ≥ 30 %": 30, "Match ≥ 50 %": 50, "Match ≥ 70 %": 70}.get(U(self.fmatch.get()))
        only_fav, hide_excl = self.ffav.get(), self.match_cfg.get("hide_excl", True)
        dsel, wsel = U(self.fdist.get()), U(self.fwork.get())
        tmax = {"≤ 30 min": 30, "≤ 45 min": 45, "≤ 60 min": 60, "≤ 90 min": 90}.get(dsel)
        kmax = {"≤ 25 km": 25, "≤ 50 km": 50, "≤ 100 km": 100}.get(dsel)
        vis, unknown, excl_hidden = [], 0, 0
        for j in self.jobs:
            if j["url"] in self.hidden or (only_new and not j.get("new")):
                continue
            if src == "🏛 Offentliga":
                if not j["public"]:
                    continue
            elif src != "Alla källor" and j["source"] != src:
                continue
            if q and q not in norm(f"{j['title']} {j['company']} {j['place']}"):
                continue
            m = j.get("match") or {}
            if hide_excl and m.get("excl"):
                excl_hidden += 1
                continue
            if only_fav and not j.get("fav"):
                continue
            if tmax is not None:
                tt = j.get("trip")
                if tt is None or tt > tmax:
                    unknown += tt is None and j.get("tmode") != "none"  # "ingen förbindelse" är också ett svar
                    continue
            if kmax is not None:
                kk = j.get("km")
                if kk is None or kk > kmax:
                    unknown += kk is None
                    continue
            if wsel != WORK_OPTS[0]:
                w = j.get("wm")
                if (wsel == "Distans" and w != "Distans") or (wsel == "Hybrid" and w != "Hybrid") or (wsel == "Distans eller hybrid" and w is None):
                    continue
            if mt is not None and (m.get("pct") is None or m["pct"] < mt):
                continue
            if dead != DEAD_OPTS[0]:
                d = deadline_days(j)
                if d is None or d < 0 or (lim is not None and d > lim):
                    unknown += d is None  # annonser utan uppgift räknas så att du förstår varför de saknas
                    continue
            if emp == "Utan vikariat":
                if emp_kind(j) == "Vikariat":
                    continue
            elif want_emp:
                k = emp_kind(j)
                if k != want_emp:
                    unknown += k is None
                    continue
            if hrs != HRS_OPTS[0]:
                h = hours_kind(j)
                if h != ("Heltid" if "heltid" in hrs else "Deltid"):
                    unknown += h is None
                    continue
            vis.append(j)
        self.unknown_hidden, self.excl_hidden = unknown, excl_hidden
        key = U(self.fsort.get())
        if key == "Sista ansökningsdag":
            vis.sort(key=lambda j: ((d := deadline_days(j)) is None, d is not None and d < 0, d or 0))  # utgångna och okända sist
        elif key == "Bäst match":
            vis.sort(key=lambda j: -((j.get("match") or {}).get("pct") or -1))
        elif key == "Närmast":
            if self.use_transit.get():
                vis.sort(key=lambda j: (j.get("trip") is None, j.get("trip") if j.get("trip") is not None else (j.get("km") or 99999)))
            else:
                vis.sort(key=lambda j: (j.get("km") is None, j.get("km") or 0))
        elif key == "Favoriter först":
            vis.sort(key=lambda j: not j.get("fav"))
        elif key != "Nyast först":
            f = {"Arbetsgivare": "company", "Titel": "title", "Plats": "place"}[key]
            vis.sort(key=lambda j: norm(j[f]))
        return vis

    def render(self):
        self.token += 1
        tok = self.token
        self.more = None
        self.vis = self.visible()
        self.shown = 0
        self.card_refs = []
        self.list.clear()
        count_text = (T(f"{len(self.vis)} av {len(self.jobs)} visas") + (T(f" · {self.unknown_hidden} utan uppgift dolda") if self.unknown_hidden else "") + (T(f" · {self.excl_hidden} uteslutna dolda") if self.excl_hidden else "")) if self.jobs else ""
        self.count.configure(text=count_text)
        self.collapsed_count.configure(text=count_text)
        self.update_filter_label()
        if not self.vis:
            if not self.searching:
                self.empty_state("filtered" if self.jobs else ("none" if self.searched else "start"))
            return
        self.render_chunk(tok, PAGE)

    def render_chunk(self, tok, target):
        if tok != self.token:
            return
        if self.more is not None:
            self.more.destroy()
            self.more = None
        stop = min(self.shown + 12, target, len(self.vis))
        for j in self.vis[self.shown:stop]:
            self.make_card(j)
        self.shown = stop
        if self.shown < min(target, len(self.vis)):
            self.after(5, lambda: self.render_chunk(tok, target))  # delvis ritning: fönstret hänger sig aldrig
        elif self.shown < len(self.vis):
            p = self.ui
            self.more = TkButton(
                self.list.inner, text=f"Visa fler ({len(self.vis) - self.shown} kvar)",
                bg=p["surface_alt"], fg=p["text"],
                activebackground=p["surface_hover"], activeforeground=p["text"],
                bd=0, padx=18, pady=9, cursor="hand2",
                command=lambda: self.render_chunk(tok, self.shown + PAGE),
            )
            self.more.pack(pady=12)

    def make_card(self, j):
        """A restrained listing card: clear title, quiet facts, and one obvious action."""
        listing = self.list
        p = self.ui
        fav = bool(j.get("fav"))
        # Use a continuous, low-noise result list instead of a stack of outlined cards.
        # Separators establish grouping; a subtle accent remains reserved for metadata.
        card_bg = p["canvas"]
        card = TkFrame(
            listing.inner, bg=card_bg, padx=18, pady=13,
            highlightthickness=0,
        )
        card.pack(fill="x", padx=0, pady=0)
        card.grid_columnconfigure(0, weight=1)

        title = TkLabel(
            card, text=j["title"], font=self.f_title, bg=card_bg,
            fg=p["text"], anchor="w", justify="left",
            wraplength=listing.wrap, cursor="hand2",
        )
        title.grid(row=0, column=0, sticky="w")
        title.bind("<Button-1>", lambda _event: self.open_detail(j))

        who_text = " · ".join(x for x in (j["company"], j["place"]) if x) or "Arbetsgivare ej angiven"
        who = TkLabel(
            card, text=who_text, font=self.f_body, bg=card_bg,
            fg=p["muted"], anchor="w", justify="left", wraplength=listing.wrap,
        )
        who.grid(row=1, column=0, sticky="w", pady=(3, 0))

        meta = TkFrame(card, bg=card_bg)
        meta.grid(row=2, column=0, sticky="w", pady=(9, 0))

        def chip(text, background, foreground=None):
            label = TkLabel(
                meta, text=f" {text} ", bg=background,
                fg=foreground or p["muted"], font=self.f_badge,
                padx=3, pady=2,
            )
            label.pack(side="left", padx=(0, 5), pady=(0, 2))
            return label

        chip(j["source"], p["accent_soft"], p["accent_text"])
        if j.get("new"):
            chip("NY", p["success_surface"], p["success"])
        fav_chip = chip("★ Följer", p["warning_surface"], p["warning"]) if fav else None

        tracked = self.track.get(j["url"])
        if tracked:
            chip(T(tracked["status"]), p["surface"], p["muted"])

        match = j.get("match") or {}
        if match.get("pct") is not None:
            if match["pct"] >= 60:
                match_bg, match_fg = p["success_surface"], p["success"]
            elif match["pct"] >= 30:
                match_bg, match_fg = p["warning_surface"], p["warning"]
            else:
                match_bg, match_fg = p["surface"], p["quiet"]
            chip(f"Match {match['pct']} %", match_bg, match_fg)
        if match.get("excl"):
            chip("Uteslutet: " + ", ".join(match["excl"][:2]), p["danger_surface"], p["danger"])

        facts = []
        deadline = deadline_days(j)
        if deadline is not None:
            facts.append("Sista dag: " + deadline_label(deadline))
        if emp_kind(j):
            facts.append(T(emp_kind(j)))
        if hours_kind(j):
            facts.append(T(hours_kind(j)))
        if j.get("wm"):
            facts.append("Distans" if j["wm"] == "Distans" else "Hybrid")
        if j.get("trip") is not None:
            facts.append(("Restid " + fmt_min(j["trip"])) if j.get("tmode") == "transit" else ("Promenad " + fmt_min(j["trip"])))
        elif j.get("tmode") == "none":
            facts.append("Ingen kollektivtrafik")
        elif j.get("km") is not None:
            facts.append(f"{j['km']} km bort")
        if j.get("public"):
            facts.append("Offentlig arbetsgivare")
        facts.append(T(age_text(j)))
        if j.get("query"):
            facts.append(T(f"Sökord: {j['query']}"))
        fact_label = TkLabel(
            card, text="   ·   ".join(facts), bg=card_bg,
            fg=p["quiet"], font=self.f_small, anchor="w",
            justify="left", wraplength=listing.wrap,
        )
        fact_label.grid(row=3, column=0, sticky="w", pady=(5, 0))

        listing.wrapped.extend((title, who, fact_label))
        if j.get("snippet"):
            snippet = TkLabel(
                card, text=j["snippet"][:200] + ("…" if len(j["snippet"]) > 200 else ""),
                bg=card_bg, fg=p["quiet"], font=self.f_small,
                anchor="w", justify="left", wraplength=listing.wrap,
            )
            snippet.grid(row=4, column=0, sticky="w", pady=(6, 0))
            listing.wrapped.append(snippet)

        buttons = TkFrame(card, bg=card_bg)
        buttons.grid(row=0, column=1, rowspan=5, sticky="ne", padx=(18, 0))
        TkButton(
            buttons, text="Visa detaljer", bg=p["accent"], fg=p["on_accent"],
            activebackground=p["accent_hover"], activeforeground=p["on_accent"],
            bd=0, padx=13, pady=7, cursor="hand2",
            command=lambda: self.open_detail(j),
        ).pack(fill="x")
        TkButton(
            buttons, text="Öppna annons", bg=p["surface"], fg=p["text"],
            activebackground=p["surface_hover"], activeforeground=p["text"],
            bd=0, padx=13, pady=6, cursor="hand2",
            command=lambda url=j["url"]: webbrowser.open(url) if url else None,
        ).pack(fill="x", pady=(6, 0))

        actions = TkFrame(buttons, bg=card_bg)
        actions.pack(fill="x", pady=(7, 0))
        TkButton(
            actions, text="Dölj", bg=p["surface"], fg=p["muted"],
            activebackground=p["surface_hover"], activeforeground=p["text"],
            bd=0, padx=9, pady=5, cursor="hand2",
            command=lambda: self.hide(j, card),
        ).pack(side="left", fill="x", expand=True)

        star = None
        if j["company"]:
            star = TkButton(
                actions, text="★" if fav else "☆", bg=p["surface"],
                fg=p["warning"], activebackground=p["surface_hover"],
                activeforeground=p["warning"], bd=0, padx=9, pady=5,
                cursor="hand2", command=lambda: self.toggle_follow(j["company"]),
            )
            star.pack(side="left", padx=(5, 0))
        track_button = TkButton(
            actions, text="✓" if tracked else "+", bg=p["surface"],
            fg=p["accent_text"], activebackground=p["surface_hover"],
            activeforeground=p["accent_text"], bd=0, padx=9, pady=5,
            cursor="hand2",
        )
        track_button.configure(command=lambda: self.track_from_card(j, track_button))
        track_button.pack(side="left", padx=(5, 0))
        self.card_refs.append({"j": j, "card": card, "meta": meta, "star": star, "chip": fav_chip})
        TkFrame(listing.inner, bg=p["border"], height=1).pack(fill="x", padx=16, pady=0)

    # --- matchning & följda arbetsgivare
    def annotate(self, jobs):
        nf = [norm(f) for f in self.follow if norm(f)]
        for j in jobs:
            j["match"] = self.matcher.score(j) if self.matcher.active else {}
            j["wm"] = work_mode(j)
            nc = norm(j["company"])
            j["fav"] = bool(nc) and any(f in nc for f in nf)

    def is_followed(self, company):
        nc = norm(company)
        return bool(nc) and any(norm(f) and norm(f) in nc for f in self.follow)

    def toggle_follow(self, company):
        """Följ/sluta följa en arbetsgivare (används av stjärnan på korten och i förhandsvisningen)."""
        nc = norm(company)
        if self.is_followed(company):
            self.follow = [f for f in self.follow if not (norm(f) and norm(f) in nc)]
        else:
            self.follow = self.follow + [company]
        self.annotate(self.jobs)
        self.save_settings()
        self.refresh_my()
        self.refresh_fav_look()
        on = self.is_followed(company)
        self.status.configure(text=f"{'Följer nu' if on else 'Slutade följa'} {company}.", text_color="#facc15" if on else "#c3c9d9")
        return on

    def refresh_fav_look(self):
        for r in self.card_refs:
            try:
                fav = bool(r["j"].get("fav"))
                r["card"].configure(highlightthickness=0)
                if r["star"] is not None:
                    r["star"].configure(text="★" if fav else "☆")
                if fav and r["chip"] is None:
                    r["chip"] = TkLabel(
                        r["meta"], text=" ★ Följer ",
                        bg=self.ui["warning_surface"], fg=self.ui["warning"],
                        font=self.f_badge, padx=3, pady=2,
                    )
                    r["chip"].pack(side="left", padx=(6, 0))
                elif not fav and r["chip"] is not None:
                    r["chip"].destroy()
                    r["chip"] = None
            except tk.TclError:  # kortet har dolts
                pass

    def set_my(self, match_cfg, follow):
        self.match_cfg, self.follow = match_cfg, follow
        self.matcher = Matcher(match_cfg)
        self.annotate(self.jobs)
        self.save_settings()
        self.refresh_my()
        self.render()
        self.status.configure(text="Matchning och arbetsgivare sparade.", text_color="#4ade80")

    def refresh_my(self):
        m = self.match_cfg
        self.my_label.configure(text=f"{len(m['want'])} önskade · {len(m['key'])} viktiga · {len(m['excl'])} uteslutna\n{len(self.follow)} följda arbetsgivare")

    def open_my(self):
        MyDialog(self)

    # --- ansökningsspårare
    def save_track(self):
        save_json(ANSOK_FILE, list(self.track.values()))

    def track_add(self, j, status="Intressant"):
        k = j["url"] or f"{j['title']}|{j['company']}"
        if k in self.track:
            return self.track[k]
        dl = ((j.get("det") or {}).get("deadline"))
        e = {"id": k, "url": j["url"], "title": j["title"], "company": j["company"], "place": j["place"], "source": j["source"],
             "status": status, "added": iso_today(), "applied": None, "follow": None, "deadline": dl.date().isoformat() if dl else None,
             "notes": "", "contact": "", "log": [[iso_today(), status]]}
        self.track[k] = e
        self.after_track_change()
        return e

    def track_set_status(self, e, status):
        if status == e["status"]:
            return
        e["status"] = status
        e.setdefault("log", []).append([iso_today(), status])
        if status == "Ansökt":
            e["applied"] = e.get("applied") or iso_today()
            e["follow"] = e.get("follow") or (dt.date.today() + dt.timedelta(days=7)).isoformat()  # påminnelse om en vecka
        elif status in ("Avslag", "Ej aktuell", "Erbjudande"):
            e["follow"] = None

    def track_due(self):
        """Uppföljningar som är dags och deadlines som närmar sig (<= 2 dagar)."""
        out = []
        for e in self.track.values():
            d = days_to(e.get("follow") or "")
            if e["status"] in ("Ansökt", "Intervju") and d is not None and d <= 0:
                out.append((d, T(f"Följ upp {e['title'][:34]} ({e['company'][:22]})") + (T(f" – försenad {-d} d") if d < 0 else " " + T("idag"))))
            d2 = days_to(e.get("deadline") or "")
            if e["status"] == "Intressant" and d2 is not None and 0 <= d2 <= 2:
                out.append((d2 - 5, T(f"Sista ansökningsdag {'idag' if d2 == 0 else f'om {d2} d'}: {e['title'][:34]}")))
        return sorted(out)

    def refresh_track_label(self):
        due = self.track_due()
        if hasattr(self, "nav_items") and "saved" in self.nav_items:
            self.nav_items["saved"]["button"].configure(
                text=f"{T('Sparat')} · {len(self.track)}" + (f"  {len(due)}!" if due else "")
            )
            self._update_nav_styles()

    def announce_due(self):
        due = self.track_due()
        if due and not self.searching:
            self.status.configure(text="⏰ " + "   ·   ".join(t for _, t in due[:3]) + ("  (öppna Mina ansökningar)" if len(due) > 3 else ""), text_color="#fbbf24")

    def after_track_change(self):
        self.save_track()
        self.refresh_track_label()
        try:
            if self.track_win is not None and self.track_win.winfo_exists():
                self.track_win.refresh()
        except Exception:
            self.track_win = None

    def open_track(self):
        try:
            if self.track_win is not None and self.track_win.winfo_exists():
                self.track_win.refresh()
                self.track_win.lift()
                bring_front(self.track_win)
                return
        except Exception:
            pass
        self.track_win = TrackerDialog(self)

    def track_from_card(self, j, btn):
        self.track_add(j)
        btn.configure(text="✔")
        self.status.configure(text=f"“{j['title'][:50]}” sparad i Mina ansökningar (Intressant).", text_color="#4ade80")

    # --- hemort & avstånd
    def refresh_home(self):
        name = (self.home or {}).get("name")
        self.home_label.configure(text=f"Hemort: {name}" if name else "Ingen hemort vald")
        if not name:
            txt = "Sätt hemort under Verktyg för att se och filtrera på avstånd"
        elif self.use_transit.get():
            txt = f"🚆 restid med kollektivtrafik räknas från {name} (ankomst ca 08:00 en vardag)"
        else:
            txt = f"📍 avstånd (fågelväg) räknas från {name}"
        self.home_info.configure(text=txt)

    def apply_distances(self):
        h = (self.home or {}).get("coords")
        hk = norm((self.home or {}).get("name", ""))
        use = self.use_transit.get()
        for j in self.jobs:
            k = place_key(j)
            c = j.get("geo") or self.geo.get(k)
            j["km"] = round(haversine(h, c)) if (h and c) else None
            t = self.transit.get(f"{hk}|{k}") if (h and use) else None
            j["trip"] = t["min"] if t and t.get("mode") in ("transit", "walk") else None
            j["tmode"] = t.get("mode") if t else None

    def transit_toggle(self):
        opts = DIST_MIN_OPTS if self.use_transit.get() else DIST_KM_OPTS
        self.dist_menu.configure(values=[T(x) for x in opts])
        self.fdist.set(T(opts[0]))
        self.apply_distances()
        self.start_transit()
        self.refresh_home()
        self.save_settings()
        self.render()

    def auto_start(self):
        if self.auto.get() and not self.searching:
            self.start(quiet=True)

    def set_home(self):
        name = ctk.CTkInputDialog(text="Din hemort (stad, kommun eller adress):", title="Hemort").get_input()
        if not name or not name.strip():
            return
        if not self.contact:
            c = ctk.CTkInputDialog(text="Restidstjänsten Transitous vill ha en kontaktuppgift i sina loggar (valfritt, t.ex. din e-post). "
                                   "Lämna tomt för att hoppa över:", title="Kontakt för restidstjänsten").get_input()
            self.contact = (c or "").strip()
        self.status.configure(text="Letar upp hemorten…", text_color="#8b93a7")
        threading.Thread(target=self._home_worker, args=(name.strip(),), daemon=True).start()

    def _home_worker(self, name):
        try:
            c = geocode(f"{name}, Sverige")
        except Exception as e:
            log_error("Slå upp hemort", e)
            c = None
        self.q.put(("home", name, c))

    def start_geo(self):
        if self.geo_busy or not (self.home or {}).get("coords"):
            return
        todo = {}
        for j in self.jobs:
            k = place_key(j)
            if not j.get("geo") and k and k not in self.geo and k not in todo:
                todo[k] = j["place"].split(",")[0].strip()
        if todo:
            self.geo_busy = True
            threading.Thread(target=self._geo_worker, args=(list(todo.items())[:80],), daemon=True).start()

    def _geo_worker(self, items):
        fails = 0
        try:
            for i, (k, p) in enumerate(items):
                try:
                    self.geo[k] = geocode(f"{p}, Sverige")  # None = orten hittades inte (cachas)
                    fails = 0
                except Exception as e:
                    log_error(f"Koordinater för {p}", e)
                    fails += 1
                    if fails >= 3:
                        break
                if i % 8 == 7:
                    self.q.put(("geo", i + 1, len(items), False))
                time.sleep(1.1)  # Nominatims regel: max 1 anrop per sekund
        finally:
            save_json(GEO_FILE, self.geo)
            self.geo_busy = False
            self.q.put(("geo", len(items), len(items), True))

    # --- dolda annonser (med ångra)
    def remember_hidden(self, j):
        self.hidden.add(j["url"])
        self.hidden_info[j["url"]] = {"t": j["title"], "c": j["company"]}
        self.last_hidden.append(j["url"])
        self.save_state()
        self.status.configure(text=f"Dold: {j['title'][:60]}  (Ctrl+Z ångrar, eller se “Dolda annonser…”)", text_color="#c3c9d9")

    def unhide(self, url):
        self.hidden.discard(url)
        self.hidden_info.pop(url, None)
        self.save_state()
        self.render()

    def undo_hide(self):
        while self.last_hidden:
            u = self.last_hidden.pop()
            if u in self.hidden:
                self.unhide(u)
                self.status.configure(text="Ångrade senaste dolda annons.", text_color="#4ade80")
                return

    # --- filer, säkerhetskopia, diagnos
    def open_path(self, path):
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as e:
            log_error("Öppna fil", e)

    def backup(self):
        path = filedialog.asksaveasfilename(defaultextension=".zip", initialfile=f"nornix_backup_{dt.date.today()}.zip", filetypes=[("Zip", "*.zip")])
        if not path:
            return
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(os.listdir(DATA_DIR)):
                if f.endswith(".json"):
                    z.write(os.path.join(DATA_DIR, f), f)
        self.status.configure(text=f"Säkerhetskopia sparad: {path}", text_color="#4ade80")

    def restore(self):
        path = filedialog.askopenfilename(filetypes=[("Säkerhetskopia", "*.zip")])
        if not path:
            return
        if not messagebox.askyesno("Återställ", "Det här ersätter dina nuvarande inställningar, ansökningar och historik med innehållet i säkerhetskopian. "
                                   "En kopia av nuvarande data sparas först i datamappen. Fortsätta?"):
            return
        try:
            with zipfile.ZipFile(os.path.join(DATA_DIR, "fore_aterstallning.zip"), "w", zipfile.ZIP_DEFLATED) as z:
                for f in os.listdir(DATA_DIR):
                    if f.endswith(".json"):
                        z.write(os.path.join(DATA_DIR, f), f)
            with zipfile.ZipFile(path) as z:
                for n in z.namelist():
                    if n.endswith(".json") and "/" not in n and "\\" not in n:  # bara filer direkt i zippen
                        with z.open(n) as src, open(os.path.join(DATA_DIR, n), "wb") as dst:
                            dst.write(src.read())
        except Exception as e:
            log_error("Återställ säkerhetskopia", e)
            messagebox.showerror("Återställ", f"Det gick inte: {e}")
            return
        self.skip_save = True  # så att appens nuvarande data inte skriver över det återställda
        messagebox.showinfo("Återställ", "Klart! Appen stängs nu – starta den igen så är allt som i säkerhetskopian.")
        self.destroy()

    def make_diagnostics(self):
        s = dict(self.settings)
        s["jooble_key"] = "(satt)" if s.get("jooble_key") else "(ej satt)"
        s["home"] = "(satt)" if s.get("home") else "(ej satt)"
        for k in ("match", "follow", "profiles", "custom"):  # personligt innehåll tas inte med
            s[k] = f"({len(s.get(k) or [])} st)"
        lib = lambda m: "ja" if importable(m) else "nej"
        lines = [f"Nornix diagnos – {dt.datetime.now():%Y-%m-%d %H:%M:%S}", f"System: {platform.platform()} | Python {sys.version.split()[0]}",
                 f"Bibliotek: customtkinter={lib('customtkinter')} requests={lib('requests')} bs4={lib('bs4')} lxml={lib('lxml')} curl_cffi={lib('curl_cffi')} pypdf={lib('pypdf')}",
                 f"Data: {len(self.jobs)} annonser i listan, {len(self.hist)} i historik, {len(self.track)} ansökningar, {len(self.hidden)} dolda, {len(self.transit)} restider, {len(self.geo)} orter",
                 f"Transitous-version: {TRANSIT_VER or 'ej testad'} | dagens restidsförfrågningar: {(self.store.get('transit_budget') or {}).get('n', 0)}",
                 "", "Källstatus:"]
        for name, st in (self.store.get("sources") or {}).items():
            lines.append(f"  {name}: {st.get('state')} ({ago(st.get('at', ''))}) hämtade={st.get('n')} {st.get('msg', '')}")
        lines += ["", "Inställningar:", json.dumps(s, ensure_ascii=False, indent=1, default=str), "", "Självtest:"]
        lines += [f"  {'OK  ' if ok else 'FEL '} {name}" for name, ok in selftest()]
        lines += ["", "Senaste delen av felrapport.txt:"]
        try:
            with open(LOG_FILE, encoding="utf-8", errors="ignore") as f:
                lines.append(redact_sensitive(f.read()[-25000:]))
        except Exception:
            lines.append("(ingen felrapport)")
        path = os.path.join(APP_DIR, "diagnos.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        self.status.configure(text=f"Diagnosfil sparad: {path} – skicka den till mig om något krånglar.", text_color="#4ade80")
        self.open_path(APP_DIR)

    def on_close(self):
        if not getattr(self, "skip_save", False):
            try:
                self.save_settings()
            except Exception as e:
                log_error("Spara vid stängning", e)
        self.destroy()

    # --- kalender (.ics)
    def ics_events(self):
        ev = []
        for e in self.track.values():
            uid = zlib.crc32(e["id"].encode("utf-8", "ignore"))
            note = (e.get("notes") or "") + ("\n" + e["url"] if e.get("url") else "")
            if e["status"] in ("Ansökt", "Intervju") and e.get("follow"):
                ev.append((f"fu{uid}", dt.date.fromisoformat(e["follow"]), T(f"Följ upp: {e['title']} ({e['company']})"), note))
            if e["status"] == "Intressant" and e.get("deadline"):
                ev.append((f"dl{uid}", dt.date.fromisoformat(e["deadline"]), T(f"Sista ansökningsdag: {e['title']} ({e['company']})"), note))
        return ev

    def export_ics(self):
        ev = self.ics_events()
        if not ev:
            self.status.configure(text="Inga uppföljningar eller sista ansökningsdagar att exportera.", text_color="#fbbf24")
            return
        path = filedialog.asksaveasfilename(defaultextension=".ics", initialfile="nornix.ics", filetypes=[("Kalenderfil", "*.ics")])
        if path:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(ics_text(ev))
            self.status.configure(text=f"{len(ev)} kalenderhändelser sparade – öppna filen så läggs de in i Outlook/Google Kalender.", text_color="#4ade80")

    def deadline_to_calendar(self, j):
        d = (j.get("det") or {}).get("deadline")
        if not d:
            return
        path = os.path.join(DATA_DIR, "sista_ansokningsdag.ics")
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(ics_text([(f"j{zlib.crc32(j['url'].encode('utf-8', 'ignore'))}", d.date(), T(f"Sista ansökningsdag: {j['title']} ({j['company']})"), j["url"])]))
        self.open_path(path)

    # --- CV-orden, sammanfattning
    def add_match_words(self, words, key=False):
        cfg = self.match_cfg
        target = cfg["key" if key else "want"]
        have = {norm(w) for w in cfg["want"] + cfg["key"]}
        added = [w for w in words if norm(w) not in have]
        target.extend(added)
        self.matcher = Matcher(cfg)
        self.annotate(self.jobs)
        self.save_settings()
        self.refresh_my()
        self.render()
        self.status.configure(text=f"{len(added)} ord lades till i matchningen.", text_color="#4ade80")

    def digest_text(self, jobs):
        if not jobs:
            return ""
        n_new = sum(1 for j in jobs if j.get("new"))
        n_good = sum(1 for j in jobs if (j.get("match") or {}).get("pct") is not None and j["match"]["pct"] >= 60)
        n_fav = sum(1 for j in jobs if j.get("fav"))
        n_soon = sum(1 for j in jobs if (deadline_days(j) is not None and 0 <= deadline_days(j) <= 7))
        n = f"{len(jobs)} annons" + ("er" if len(jobs) != 1 else "")
        parts = [n, f"{n_new} nya sedan sist"] if n_new else [n]
        if n_good:
            parts.append(f"{n_good} matchar ≥ 60 %")
        if n_fav:
            parts.append(f"{n_fav} från följda arbetsgivare")
        if n_soon:
            parts.append(f"{n_soon} har sista ansökningsdag inom 7 dagar")
        return T("Sammanfattning: ") + "  ·  ".join(T(p) for p in parts)

    # --- restid med kollektivtrafik (Transitous)
    def start_transit(self):
        h = (self.home or {}).get("coords")
        if not (h and self.use_transit.get()) or self.transit_busy or self.geo_busy:
            return
        hk, now, counts, dest = norm(self.home["name"]), time.time(), Counter(), {}
        for j in self.jobs:
            k = place_key(j)
            c = j.get("geo") or self.geo.get(k) if k else None
            if c:
                counts[k] += 1
                dest.setdefault(k, c)
        todo = []
        for k, _ in counts.most_common():  # vanligaste orterna först
            e = self.transit.get(f"{hk}|{k}")
            if e and now - e.get("t", 0) < (30 if e.get("mode") != "none" else 7) * 86400:
                continue
            if haversine(h, dest[k]) > 350:  # för långt för att vara en pendling – spara förfrågan
                self.transit[f"{hk}|{k}"] = {"min": None, "mode": "none", "t": now}
                continue
            todo.append((k, dest[k]))
        if todo:
            self.transit_busy = True
            threading.Thread(target=self._transit_worker, args=(hk, h, todo), daemon=True).start()

    def _transit_worker(self, hk, h, items):
        ua = f"Nornix/1.0 (personligt, icke-kommersiellt jobbsokarverktyg; kontakt: {self.contact or 'ej angiven'})"
        done, fails, state = 0, 0, True
        try:
            for k, c in items:
                b = self.store.setdefault("transit_budget", {})
                if b.get("date") != iso_today():
                    b.update(date=iso_today(), n=0)
                if b["n"] >= TRANSIT_DAILY_LIMIT:
                    state = "budget"
                    break
                b["n"] += 1
                try:
                    m, mode = transit_plan(h, c, ua)
                    self.transit[f"{hk}|{k}"] = {"min": m, "mode": mode, "t": time.time()}
                    fails = 0
                except Blocked as e:
                    log_error("Restid (Transitous)", e)
                    state = "blocked"
                    break
                except Exception as e:
                    log_error(f"Restid till {k}", e)
                    fails += 1
                    if fails >= 3:
                        state = "error"
                        break
                    continue
                done += 1
                if done % 10 == 0:
                    self.q.put(("transit", done, len(items), False))
                time.sleep(1.3)
        finally:
            save_json(RESTID_FILE, self.transit, indent=None)
            self.save_state()
            self.transit_busy = False
            self.q.put(("transit", done, len(items), state))

    # --- källor: val, varning och paus
    def _source_row(self, parent, s, st, default):
        v = tk.BooleanVar(value=st.get("sources2", {}).get(s, default))
        self.source_vars[s] = v
        ctk.CTkCheckBox(parent, text=s, variable=v, command=lambda: self.source_clicked(s)).pack(anchor="w", padx=8, pady=(3, 0))
        lb = ctk.CTkLabel(parent, text="", font=ctk.CTkFont(size=13), wraplength=235, justify="left")
        lb.pack(anchor="w", padx=(34, 8), pady=(0, 3))
        self.bind_wrap(lb, parent, inset=52, minimum=180)
        lb.bind("<Button-1>", lambda e: self.show_source_msg(s))
        self.src_lbl[s] = lb

    def source_clicked(self, s):
        v = self.source_vars[s]
        if v.get() and s in SOURCE_WARN and not messagebox.askyesno(T("Experimentell källa"), T(SOURCE_WARN[s])):
            v.set(False)

    def _sources_button_text(self):
        active = sum(1 for source in SOURCES if self.source_vars.get(source) and self.source_vars[source].get())
        label = "Dölj jobbkällor" if self.sources_open else "Visa jobbkällor"
        return f"{T(label)} · {active} {T('AKTIVA').lower()}" if not self.sources_open else T(label)

    def toggle_sources(self):
        self.sources_open = not self.sources_open
        if self.sources_open:
            self.source_box.pack(fill="x", padx=4, pady=(0, 4), before=self.sources_btn)
        else:
            self.source_box.pack_forget()
        self.sources_btn.configure(text=self._sources_button_text())

    def toggle_adv_sources(self):
        self.adv_open = not self.adv_open
        if self.adv_open:
            self.adv_src.pack(fill="x", after=self.adv_btn)
            self.adv_btn.configure(text="Dölj extra källor ▴")
        else:
            self.adv_src.pack_forget()
            self.adv_btn.configure(text="Visa fler källor ▾")

    def cooldown_left(self, s):
        until = (self.store.get("cooldown") or {}).get(s, 0)
        return int((until - time.time()) / 60) + 1 if until > time.time() else 0

    # --- filterrad: avancerade filter döljs tills man vill se dem
    def advanced_active(self):
        pairs = ((self.fdead, DEAD_OPTS[0]), (self.femp, EMP_OPTS[0]), (self.fhrs, HRS_OPTS[0]), (self.fmatch, MATCH_OPTS[0]), (self.fwork, WORK_OPTS[0]))
        n = sum(1 for v, d in pairs if U(v.get()) != d)
        return n + (U(self.fdist.get()) not in (DIST_KM_OPTS[0], DIST_MIN_OPTS[0])) + bool(self.ffav.get())

    def update_filter_label(self):
        n = self.advanced_active()
        self.more_btn.configure(text="Färre filter ▴" if self.filters_open else (f"Fler filter ▾ ({n})" if n else "Fler filter ▾"))

    def apply_filter_bar(self):
        if not self.toolbar_open:
            self.tb.grid_remove()
            self.toolbar_actions.grid_remove()
            self.tb2.grid_remove()
            self.tb3.grid_remove()
            self.collapsed_toolbar.grid()
            self.update_filter_label()
            return
        self.collapsed_toolbar.grid_remove()
        self.tb.grid()
        self.toolbar_actions.grid()
        if self.filters_open:
            self.tb2.grid()
            self.tb3.grid()
        else:
            self.tb2.grid_remove()
            self.tb3.grid_remove()
        self.update_filter_label()

    def toggle_toolbar(self):
        self.toolbar_open = not self.toolbar_open
        self.apply_filter_bar()
        self.save_settings()

    def focus_filter_entry(self):
        if not self.toolbar_open:
            self.toggle_toolbar()
        self.after(60, self.fq_entry.focus_set)

    def toggle_filters(self):
        self.filters_open = not self.filters_open
        self.apply_filter_bar()
        self.save_settings()

    def reset_filters(self):
        for var, opts in ((self.fdead, DEAD_OPTS), (self.femp, EMP_OPTS), (self.fhrs, HRS_OPTS), (self.fmatch, MATCH_OPTS),
                          (self.fwork, WORK_OPTS), (self.fdist, DIST_MIN_OPTS if self.use_transit.get() else DIST_KM_OPTS)):
            var.set(T(opts[0]))
        self.ffav.set(False)
        self.render()

    # --- tomma lägen: vänlig vägledning i stället för en tom ruta
    def retry(self, **changes):
        if "hours" in changes:
            self.hours.set(changes["hours"])
        if "strict" in changes:
            self.strict.set(changes["strict"])
        if "general" in changes:
            self.general.set(changes["general"])
        self.start()

    def empty_state(self, kind):
        p = self.ui
        card = TkFrame(
            self.list.inner, bg=p["surface_alt"], padx=26, pady=22,
            highlightthickness=1, highlightbackground=p["border"],
        )
        card.pack(fill="x", padx=12, pady=18)
        heading = ctk.CTkFont(size=19, weight="bold")
        if kind == "start":
            ctk.CTkLabel(
                card, text="Välkommen till Nornix",
                font=heading, text_color=p["text"], bg_color=p["surface_alt"],
            ).pack(anchor="w", pady=(0, 5))
            ctk.CTkLabel(
                card, text="Välj vad du vill hitta så samlar Nornix relevanta annonser på ett ställe.",
                text_color=p["muted"], font=ctk.CTkFont(size=13),
                bg_color=p["surface_alt"],
            ).pack(anchor="w", pady=(0, 12))
            steps = ctk.CTkFrame(card, fg_color="transparent")
            steps.pack(fill="x")
            for column, line in enumerate((
                "Välj jobbtitlar och område i sökpanelen till vänster.",
                "Välj jobbkällor och tidsperiod för sökningen.",
                "Tryck på Sök nya jobb för att hämta annonser.",
            )):
                steps.grid_columnconfigure(column, weight=1, uniform="welcome")
                step = ctk.CTkFrame(
                    steps, fg_color=p["surface"], corner_radius=9,
                    border_width=1, border_color=p["border"],
                )
                step.grid(row=0, column=column, sticky="nsew",
                          padx=(0 if column == 0 else 5, 5 if column < 2 else 0))
                ctk.CTkLabel(
                    step, text=f"{column + 1:02d}",
                    text_color=p["accent_text"], font=ctk.CTkFont(size=13, weight="bold"),
                ).pack(anchor="w", padx=12, pady=(10, 4))
                ctk.CTkLabel(
                    step, text=T(line), text_color=p["muted"],
                    font=ctk.CTkFont(size=13), wraplength=250, justify="left",
                ).pack(anchor="w", padx=12, pady=(0, 11))
            ctk.CTkButton(
                card, text="❓ Så funkar det", height=32, fg_color=p["surface"],
                hover_color=p["surface_hover"], text_color=p["text"],
                command=lambda: HelpDialog(self),
            ).pack(anchor="w", pady=(11, 0))
        elif kind == "none":
            ctk.CTkLabel(
                card, text="Inga annonser hittades",
                font=heading, text_color=p["text"], bg_color=p["surface_alt"],
            ).pack(anchor="w", pady=(0, 5))
            ctk.CTkLabel(
                card, text="Prova att bredda sökningen eller ändra några filter.",
                text_color=p["muted"], bg_color=p["surface_alt"],
            ).pack(anchor="w", pady=(0, 12))
            if self.hours.get() != "168":
                ctk.CTkButton(
                    card, text="Sök i 7 dagar", fg_color=p["accent"],
                    hover_color=p["accent_hover"], command=lambda: self.retry(hours="168"),
                ).pack(anchor="w", pady=3)
            if self.strict.get() and not self.general.get():
                ctk.CTkButton(
                    card, text="Låt titeln matcha friare", fg_color=p["surface"],
                    hover_color=p["surface_hover"], text_color=p["text"],
                    command=lambda: self.retry(strict=False),
                ).pack(anchor="w", pady=3)
            if not self.general.get():
                ctk.CTkButton(
                    card, text="Sök alla jobb på vald plats", fg_color=p["surface"],
                    hover_color=p["surface_hover"], text_color=p["text"],
                    command=lambda: self.retry(general=True),
                ).pack(anchor="w", pady=3)
        else:
            ctk.CTkLabel(
                card, text="Inget matchar dina filter",
                font=heading, text_color=p["text"], bg_color=p["surface_alt"],
            ).pack(anchor="w", pady=(0, 8))
            ctk.CTkLabel(
                card, text="Ta bort ett filter eller återställ dem för att se fler annonser.",
                text_color=p["muted"], bg_color=p["surface_alt"],
            ).pack(anchor="w", pady=(0, 12))
            ctk.CTkButton(
                card, text="Återställ filter", fg_color=p["accent"],
                hover_color=p["accent_hover"], command=self.reset_filters,
            ).pack(anchor="w")

    # --- uppdateringar
    def auto_update_check(self):
        if self.update_auto.get() and time.time() - self.last_update_check > 86400:  # högst en gång per dygn
            self.last_update_check = time.time()
            self.save_settings()
            self.check_updates()

    def check_updates(self, manual=False):
        if manual:
            self.status.configure(text="Söker efter uppdatering…", text_color="#8b93a7")
        threading.Thread(target=self._update_worker, args=(manual,), daemon=True).start()

    def _update_worker(self, manual):
        try:
            self.q.put(("update", fetch_latest_release(), manual, None))
        except Exception as e:
            if manual:
                log_error("Uppdateringskoll", e)
            self.q.put(("update", None, manual, str(e)))

    def on_update_info(self, info, manual, err):
        if err or not info or not info.get("version"):
            if manual:
                self.status.configure(text="Kunde inte kolla efter uppdatering (ingen internetanslutning?)", text_color="#fbbf24")
            return
        if is_newer(info["version"]) and (manual or info["version"] != self.skipped_version):
            self.update_info = info
            self.update_btn.grid()
            self.status.configure(text=f"Nornix {info['version']} finns – tryck på ⬆ uppe till höger.", text_color="#4ade80")
            if manual:
                self.show_update()
        else:
            self.update_btn.grid_remove()
            if manual:
                self.status.configure(text=f"Du har den senaste versionen ({APP_VERSION}).", text_color="#4ade80")

    def show_update(self):
        if self.update_info:
            self.update_dlg = UpdateDialog(self, self.update_info)

    def skip_version(self, v):
        self.skipped_version = v
        self.update_btn.grid_remove()
        self.save_settings()

    def install_update(self, info, dlg):
        path = os.path.join(os.environ.get("TEMP") or APP_DIR, "Nornix-Setup.exe")
        if not info.get("sha256"):
            webbrowser.open(info["page"])
            dlg.msg.configure(text=T("Ingen verifierbar SHA-256-kontrollsumma finns för den här releasen. Öppnar releasesidan i stället."))
            return
        threading.Thread(target=self._download_worker, args=(info["asset"], path, info["sha256"]), daemon=True).start()

    def _download_worker(self, url, path, expected_sha256):
        try:
            digest, got = hashlib.sha256(), 0
            with requests.get(url, stream=True, timeout=30) as r:
                r.raise_for_status()
                total = int(r.headers.get("content-length") or 0)
                with open(path, "wb") as f:
                    for chunk in r.iter_content(1 << 16):
                        if not chunk:
                            continue
                        f.write(chunk)
                        digest.update(chunk)
                        got += len(chunk)
                        if total and got % (1 << 20) < (1 << 16):
                            self.q.put(("download", got / total, None))
            if os.path.getsize(path) < 5_000_000:
                raise RuntimeError("Nedladdningen verkar ofullständig")
            actual = digest.hexdigest().lower()
            if not re.fullmatch(r"[a-f0-9]{64}", str(expected_sha256 or "").lower()):
                raise RuntimeError("Ogiltig SHA-256-kontrollsumma för uppdateringen")
            if actual != expected_sha256.lower():
                raise RuntimeError("SHA-256-kontrollen misslyckades. Installationsfilen har inte startats.")
            self.q.put(("download", 1.0, path))
        except Exception as e:
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass
            log_error("Ladda ner uppdatering", e)
            self.q.put(("download", -1, str(e)))

    def on_download(self, frac, extra):
        dlg = self.update_dlg
        try:
            if frac < 0:
                dlg.msg.configure(text=T(f"Nedladdningen misslyckades: {extra}"))
                dlg.main.configure(state="normal", text="⬇ Öppna nedladdningssidan", command=lambda: webbrowser.open(self.update_info["page"]))
            elif extra:  # klar – starta installationen och stäng Nornix så att filerna kan bytas ut
                dlg.msg.configure(text="Installationen startar – Nornix stängs och startas om automatiskt.")
                subprocess.Popen([extra, "/SILENT", "/SUPPRESSMSGBOXES", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"])
                self.after(1200, self.on_close)
            else:
                dlg.bar.set(frac)
                dlg.msg.configure(text=f"Laddar ner… {int(frac * 100)} %")
        except Exception as e:
            log_error("Visa nedladdning", e)

    def open_detail(self, j):
        DetailDialog(self, j)

    # --- källstatus
    def update_source_status(self, stat, sources):
        now = dt.datetime.now().isoformat(timespec="seconds")
        store = self.store.setdefault("sources", {})
        for s in sources:
            x = stat[s]
            if x["tries"] == 0:
                continue
            if x["blocked"] or (x["err"] and x["err"] >= x["tries"]):
                state = "fail"
            elif x["err"] or x["raw"] == 0:
                state = "warn"
            else:
                state = "ok"
            old = store.get(s, {})
            store[s] = {"state": state, "at": now, "ok_at": now if state == "ok" else old.get("ok_at"), "n": x["raw"],
                        "msg": x["msg"] or ("Inga träffar hämtades (kan vara tomt – eller en sida som ändrats)" if x["raw"] == 0 else "")}

    def refresh_status(self):
        col = {"ok": "#4ade80", "warn": "#fbbf24", "fail": "#f87171"}
        txt = {"ok": "fungerar", "warn": "delvis / inga träffar", "fail": "blockerad / fel"}
        for s, lb in self.src_lbl.items():
            st = self.store.get("sources", {}).get(s)
            if not st:
                lb.configure(text="○ ej testad · ⚠ experimentell" if s in EXPERIMENTAL else "○ ej testad", text_color="#6b7390")
                continue
            extra = f" · {st['n']} hämtade" if st["state"] != "fail" else ""
            lb.configure(text=f"● {T(txt[st['state']])} · {T(ago(st['at']))}{T(extra)}", text_color=col[st["state"]])

    def show_source_msg(self, s):
        st = self.store.get("sources", {}).get(s)
        if not st:
            self.status.configure(text=f"{s}: ingen information ännu – tryck på “Testa alla källor”.", text_color="#c3c9d9")
            return
        ok = f"  Senast fungerande: {ago(st['ok_at'])}." if st.get("ok_at") else "  Har ännu inte fungerat."
        self.status.configure(text=f"{s}: {st['msg'] or 'Inga problem.'}{ok}", text_color="#c3c9d9")

    # --- sökprofiler
    def profile_names(self):
        return [T(PROFILE_NONE)] + sorted(self.settings.get("profiles", {}))

    def profile_data(self):
        return {"titles": {t: v.get() for t, v in self.title_vars.items()}, "sources": {s: v.get() for s, v in self.source_vars.items()},
                "hours": self.hours.get(), "general": self.general.get(), "strict": self.strict.get(), "undated": self.undated.get(),
                "kommuner": sorted(self.selected),
                "filters": {"dead": U(self.fdead.get()), "emp": U(self.femp.get()), "hrs": U(self.fhrs.get()), "mt": U(self.fmatch.get()), "dist": U(self.fdist.get()), "wm": U(self.fwork.get())},
                "match": self.match_cfg, "follow": self.follow}

    def on_profile(self, name):
        p = self.settings.get("profiles", {}).get(name)
        if not p:
            return
        for t, c in p["titles"].items():
            if t in self.title_vars:
                self.title_vars[t].set(c)
            else:
                self.add_title(t, c)
        for t, v in self.title_vars.items():
            if t not in p["titles"]:
                v.set(False)
        for s, v in self.source_vars.items():
            v.set(p["sources"].get(s, s in MAIN_SOURCES))
        self.hours.set(p.get("hours", "48"))
        self.general.set(p.get("general", False))
        self.strict.set(p.get("strict", True))
        self.undated.set(p.get("undated", True))
        self.selected = {k for k in p.get("kommuner", []) if k in KOM2LAN}
        self.refresh_loc()
        f = p.get("filters", {})
        for var, key, opts in ((self.fdead, "dead", DEAD_OPTS), (self.femp, "emp", EMP_OPTS), (self.fhrs, "hrs", HRS_OPTS), (self.fmatch, "mt", MATCH_OPTS),
                                (self.fdist, "dist", DIST_KM_OPTS + DIST_MIN_OPTS), (self.fwork, "wm", WORK_OPTS)):
            var.set(T(f.get(key) if f.get(key) in opts else opts[0]))
        if "match" in p:
            self.match_cfg = {"want": [], "key": [], "excl": [], "hide_excl": True, **p["match"]}
            self.matcher = Matcher(self.match_cfg)
        if "follow" in p:
            self.follow = list(p["follow"])
        self.annotate(self.jobs)
        self.refresh_my()
        self.save_settings()
        self.render()
        self.status.configure(text=f"Profilen “{name}” inläst – tryck på Sök för att använda den.", text_color="#4ade80")

    def save_profile(self):
        name = ctk.CTkInputDialog(text="Namn på profilen (finns den redan skrivs den över):", title="Spara sökprofil").get_input()
        if not name or not name.strip():
            return
        name = name.strip()[:40]
        profiles = dict(self.settings.get("profiles", {}))
        profiles[name] = self.profile_data()
        self.settings["profiles"] = profiles
        self.profile.set(name)
        self.profile_menu.configure(values=self.profile_names())
        self.save_settings()
        self.status.configure(text=f"Profilen “{name}” sparad.", text_color="#4ade80")

    def delete_profile(self):
        name = self.profile.get()
        profiles = dict(self.settings.get("profiles", {}))
        if name in profiles:
            del profiles[name]
            self.settings["profiles"] = profiles
            self.profile.set(T(PROFILE_NONE))
            self.profile_menu.configure(values=self.profile_names())
            self.save_settings()
            self.status.configure(text=f"Profilen “{name}” togs bort.", text_color="#fbbf24")

    def hide(self, j, card):
        self.remember_hidden(j)
        card.destroy()
        self.count.configure(text=f"{max(0, len(self.vis) - 1)} av {len(self.jobs)} visas")


if __name__ == "__main__":
    if "--selftest" in sys.argv:  # python nornix.py --selftest
        results = selftest()
        for name, ok in results:
            print(("OK   " if ok else "FEL  ") + name)
        sys.exit(0 if all(ok for _, ok in results) else 1)
    try:
        App().mainloop()
    except Exception as e:
        log_error("Programkrasch", e)
        raise
