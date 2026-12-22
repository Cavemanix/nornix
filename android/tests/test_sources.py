import unittest
from unittest.mock import patch

from nornix_mobile.sources import (
    _job, _date, _parse_listing_date, _jsonld_jobs, _jobtech, _jobad_links, _CACHE,
    SOURCE_NOTICES, search_source,
)


class SourceTests(unittest.TestCase):
    def test_job_record_keeps_desktop_fields_and_validates_url(self):
        item = _job("administratör", "Exempel AB", "Strängnäs", "2026-12-20",
                    "https://example.se/jobs/1?utm_source=x", "Randstad", "Administrativt arbete")
        self.assertEqual(item["title"], "Administratör")
        self.assertEqual(item["company"], "Exempel AB")
        self.assertTrue(item["date_only"])
        self.assertEqual(item["source"], "Randstad")
        self.assertEqual(item["det"]["description"], "Administrativt arbete")
        bad = _job("Administratör", url="javascript:alert(1)", source="X")
        self.assertEqual(bad["url"], "")

    def test_date_only_is_preserved(self):
        self.assertEqual(_date("2026-12-20"), "2026-12-20")
        item = _job("Test", published="2026-12-20", source="X")
        self.assertTrue(item["date_only"])

    def test_relative_listing_dates(self):
        self.assertTrue(_parse_listing_date("Idag"))
        self.assertTrue(_parse_listing_date("Igår"))
        self.assertTrue(_parse_listing_date("för 3 dagar sedan"))

    def test_jsonld_jobposting(self):
        html = '''
        <script type="application/ld+json">
        {"@context":"https://schema.org","@type":"JobPosting",
         "title":"HR-koordinator","datePosted":"2026-12-20",
         "hiringOrganization":{"name":"Exempel kommun"},
         "jobLocation":{"address":{"addressLocality":"Strängnäs","addressRegion":"Södermanlands län"}},
         "description":"<p>Administrativa arbetsuppgifter</p>",
         "url":"https://example.se/jobs/2"}
        </script>'''
        from bs4 import BeautifulSoup
        jobs = _jsonld_jobs(BeautifulSoup(html, "html.parser"), "Egna sidor", "https://example.se")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["company"], "Exempel kommun")
        self.assertIn("Administrativa arbetsuppgifter", jobs[0]["det"]["description"])


    def test_jobtech_paginates_and_reuses_results_for_public_filter(self):
        _CACHE.clear()
        calls = []
        def fake_get(url, params=None, source=""):
            calls.append(dict(params or {}))
            offset = int((params or {}).get("offset", 0))
            hits = []
            if offset == 0:
                hits = [
                    {"id": "a", "headline": "Administratör", "employer": {"name": "Privat AB", "organization_number": "556000"},
                     "workplace_address": {"municipality": "Strängnäs", "region_code": "04"},
                     "publication_date": "2026-12-20T10:00:00Z", "webpage_url": "https://example.se/a"},
                    {"id": "b", "headline": "HR-koordinator", "employer": {"name": "Kommun", "organization_number": "212000"},
                     "workplace_address": {"municipality": "Strängnäs", "region_code": "04"},
                     "publication_date": "2026-12-20T10:00:00Z", "webpage_url": "https://example.se/b",
                     "employment_type": {"label": "Vanlig anställning"},
                     "working_hours_type": {"label": "Heltid"},
                     "duration": {"label": "Tillsvidare"},
                     "scope_of_work": {"min": 100, "max": 100}},
                ]
            elif offset == 100:
                hits = [
                    {"id": "c", "headline": "Handläggare", "employer": {"name": "Region", "organization_number": "232000"},
                     "workplace_address": {"municipality": "Eskilstuna", "region_code": "04"},
                     "publication_date": "2026-12-20T10:00:00Z", "webpage_url": "https://example.se/c"}
                ]
            class Response:
                def json(self):
                    return {"total": {"value": 250}, "hits": hits}
            return Response()
        with patch("nornix_mobile.sources._get", side_effect=fake_get):
            all_jobs = _jobtech("admin", {})
            public_jobs = _jobtech("admin", {}, public_only=True)
        self.assertEqual(len(all_jobs), 3)
        self.assertEqual(len(public_jobs), 2)
        self.assertTrue(all(job["source"] == "Offentliga jobb" for job in public_jobs))
        kommun = next(job for job in all_jobs if job["id"] == "b")
        self.assertEqual(kommun["det"]["duration"], "Tillsvidare")
        self.assertEqual(kommun["det"]["scope"], (100, 100))
        self.assertEqual(kommun["det"]["hours"], "Heltid")
        self.assertEqual([x.get("offset", 0) for x in calls], [0, 100, 200])

    def test_jobad_links_uses_source_links_fallback(self):
        _CACHE.clear()
        payload = {
            "total": {"value": 1},
            "hits": [{
                "headline": "Administratör",
                "employer": {"name": "Exempel AB"},
                "workplace_address": {"municipality": "Strängnäs"},
                "source_links": [{"label": "Employer", "url": "https://example.se/careers/1"}],
                "publication_date": "2026-12-20",
            }]
        }
        class Response:
            def json(self):
                return payload
        with patch("nornix_mobile.sources._get", return_value=Response()):
            jobs = _jobad_links("Administratör", {})
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["url"], "https://example.se/careers/1")
        self.assertEqual(jobs[0]["source"], "JobAd Links")

    def test_restricted_sources_are_explicitly_disabled(self):
        self.assertIn("skriftligt godkännande", SOURCE_NOTICES["Jobbsafari"])
        self.assertIn("villkor", SOURCE_NOTICES["LinkedIn"])
        with self.assertRaises(RuntimeError):
            search_source("Jobbsafari", "administratör", {})


if __name__ == "__main__":
    unittest.main()
