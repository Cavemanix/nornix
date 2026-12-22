import os
import tempfile
import unittest
from unittest.mock import patch

from nornix_mobile import diagnostics


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_dir = diagnostics._APP_DATA_DIR
        diagnostics.configure_app_data_dir(self.temp_dir.name)
        diagnostics.set_startup_stage("Test: appen läser inställningar")

    def tearDown(self):
        diagnostics._APP_DATA_DIR = self.old_dir
        self.temp_dir.cleanup()

    def test_report_contains_version_stage_and_traceback(self):
        with patch.object(diagnostics, "_android_device_info", return_value="Modell: Testtelefon"):
            report = diagnostics._render_report(
                "RuntimeError: testfel\\nTraceback: test.py, line 10",
                app_version="0.4.3",
            )
        self.assertIn("NORNIX – FELRAPPORT", report)
        self.assertIn("Appversion: 0.4.3", report)
        self.assertIn("Modell: Testtelefon", report)
        self.assertIn("Test: appen läser inställningar", report)
        self.assertIn("RuntimeError: testfel", report)
        self.assertIn("Den innehåller inte sparade jobb", report)

    def test_write_crash_report_saves_internal_copy_and_returns_download_path(self):
        with patch.object(diagnostics, "_publish_to_downloads",
                          return_value="Hämtade filer/Nornix/Nornix_crash_report_test.txt"):
            path = diagnostics.write_crash_report("ValueError: trasig uppstart", "0.4.3")
        self.assertEqual(path, "Hämtade filer/Nornix/Nornix_crash_report_test.txt")
        report_path = os.path.join(self.temp_dir.name, "Nornix_crash_report.txt")
        self.assertTrue(os.path.isfile(report_path))
        with open(report_path, encoding="utf-8") as handle:
            report = handle.read()
        self.assertIn("ValueError: trasig uppstart", report)
        self.assertIn("Appversion: 0.4.3", report)

    def test_previous_unclean_session_is_exported_with_last_stage(self):
        old_diag_dir = diagnostics._DIAGNOSTICS_DIR
        try:
            diagnostics._DIAGNOSTICS_DIR = self.temp_dir.name
            with open(os.path.join(self.temp_dir.name, "Nornix_session_state.txt"), "w", encoding="utf-8") as handle:
                handle.write("RUNNING")
            with open(os.path.join(self.temp_dir.name, "Nornix_startup_trace.txt"), "w", encoding="utf-8") as handle:
                handle.write("NornixApp.build() startar\\nBygger söksidan")
            with open(os.path.join(self.temp_dir.name, "Nornix_fatal_trace.txt"), "w", encoding="utf-8") as handle:
                handle.write("Fatal Python error: segmentation fault")
            published = []
            with patch.object(diagnostics, "_publish_to_downloads",
                              side_effect=lambda report: published.append(report) or "Downloads/Nornix/report.txt"):
                diagnostics._export_previous_unclean_session()
            self.assertEqual(len(published), 1)
            self.assertIn("avslutades utan", published[0])
            self.assertIn("NornixApp.build() startar", published[0])
            self.assertIn("segmentation fault", published[0])
        finally:
            diagnostics._DIAGNOSTICS_DIR = old_diag_dir

    def test_failed_public_export_does_not_raise(self):
        with patch.object(diagnostics, "_publish_to_downloads",
                          side_effect=OSError("storage unavailable")):
            path = diagnostics.write_crash_report("RuntimeError: test", "0.4.3")
        self.assertEqual(path, "")
        report_path = os.path.join(self.temp_dir.name, "Nornix_crash_report.txt")
        with open(report_path, encoding="utf-8") as handle:
            report = handle.read()
        self.assertIn("Export till Hämtade filer misslyckades", report)


if __name__ == "__main__":
    unittest.main()
