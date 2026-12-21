import json
import os
import tempfile
import unittest

from nornix_mobile.settings import (
    DEFAULT_ENABLED_SOURCES,
    SOURCE_NAMES,
    default_settings,
    load_settings,
    normalize_settings,
    save_settings,
    selected_sources,
)


class SettingsTests(unittest.TestCase):
    def test_defaults_match_desktop_source_selection(self):
        settings = default_settings()
        self.assertEqual(selected_sources(settings), [
            "Arbetsförmedlingen",
            "JobAd Links",
            "Offentliga jobb",
            "Ledigajobb",
            "Randstad",
        ])
        self.assertEqual(len(SOURCE_NAMES), 16)
        self.assertEqual(DEFAULT_ENABLED_SOURCES, set(selected_sources(settings)))

    def test_normalizes_and_preserves_unknown_settings(self):
        settings = normalize_settings({
            "lang": "en",
            "appearance_mode": "light",
            "hours": "168",
            "sources2": {"Randstad": False, "Custom future source": True},
            "titles": {"Administratör": True, "": True},
            "filters": {"wm": "Distans"},
            "future_setting": {"enabled": True},
        })
        self.assertEqual(settings["lang"], "en")
        self.assertEqual(settings["appearance_mode"], "light")
        self.assertEqual(settings["hours"], "168")
        self.assertFalse(settings["sources2"]["Randstad"])
        self.assertTrue(settings["sources2"]["Custom future source"])
        self.assertNotIn("", settings["titles"])
        self.assertEqual(settings["filters"]["wm"], "Distans")
        self.assertEqual(settings["future_setting"], {"enabled": True})

    def test_accepts_profile_source_key_alias(self):
        settings = normalize_settings({"sources": {"JobAd Links": False}})
        self.assertFalse(settings["sources2"]["JobAd Links"])

    def test_invalid_values_fall_back_to_safe_defaults(self):
        settings = normalize_settings({
            "lang": "fr",
            "appearance_mode": "neon",
            "hours": "999",
            "kommuner": "Strängnäs",
            "profiles": [],
        })
        self.assertEqual(settings["lang"], "sv")
        self.assertEqual(settings["appearance_mode"], "dark")
        self.assertEqual(settings["hours"], "48")
        self.assertEqual(settings["kommuner"], [])
        self.assertEqual(settings["profiles"], {})

    def test_save_and_load_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "settings.json")
            saved = save_settings(path, {"lang": "en", "titles": {"Analyst": True}})
            loaded = load_settings(path)
            self.assertEqual(loaded, saved)
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["lang"], "en")


if __name__ == "__main__":
    unittest.main()
