import unittest
from datetime import date

from nornix_mobile.filtering import (
    DEADLINE_OPTIONS,
    EMPLOYMENT_OPTIONS,
    FILTER_DEFAULTS,
    HOURS_OPTIONS,
    MATCH_OPTIONS,
    SORT_OPTIONS,
    WORKPLACE_OPTIONS,
    deadline_days,
    employment_kind,
    filter_and_sort_jobs,
    hours_kind,
    normalize_filter_settings,
)


TODAY = date(2026, 12, 22)


def job(
    title="Administratör",
    *,
    place="Uppsala",
    url="https://example.se/job/1",
    source="Arbetsförmedlingen",
    public=False,
    new=False,
    fav=False,
    mode="",
    date_value="2026-12-21",
    deadline="2026-12-25",
    emp="",
    duration="",
    hours="",
    scope=None,
    match=80,
    excluded=None,
):
    return {
        "title": title,
        "company": "Exempel AB",
        "place": place,
        "snippet": "Administrativ tjänst",
        "url": url,
        "source": source,
        "public": public,
        "new": new,
        "fav": fav,
        "wm": mode,
        "date": date_value,
        "det": {"deadline": deadline, "emp": emp, "duration": duration,
                "hours": hours, "scope": scope},
        "match": {"pct": match, "excl": excluded or []},
    }


class FilterSettingsTests(unittest.TestCase):
    def test_defaults_match_desktop_filter_choices(self):
        filters = normalize_filter_settings({})
        self.assertEqual(filters["dead"], DEADLINE_OPTIONS[0])
        self.assertEqual(filters["emp"], EMPLOYMENT_OPTIONS[0])
        self.assertEqual(filters["hrs"], HOURS_OPTIONS[0])
        self.assertEqual(filters["mt"], MATCH_OPTIONS[0])
        self.assertEqual(filters["wm"], WORKPLACE_OPTIONS[0])
        self.assertEqual(filters["source"], "Alla källor")
        self.assertFalse(filters["new"])
        self.assertFalse(filters["favorites"])

    def test_invalid_values_fall_back_but_unknown_keys_survive(self):
        filters = normalize_filter_settings({
            "dead": "Fel värde",
            "emp": "Ogiltig",
            "source": "Nope",
            "new": "false",
            "future_filter": "keep",
        }, source_names=())
        self.assertEqual(filters["dead"], FILTER_DEFAULTS["dead"])
        self.assertEqual(filters["emp"], FILTER_DEFAULTS["emp"])
        self.assertEqual(filters["source"], "Alla källor")
        self.assertTrue(filters["new"])
        self.assertEqual(filters["future_filter"], "keep")


class ClassificationTests(unittest.TestCase):
    def test_employment_kind_matches_desktop_rules(self):
        self.assertEqual(employment_kind(job(emp="Vikariat")), "Vikariat")
        self.assertEqual(employment_kind(job(title="Sommarjobb")), "Sommar")
        self.assertEqual(employment_kind(job(emp="Behovsanställning")), "Behov")
        self.assertEqual(employment_kind(job(duration="Tillsvidare")), "Tillsvidare")
        self.assertEqual(employment_kind(job(duration="Visstidsanställning")), "Tidsbegränsad")
        self.assertIsNone(employment_kind(job()))

    def test_hours_kind_uses_label_or_scope(self):
        self.assertEqual(hours_kind(job(hours="Heltid")), "Heltid")
        self.assertEqual(hours_kind(job(hours="Deltid")), "Deltid")
        self.assertEqual(hours_kind(job(scope=[50, 100])), "Heltid")
        self.assertEqual(hours_kind(job(scope=[25, 75])), "Deltid")
        self.assertIsNone(hours_kind(job()))

    def test_deadline_days_uses_local_calendar_date(self):
        self.assertEqual(deadline_days(job(deadline="2026-12-25"), TODAY), 3)
        self.assertEqual(deadline_days(job(deadline="2026-12-21"), TODAY), -1)
        self.assertIsNone(deadline_days(job(deadline=""), TODAY))


