import importlib
import os
import plistlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml


REPO_ROOT = Path(__file__).resolve().parent.parent


class TestMacOSPackaging(unittest.TestCase):
    """Valida la configuración, metadatos TCC, fin de línea LF y workflow CI para macOS."""

    def test_transcriptor_data_dir_override_in_config(self):
        import src.config as cfg_mod

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp).resolve()
            with mock.patch.dict(os.environ, {"TRANSCRIPTOR_DATA_DIR": str(target)}):
                reloaded = importlib.reload(cfg_mod)
                self.assertEqual(reloaded.config.db_path, target / "transcriptor.db")
                self.assertEqual(reloaded.config.audio_dir, target / "audio")
                self.assertEqual(reloaded.config.transcripts_dir, target / "transcripts")
                self.assertEqual(reloaded.config.minutes_dir, target / "minutes")
                self.assertTrue(reloaded.config.audio_dir.exists())

        # Restaurar estado estándar (Windows sin TRANSCRIPTOR_DATA_DIR)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TRANSCRIPTOR_DATA_DIR", None)
            restored = importlib.reload(cfg_mod)
            self.assertEqual(restored.config.audio_dir, REPO_ROOT / "data" / "audio")

    def test_info_plist_is_valid_and_has_tcc_keys(self):
        plist_path = REPO_ROOT / "macos" / "bundle" / "Info.plist"
        self.assertTrue(plist_path.exists())
        data = plistlib.loads(plist_path.read_bytes())

        self.assertEqual(data.get("CFBundleExecutable"), "Transcriptor")
        self.assertEqual(data.get("CFBundlePackageType"), "APPL")
        self.assertEqual(data.get("LSMinimumSystemVersion"), "14.2")
        self.assertTrue(data.get("NSMicrophoneUsageDescription"))
        self.assertTrue(data.get("NSAudioCaptureUsageDescription"))

    def test_github_workflow_yaml_is_valid(self):
        wf_path = REPO_ROOT / ".github" / "workflows" / "build-macos.yml"
        self.assertTrue(wf_path.exists())
        wf = yaml.safe_load(wf_path.read_text(encoding="utf-8"))

        jobs = wf.get("jobs", {})
        self.assertIn("verify-macos", jobs)
        self.assertIn("package-macos", jobs)
        self.assertEqual(jobs["verify-macos"].get("runs-on"), "macos-latest")
        self.assertEqual(jobs["package-macos"].get("runs-on"), "macos-latest")

    def test_macos_scripts_use_lf_line_endings(self):
        lf_files = [
            REPO_ROOT / "macos" / "build_macos_package.sh",
            REPO_ROOT / "macos" / "instalar_mac.command",
            REPO_ROOT / "macos" / "desinstalar_mac.command",
            REPO_ROOT / "macos" / "audio-tap" / "main.swift",
            REPO_ROOT / "macos" / "launcher" / "main.swift",
            REPO_ROOT / "macos" / "bundle" / "Info.plist",
            REPO_ROOT / ".github" / "workflows" / "build-macos.yml",
        ]
        for path in lf_files:
            self.assertTrue(path.exists(), f"Falta archivo esperado: {path}")
            raw = path.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"El archivo {path} contiene CRLF y romperá en macOS")


if __name__ == "__main__":
    unittest.main()
