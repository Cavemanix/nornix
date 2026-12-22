import unittest
from unittest.mock import patch

from nornix_mobile.sources import (
    _job, _date, _parse_listing_date, _jsonld_jobs,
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

    def test_restricted_sources_are_explicitly_disabled(self):
        self.assertIn("skriftligt godkännande", SOURCE_NOTICES["Jobbsafari"])
        self.assertIn("villkor", SOURCE_NOTICES["LinkedIn"])
        with self.assertRaises(RuntimeError):
            search_source("Jobbsafari", "administratör", {})


if __name__ == "__main__":
    unittest.main()
