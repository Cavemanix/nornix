"""Mobile job-source adapters aligned with Nornix desktop 1.5.

Open APIs are preferred. HTML sources use low request volume and per-source
caching. Sources with restrictive terms or repeated bot protection are not
scraped automatically.
"""
from __future__ import annotations

import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from html import unescape
from urllib.parse import quote, urljoin, urlparse, urlunparse, parse_qsl, urlencode

import requests
from bs4 import BeautifulSoup

from .models import normalize_job_record
from .locations import selected_region_codes, matches_selected_location


HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; Nornix/1.0; mobile job search)",
    "Accept-Language": "sv-SE,sv;q=0.9,en;q=0.6",
}
TIMEOUT = (7, 22)
_CACHE: dict[tuple, tuple[float, list[dict]]] = {}
TTL = 900

BUILTIN_SITES = {
    "Randstad": "https://www.randstad.se/jobb/",
    "Academic Work": "https://www.academicwork.se/lediga-jobb",
    "StudentConsulting": "https://www.studentconsulting.com/sv/lediga-jobb/?page=1",
    "Lernia": "https://www.lernia.se/Jobb/",
    "Manpower": "https://www.manpower.se/sv/lediga-jobb",
}

SOURCE_NOTICES = {
    "Jobbsafari": "Avstängd i mobilversionen. Jobbsafaris villkor begränsar systematisk hämtning och återpublicering utan skriftligt godkännande.",
    "LinkedIn": "Avstängd i mobilversionen eftersom LinkedIns villkor förbjuder automatisk hämtning.",
    "Indeed": "Avstängd i mobilversionen eftersom automatiska sökningar ofta blockeras och kan omfattas av begränsningar.",
    "Jooble": "Kräver en egen Jooble API-nyckel. Lägg till den i inställningarna för att använda den officiella API-integrationen.",
}


def _text(value):
    if value is None:
        return ""
    if isinstance(value, dict):
        for key in ("text", "label", "name", "value", "title"):
            if value.get(key):
                return _text(value[key])
        return ""
    if isinstance(value, (list, tuple)):
        return ", ".join(filter(None, (_text(x) for x in value)))
    return " ".join(str(value).replace("\xa0", " ").split())