class ResultFilteringTests(unittest.TestCase):
    def setUp(self):
        self.jobs = [
            job(url="https://example.se/1", new=True, fav=True, public=True,
                mode="Distans", emp="Tillsvidareanställning", duration="Tillsvidare",
                hours="Heltid", match=85, deadline="2026-12-24"),
            job(url="https://example.se/2", source="Randstad", title="HR-koordinator",
                emp="Vikariat", hours="Deltid", mode="Hybrid", match=45,
                deadline="2026-12-27"),
            job(url="https://example.se/3", title="Rekryterare", new=True,
                duration="Visstidsanställning", match=65,
                deadline="2026-12-30"),
            job(url="https://example.se/4", title="Analytiker", new=False,
                public=False, date_value="2026-12-20", deadline="", match=20),
        ]

    def run_filter(self, **kwargs):
        filters = dict(FILTER_DEFAULTS)
        filters.update(kwargs.pop("filters", {}))
        return filter_and_sort_jobs(
            self.jobs, filters, today=TODAY, **kwargs
        )

    def test_only_new_public_and_favourites_filters(self):
        results, _ = self.run_filter(filters={"new": True})
        self.assertEqual([x["url"] for x in results], ["https://example.se/1", "https://example.se/3"])
        results, _ = self.run_filter(filters={"source": "🏛 Offentliga"})
        self.assertEqual([x["url"] for x in results], ["https://example.se/1"])
        results, _ = self.run_filter(filters={"favorites": True})
        self.assertEqual([x["url"] for x in results], ["https://example.se/1"])

    def test_source_and_query_filters(self):
        results, _ = self.run_filter(filters={"source": "Randstad"})
        self.assertEqual([x["url"] for x in results], ["https://example.se/2"])
        results, _ = self.run_filter(query="HR-koordinator")
        self.assertEqual([x["url"] for x in results], ["https://example.se/2"])

    def test_deadline_filters_and_unknown_count(self):
        results, info = self.run_filter(filters={"dead": "Går ut inom 3 dagar"})
        self.assertEqual([x["url"] for x in results], ["https://example.se/1"])
        self.assertGreaterEqual(info["missing_details"], 1)
        results, _ = self.run_filter(filters={"dead": "Har sista ansökningsdag"})
        self.assertEqual({x["url"] for x in results}, {"https://example.se/1", "https://example.se/2", "https://example.se/3"})

    def test_employment_filters_and_without_temp_cover(self):
        results, _ = self.run_filter(filters={"emp": "Bara tillsvidare"})
        self.assertEqual([x["url"] for x in results], ["https://example.se/1"])
        results, _ = self.run_filter(filters={"emp": "Bara tidsbegränsat"})
        self.assertEqual([x["url"] for x in results], ["https://example.se/3"])
        results, _ = self.run_filter(filters={"emp": "Bara vikariat"})
        self.assertEqual([x["url"] for x in results], ["https://example.se/2"])
        results, _ = self.run_filter(filters={"emp": "Utan vikariat"})
        self.assertEqual({x["url"] for x in results}, {
            "https://example.se/1", "https://example.se/3", "https://example.se/4"
        })

    def test_hours_and_workplace_filters(self):
        results, _ = self.run_filter(filters={"hrs": "Bara heltid"})
        self.assertEqual([x["url"] for x in results], ["https://example.se/1"])
        results, _ = self.run_filter(filters={"hrs": "Bara deltid"})
        self.assertEqual([x["url"] for x in results], ["https://example.se/2"])
        results, _ = self.run_filter(filters={"wm": "Distans eller hybrid"})
        self.assertEqual({x["url"] for x in results}, {"https://example.se/1", "https://example.se/2"})

    def test_match_threshold_and_excluded_terms(self):
        results, _ = self.run_filter(filters={"mt": "Match ≥ 70 %"})
        self.assertEqual([x["url"] for x in results], ["https://example.se/1"])
        results, _ = filter_and_sort_jobs(self.jobs, {}, hide_excluded=True, today=TODAY)
        self.assertEqual(len(results), 4)
        self.jobs[0]["match"]["excl"] = ["natt"]
        results, info = filter_and_sort_jobs(self.jobs, {}, hide_excluded=True, today=TODAY)
        self.assertEqual(len(results), 3)
        self.assertEqual(info["excluded_terms"], 1)

    def test_sorting_deadlines_expired_and_unknown_last(self):
        jobs = [
            job(url="https://example.se/late", deadline="2026-12-23"),
            job(url="https://example.se/expired", deadline="2026-12-20"),
            job(url="https://example.se/unknown", deadline=""),
        ]
        results, _ = filter_and_sort_jobs(jobs, {}, sort_by="Sista ansökningsdag", today=TODAY)
        self.assertEqual([x["url"] for x in results], [
            "https://example.se/late", "https://example.se/expired", "https://example.se/unknown"
        ])

    def test_sorting_by_place_and_unknown_sort_fallback(self):
        jobs = [job(url="https://example.se/z", title="Z", place="Uppsala"),
                job(url="https://example.se/a", title="A", place="Eskilstuna")]
        results, _ = filter_and_sort_jobs(jobs, {}, sort_by="Plats", today=TODAY)
        self.assertEqual([x["url"] for x in results], ["https://example.se/a", "https://example.se/z"])


if __name__ == "__main__":
    unittest.main()
