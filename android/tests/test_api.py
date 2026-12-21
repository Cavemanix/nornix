import unittest

from nornix_mobile.api import display_title, normalize_job, parse_search_queries


class NormalizeJobTests(unittest.TestCase):
    def test_normalizes_jobtech_hit(self):
        hit = {
            "id": "job-123",
            "headline": "administratör",
            "employer": {"name": "Exempelkommun"},
            "workplace_address": {"municipality": "Strängnäs"},
            "publication_date": "2026-12-20T08:30:00Z",
            "webpage_url": "https://example.com/jobs/123",
            "description": {"text": "En administrativ tjänst."},
        }

        job = normalize_job(hit)

        self.assertIsNotNone(job)
        self.assertEqual(job["title"], "Administratör")
        self.assertEqual(job["company"], "Exempelkommun")
        self.assertEqual(job["place"], "Strängnäs")
        self.assertEqual(job["published"], "2026-12-20")
        self.assertEqual(job["url"], "https://example.com/jobs/123")
        self.assertEqual(job["source"], "Arbetsförmedlingen")

    def test_ignores_entries_without_a_title(self):
        self.assertIsNone(normalize_job({"id": "missing-title"}))

    def test_title_formatting_only_changes_first_letter(self):
        self.assertEqual(display_title("  iT-SUPPORT  "), "IT-SUPPORT")

    def test_parses_multiple_unique_search_titles(self):
        self.assertEqual(
            parse_search_queries("Administratör, HR-koordinator\\nRekryterare; Administratör"),
            ["Administratör", "HR-koordinator", "Rekryterare"],
        )

    def test_empty_search_field_means_broad_search(self):
        self.assertEqual(parse_search_queries("  \\n ; , "), [])


if __name__ == "__main__":
    unittest.main()