def _date(value):
    if value in (None, ""):
        return ""
    if isinstance(value, (int, float)):
        try:
            stamp = value / 1000 if value > 10_000_000_000 else value
            return datetime.fromtimestamp(stamp, timezone.utc).astimezone().isoformat(timespec="seconds")
        except (ValueError, OverflowError, OSError):
            return ""
    raw = _text(value)
    try:
        normalized = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo:
            parsed = parsed.astimezone()
        return parsed.isoformat(timespec="seconds")
    except (ValueError, TypeError, OverflowError):
        return raw[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", raw) else ""


def _job(title, company="", place="", published="", url="", source="", description="", **extra):
    if not isinstance(url, str) or urlparse(url).scheme not in {"http", "https"} or not urlparse(url).netloc:
        url = ""
    if not _text(title):
        return None
    details = dict(extra.pop("det", {}) or {})
    if description and not details.get("description"):
        details["description"] = _text(description)[:8000]
    published_text = _date(published)
    date_only = bool(extra.pop("date_only", len(published_text) == 10))
    record = {
        "title": _text(title), "company": _text(company), "place": _text(place),
        "date": published_text, "published": published_text, "url": url,
        "source": source, "snippet": _text(description)[:240], "det": details,
        "date_only": date_only,
        "public": bool(extra.pop("public", False)),
        "tags": _text(extra.pop("tags", "")), "lan": _text(extra.pop("lan", "")),
    }
    record.update(extra)
    return normalize_job_record(record)


def _get(url, params=None, *, source="jobbsajt", timeout=TIMEOUT):
    response = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
    if response.status_code in (401, 403, 429):
        raise RuntimeError(f"{source} begränsade förfrågan (HTTP {response.status_code}). Källan pausas i den här sökningen.")
    response.raise_for_status()
    return response


def _cached(key, loader, ttl=TTL):
    now = time.monotonic()
    hit = _CACHE.get(key)
    if hit and now - hit[0] < ttl:
        return [dict(j) for j in hit[1]]
    value = loader()
    _CACHE[key] = (time.monotonic(), value)
    if len(_CACHE) > 160:
        expired = [k for k, (stamp, _) in _CACHE.items() if time.monotonic() - stamp > 3600]
        for old in expired:
            _CACHE.pop(old, None)
    return [dict(j) for j in value]


def _jobtech(query, settings, public_only=False):
    hours = int(settings.get("hours", 48))
    cutoff = datetime.now().astimezone() - timedelta(hours=hours)
    params = {"published-after": cutoff.strftime("%Y-%m-%dT%H:%M:%S"), "limit": 100, "sort": "pubdate-desc"}
    if query:
        params["q"] = query
    regions = selected_region_codes(settings.get("kommuner", []))
    if regions and not settings.get("remote_any"):
        params["region"] = regions
    data = _get("https://jobsearch.api.jobtechdev.se/search", params, source="Arbetsförmedlingen").json()
    result = []
    for hit in data.get("hits", []) if isinstance(data, dict) else []:
        employer = hit.get("employer") or {}
        address = hit.get("workplace_address") or {}
        company = _text(employer.get("name"))
        is_public = _text(employer.get("organization_number")).startswith("2")
        if public_only and not is_public:
            continue
        description = (hit.get("description") or {}).get("text", "")
        application = hit.get("application_details") or {}
        details = {
            "description": _text(description)[:8000],
            "deadline": _date(hit.get("application_deadline")),
            "emp": _text((hit.get("employment_type") or {}).get("label")),
            "hours": _text((hit.get("working_hours_type") or {}).get("label")),
            "apply_url": _text(application.get("url")),
            "salary": _text(hit.get("salary_description")),
        }
        item = _job(
            hit.get("headline"), company,
            address.get("municipality") or address.get("region"),
            hit.get("publication_date"), hit.get("webpage_url") or application.get("url"),
            "Offentliga jobb" if public_only else "Arbetsförmedlingen",
            description, id=hit.get("id"), public=is_public, lan=address.get("region_code"),
            det=details,
        )
        if item:
            result.append(item)
    return result


def _jobad_links(query, settings):
    hours = int(settings.get("hours", 48))
    cutoff = datetime.now().astimezone() - timedelta(hours=hours)
    locations = settings.get("kommuner", [])
    queries = [f"{query} {name}".strip() for name in locations[:3]] if len(locations) in (1, 2, 3) else [query]
    output, seen = [], set()
    for q in dict.fromkeys(queries):
        for offset in (0, 100):
            params = {"offset": offset, "limit": 100, "sort": "pubdate-desc",
                      "published-after": cutoff.strftime("%Y-%m-%dT%H:%M:%S")}
            if q:
                params["q"] = q
            payload = _get("https://links.api.jobtechdev.se/joblinks", params, source="JobAd Links").json()
            hits = payload.get("hits") or payload.get("results") or payload.get("joblinks") or []
            if isinstance(hits, dict):
                hits = hits.get("hits") or hits.get("items") or []
            for item in hits if isinstance(hits, list) else []:
                data = item.get("_source", item) if isinstance(item, dict) else {}
                data = data.get("ad", data.get("job_ad", data)) if isinstance(data, dict) else {}
                url = _text(data.get("webpage_url") or data.get("original_url") or data.get("source_url") or data.get("url") or data.get("link"))
                parsed = urlparse(url)
                if parsed.scheme not in {"http", "https"} or not parsed.netloc or url in seen:
                    continue
                title = _text(data.get("headline") or data.get("title") or data.get("job_title"))
                address = data.get("workplace_address") or data.get("location") or {}
                place = address.get("municipality") or address.get("city") or address.get("region") if isinstance(address, dict) else _text(address)
                employer = data.get("employer") or data.get("company") or data.get("employer_name") or ""
                description = _text(data.get("description") or data.get("summary") or data.get("snippet"))
                published = data.get("publication_date") or data.get("published_at") or data.get("date_posted")
                job = _job(title, employer, place, published, url, "JobAd Links", description, date_only=True)
                if job:
                    seen.add(url)
                    output.append(job)
            total = payload.get("total", {})
            total = total.get("value") if isinstance(total, dict) else total
            if len(hits) < 100 or (isinstance(total, int) and offset + 100 >= total):
                break
    return output


def _parse_listing_date(text):
    text = _text(text)
    if not text:
        return ""
    low = text.casefold()
    now = datetime.now().astimezone()
    if "idag" in low or "today" in low:
        return now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    if "igår" in low or "yesterday" in low:
        return (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    relative = re.search(r"(\d+)\s+(minut|minuter|min|timme|timmar|tim|dag|dagar|dygn|vecka|veckor)", low)
    if relative:
        n, unit = int(relative.group(1)), relative.group(2)
        seconds = n * (60 if unit.startswith("min") else 3600 if unit.startswith("tim") else 86400 if unit in ("dag", "dagar", "dygn") else 604800)
        return (now - timedelta(seconds=seconds)).isoformat(timespec="seconds")
    months = {"jan":1,"januari":1,"feb":2,"februari":2,"mar":3,"mars":3,"apr":4,"april":4,"maj":5,"jun":6,"juni":6,"jul":7,"juli":7,"aug":8,"augusti":8,"sep":9,"september":9,"okt":10,"oktober":10,"nov":11,"november":11,"dec":12,"december":12}
    match = re.search(r"\b(\d{1,2})\s+(jan(?:uari)?|feb(?:ruari)?|mar(?:s)?|apr(?:il)?|maj|jun(?:i)?|jul(?:i)?|aug(?:usti)?|sep(?:tember)?|okt(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s+(20\d{2}))?\b", low)
    if match:
        month = months.get(match.group(2))
        year = int(match.group(3) or now.year)
        try:
            date = datetime(year, month, int(match.group(1)), tzinfo=now.tzinfo)
            if not match.group(3) and date > now + timedelta(days=45):
                date = date.replace(year=year - 1)
            return date.isoformat()
        except (TypeError, ValueError):
            return ""
    return _date(text)


def _jsonld_jobs(soup, source, base):
    output = []
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.string or script.get_text())
        except (ValueError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
                continue
            if not isinstance(item, dict):
                continue
            graph = item.get("@graph")
            if isinstance(graph, list):
                stack.extend(graph)
            kind = item.get("@type", [])
            kinds = [kind] if isinstance(kind, str) else kind if isinstance(kind, list) else []
            if not any(str(k).lower() == "jobposting" for k in kinds):
                continue
            location = item.get("jobLocation") or {}
            if isinstance(location, list):
                location = location[0] if location else {}
            address = location.get("address", {}) if isinstance(location, dict) else {}
            if isinstance(address, list):
                address = address[0] if address else {}
            place = ", ".join(filter(None, [_text(address.get("addressLocality")), _text(address.get("addressRegion"))]))
            employer = item.get("hiringOrganization") or {}
            description = BeautifulSoup(_text(item.get("description")), "html.parser").get_text(" ", strip=True)
            link = item.get("url") or item.get("directApply") or base
            link = urljoin(base, str(link))
            job = _job(item.get("title"), employer.get("name") if isinstance(employer, dict) else employer,
                       place, item.get("datePosted"), link, source, description,
                       det={"description": description[:8000], "deadline": _date(item.get("validThrough"))},
                       tags=_text(item.get("employmentType")))
            if job:
                output.append(job)
    return output


def _generic_listing(url, source):
    response = _get(url, source=source)
    soup = BeautifulSoup(response.text, "html.parser")
    jobs = _jsonld_jobs(soup, source, response.url)
    if jobs:
        return jobs
    seen = set()
    for anchor in soup.find_all("a", href=True):
        href = urljoin(response.url, anchor.get("href", "").strip())
        parsed = urlparse(href)
        path = parsed.path.casefold()
        title = _text(anchor.get_text(" ", strip=True))
        if (href in seen or parsed.scheme not in {"http", "https"} or not parsed.netloc
                or len(title) < 4 or len(title) > 150
                or not re.search(r"job|jobb|career|careers|position|vacan|tjänst|tjanst|jobad|recruit", path)
                or title.casefold() in {"lediga jobb", "alla jobb", "sök jobb", "ansök", "läs mer", "visa alla"}):
            continue
        context = anchor
        for _ in range(5):
            parent = context.parent
            if not parent or parent.name in {"body", "html"}:
                break
            links = [a for a in parent.find_all("a", href=True) if re.search(r"job|jobb|career|position|vacan|jobad", urlparse(urljoin(response.url, a["href"])).path, re.I)]
            context = parent
            if len({urljoin(response.url, a["href"]) for a in links}) > 1:
                break
        date = ""
        for node in [context, *context.find_all(["time", "span", "div"], limit=30)]:
            if node.name == "time":
                date = _parse_listing_date(node.get("datetime") or node.get_text(" ", strip=True))
            if not date:
                date = _parse_listing_date(node.get_text(" ", strip=True))
            if date:
                break
        company = source
        place = ""
        card_text = _text(context.get_text(" ", strip=True))
        job = _job(title, company, place, date, href, source, card_text[:240], date_only=bool(date and len(date) == 10))
        if job:
            seen.add(href)
            jobs.append(job)
    return jobs


def _ledigajobb(query):
    slug = quote(re.sub(r"\s+", "-", query.strip().lower()), safe="-")
    urls = [f"https://ledigajobb.se/pr/{slug}-jobb"] if query else ["https://ledigajobb.se/lediga-jobb"]
    output, seen = [], set()
    for base in urls:
        for page in range(1, 4):
            url = base if page == 1 else f"{base}/{page}"
            response = _get(url, source="Ledigajobb")
            soup = BeautifulSoup(response.text, "html.parser")
            found = 0
            for anchor in soup.find_all("a", href=True):
                href = urljoin(response.url, anchor["href"])
                if "/jobb/" not in urlparse(href).path or href in seen:
                    continue
                title = _text(anchor.get_text(" ", strip=True))
                if len(title) < 4 or len(title) > 160:
                    continue
                card = anchor
                for _ in range(6):
                    parent = card.parent
                    if not parent or parent.name in {"body", "html"}:
                        break
                    links = {urljoin(response.url, x["href"]) for x in parent.find_all("a", href=True) if "/jobb/" in x["href"]}
                    if len(links) > 1:
                        break
                    card = parent
                text = _text(card.get_text(" ", strip=True))
                date = _parse_listing_date(text)
                item = _job(title, "Ledigajobb", "", date, href, "Ledigajobb", text[:240],
                            date_only=bool(date and len(date) == 10))
                if item:
                    seen.add(href)
                    output.append(item)
                    found += 1
            if found < 5:
                break
    return output


def _offentligajobb():
    response = _get("https://www.offentligajobb.se/lediga-jobb/", source="Offentligajobb.se")
    soup = BeautifulSoup(response.text, "html.parser")
    output, seen = [], set()
    for anchor in soup.find_all("a", href=True):
        href = urljoin(response.url, anchor["href"])
        if "/jobad/" not in urlparse(href).path or href in seen:
            continue
        title = _text(anchor.get_text(" ", strip=True))
        if len(title) < 3 or len(title) > 160:
            continue
        card = anchor
        for _ in range(8):
            parent = card.parent
            if not parent or parent.name in {"body", "html"}:
                break
            job_links = {urljoin(response.url, x["href"]) for x in parent.find_all("a", href=True) if "/jobad/" in x["href"]}
            if len(job_links) > 1:
                break
            card = parent
        text = _text(card.get_text(" ", strip=True))
        company = next((_text(a.get_text(" ", strip=True)) for a in card.find_all("a", href=True)
                        if "/jobad/" not in a["href"] and len(_text(a.get_text(" ", strip=True))) > 2), "")
        dates = re.findall(r"\b20\d{2}-\d{2}-\d{2}\b", text)
        place = ""
        m = re.search(r"_([^_/]+?)(?:-sverige)?_\w{8}-", urlparse(href).path)
        if m:
            place = m.group(1).replace("-", " ").title()
        item = _job(title, company, place, dates[0] if dates else "", href, "Offentligajobb.se", text[:240],
                    public=True, date_only=True, det={"deadline": dates[1] if len(dates) > 1 else ""})
        if item:
            seen.add(href)
            output.append(item)
    return output


def _jooble(query, key, settings):
    if not key:
        raise RuntimeError(SOURCE_NOTICES["Jooble"])
    output = []
    locations = settings.get("kommuner") or ["Sverige"]
    for loc in locations[:3]:
        payload = {"keywords": query, "location": loc, "page": "1"}
        data = requests.post(f"https://jooble.org/api/{key}", json=payload, timeout=TIMEOUT).json()
        for hit in data.get("jobs", []):
            description = BeautifulSoup(_text(hit.get("snippet")), "html.parser").get_text(" ", strip=True)
            item = _job(hit.get("title"), hit.get("company"), hit.get("location"), hit.get("updated"),
                        hit.get("link"), "Jooble", description)
            if item:
                output.append(item)
    return output


def _remote_jobs(query):
    output = []
    # Each endpoint is an open public feed. A failed provider does not discard
    # results already obtained from the other feeds.
    providers = []
    try:
        data = _get("https://remoteok.com/api", source="RemoteOK").json()
        providers.extend((x.get("position"), x.get("company"), x.get("location"), x.get("date"), x.get("url") or x.get("apply_url"), x.get("description"), "RemoteOK")
                         for x in data if isinstance(x, dict) and x.get("position"))
    except Exception:
        pass
    try:
        for page in (1, 2):
            data = _get("https://www.arbeitnow.com/api/job-board-api", {"page": page}, source="Arbeitnow").json()
            providers.extend((x.get("title"), x.get("company_name"), x.get("location"), x.get("created_at"), x.get("url"), x.get("description"), "Arbeitnow")
                             for x in data.get("data", []) if x.get("remote"))
    except Exception:
        pass
    try:
        data = _get("https://jobicy.com/api/v2/remote-jobs", {"count": 50}, source="Jobicy").json()
        providers.extend((x.get("jobTitle"), x.get("companyName"), x.get("jobGeo"), x.get("pubDate"), x.get("url"), x.get("jobDescription") or x.get("jobExcerpt"), "Jobicy")
                         for x in data.get("jobs", []))
    except Exception:
        pass
    try:
        xml = _get("https://weworkremotely.com/remote-jobs.rss", source="We Work Remotely").text
        root = ET.fromstring(xml)
        for node in root.iter("item"):
            fields = {child.tag.split("}")[-1]: (child.text or "").strip() for child in node}
            company, _, title = fields.get("title", "").partition(": ")
            providers.append((title or company, company if title else "", fields.get("region"), fields.get("pubDate"),
                              fields.get("link"), fields.get("description"), "We Work Remotely"))
    except Exception:
        pass
    for title, company, place, date, url, desc, credit in providers:
        searchable_place = (place or "").casefold()
        if searchable_place and not re.search(r"worldwide|anywhere|global|europe|emea|\beu\b|sweden|sverige|nordic|scandinavia|remote", searchable_place):
            continue
        if query and query.casefold() not in (str(title) + " " + str(desc)).casefold():
            # allow broad relevance but avoid irrelevant global listings
            if not any(word in (str(title) + " " + str(desc)).casefold() for word in query.casefold().split() if len(word) > 3):
                continue
        desc_text = BeautifulSoup(_text(desc), "html.parser").get_text(" ", strip=True)
        item = _job(title, company, place or "Worldwide", date, url, "Distansjobb", desc_text,
                    tags="remote", det={"description": desc_text[:8000], "source_credit": credit})
        if item:
            output.append(item)
    return output


def _custom_pages(settings):
    output, errors = [], []
    for config in settings.get("custom", []):
        if not isinstance(config, dict):
            continue
        name, url = _text(config.get("name")), _text(config.get("url"))
        if not name or urlparse(url).scheme not in {"http", "https"}:
            continue
        try:
            parsed = urlparse(url)
            if "jobs.lever.co" in parsed.netloc:
                slug = parsed.path.strip("/").split("/")[0]
                data = _get(f"https://api.lever.co/v0/postings/{slug}", {"mode":"json"}, source=name).json()
                for hit in data:
                    cats = hit.get("categories") or {}
                    item = _job(hit.get("text"), name, cats.get("location") or _text(cats.get("allLocations")),
                                hit.get("createdAt"), hit.get("hostedUrl") or hit.get("applyUrl"), "Egna sidor",
                                hit.get("descriptionPlain"), det={"description": hit.get("descriptionPlain", "")})
                    if item: output.append(item)
                continue
            if "boards.greenhouse.io" in parsed.netloc:
                slug = parsed.path.strip("/").split("/")[0]
                data = _get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", {"content":"true"}, source=name).json()
                for hit in data.get("jobs", []):
                    item = _job(hit.get("title"), name, (hit.get("location") or {}).get("name"), hit.get("updated_at"),
                                hit.get("absolute_url"), "Egna sidor", hit.get("content"))
                    if item: output.append(item)
                continue
            if "api.ashbyhq.com" in parsed.netloc or "ashbyhq.com" in parsed.netloc:
                slug = parsed.path.strip("/").split("/")[0]
                data = _get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", source=name).json()
                for hit in data.get("jobs", []):
                    item = _job(hit.get("title"), name, hit.get("location"), hit.get("publishedAt"),
                                hit.get("jobUrl"), "Egna sidor", hit.get("descriptionPlain") or hit.get("descriptionHtml"))
                    if item: output.append(item)
                continue
            # RSS, JSON-LD and normal public HTML job pages.
            response = _get(url, source=name)
            if "xml" in response.headers.get("content-type", "").lower() or response.text.lstrip().startswith(("<?xml", "<rss", "<feed")):
                root = ET.fromstring(response.text)
                for node in root.iter():
                    if node.tag.split("}")[-1].lower() not in {"item", "entry"}:
                        continue
                    fields = {child.tag.split("}")[-1].lower(): (child.text or "").strip() for child in node}
                    link = fields.get("link", "")
                    if not link:
                        link_node = next((child for child in node if child.tag.split("}")[-1].lower() == "link"), None)
                        link = link_node.get("href", "") if link_node is not None else ""
                    item = _job(fields.get("title"), name, "", fields.get("pubdate") or fields.get("published"),
                                urljoin(url, link), "Egna sidor", BeautifulSoup(fields.get("description", ""), "html.parser").get_text(" ", strip=True))
                    if item: output.append(item)
            else:
                soup = BeautifulSoup(response.text, "html.parser")
                output.extend(_jsonld_jobs(soup, "Egna sidor", response.url))
        except Exception as exc:
            errors.append(f"{name}: {str(exc)[:120]}")
    if not output and errors:
        raise RuntimeError("; ".join(errors[:3]))
    return output


def search_source(source, query, settings):
    """Fetch one source group for one job-title query."""
    key = (source, query.casefold(), tuple(sorted(settings.get("kommuner", []))), int(settings.get("hours",48)))
    def load():
        if source == "Arbetsförmedlingen":
            return _jobtech(query, settings, False)
        if source == "JobAd Links":
            return _jobad_links(query, settings)
        if source == "Offentliga jobb":
            return _jobtech(query, settings, True)
        if source == "Offentligajobb.se":
            return _offentligajobb()
        if source == "Ledigajobb":
            return _ledigajobb(query)
        if source in BUILTIN_SITES:
            return _generic_listing(BUILTIN_SITES[source], source)
        if source == "Distansjobb":
            return _remote_jobs(query)
        if source == "Egna sidor":
            return _custom_pages(settings)
        if source == "Jooble":
            return _jooble(query, settings.get("jooble_key", ""), settings)
        raise RuntimeError(SOURCE_NOTICES.get(source, "Den här källan är inte tillgänglig i mobilversionen ännu."))
    ttl = 3600 if source == "Distansjobb" else TTL
    return _cached(key, load, ttl)
