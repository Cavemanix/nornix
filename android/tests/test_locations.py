import unittest

from nornix_mobile.locations import (
    COUNTIES, COUNTY_NAMES, ALL_MUNICIPALITIES,
    selected_region_codes, matches_selected_location,
)


class LocationTests(unittest.TestCase):
    def test_desktop_geography_is_complete(self):
        self.assertEqual(len(COUNTY_NAMES), 21)
        self.assertEqual(len(ALL_MUNICIPALITIES), 290)

    def test_one_municipality_does_not_expand_to_whole_county(self):
        self.assertEqual(selected_region_codes(["Strängnäs"]), ["04"])
        self.assertTrue(matches_selected_location({"place": "Strängnäs", "lan": "04"}, ["Strängnäs"]))
        self.assertFalse(matches_selected_location({"place": "Eskilstuna", "lan": "04"}, ["Strängnäs"]))

    def test_full_county_uses_region_code(self):
        municipalities = COUNTIES["Uppsala län"][1].split(",")
        self.assertEqual(selected_region_codes(municipalities), ["03"])
        self.assertTrue(matches_selected_location({"place": "Okänd ort", "lan": "03"}, municipalities))

    def test_no_location_selection_means_all_sweden(self):
        self.assertTrue(matches_selected_location({"place": "Kiruna"}, []))


if __name__ == "__main__":
    unittest.main()
