import unittest

from nornix_mobile.models import (
    TRACKING_STAGES,
    create_tracker_entry,
    normalize_job_record,
    normalize_tracker_entry,
)


class JobModelTests(unittest.TestCase):
    def test_normalizes_to_desktop_job_schema(self):
        job = normalize_job_record({
            "title": "administratör",
            "company": "Exempelkommun",
            "place": "Strängnäs",
            "published": "2026-12-20",
            "url": "https://example.com/job/1",
            "source": "Arbetsförmedlingen",
        })
        self.assertEqual(job["title"], "Administratör")
        self.assertEqual(job["date"], "2026-12-20")
        self.assertEqual(job["published"], "2026-12-20")
        self.assertIn("det", job)
        self.assertIn("public", job)
        self.assertIn("tags", job)

    def test_rejects_invalid_titles_and_urls(self):
        self.assertIsNone(normalize_job_record({"title": ""}))
        job = normalize_job_record({"title": "Utvecklare", "url": "javascript:alert(1)"})
        self.assertEqual(job["url"], "")

    def test_creates_desktop_compatible_tracker_entry(self):
        entry = create_tracker_entry({
            "title": "Administratör",
            "company": "Exempelkommun",
            "url": "https://example.com/job/1",
            "source": "Arbetsförmedlingen",
        }, today="2026-12-21")
        self.assertEqual(entry["status"], "Intressant")
        self.assertEqual(entry["added"], "2026-12-21")
        self.assertEqual(entry["log"], [["2026-12-21", "Intressant"]])
        self.assertTrue(set(("id", "url", "deadline", "notes", "contact", "log")).issubset(entry))

    def test_rejects_unknown_tracker_status(self):
        entry = create_tracker_entry({"title": "Test"}, status="Unknown", today="2026-12-21")
        self.assertEqual(entry["status"], TRACKING_STAGES[0])

    def test_normalizes_legacy_tracker_entries(self):
        entry = normalize_tracker_entry({
            "title": "Rekryterare",
            "status": "Invalid",
            "log": [["2026-12-20", "Intressant"], "bad"],
        })
        self.assertEqual(entry["status"], "Intressant")
        self.assertEqual(entry["log"], [["2026-12-20", "Intressant"]])


if __name__ == "__main__":
    unittest.main()
