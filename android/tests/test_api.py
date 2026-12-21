import unittest

from nornix_mobile.api import display_title, normalize_job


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


if __name__ == "__main__":
    unittest.main()
