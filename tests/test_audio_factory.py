import sys
import unittest
from fastapi.testclient import TestClient

from src.domain.ports import AudioRecorderPort
from src.infrastructure.audio.factory import create_audio_recorder
from src.infrastructure.audio.wasapi_recorder import WASAPIAudioRecorder


class TestAudioRecorderFactory(unittest.TestCase):
    """Verifica el desacoplamiento multiplataforma del grabador sin regresiones en Windows."""

    def test_win32_returns_wasapi_recorder(self):
        rec = create_audio_recorder("win32")
        self.assertIsInstance(rec, AudioRecorderPort)
        self.assertIsInstance(rec, WASAPIAudioRecorder)

    def test_darwin_returns_macos_recorder(self):
        from src.infrastructure.audio.macos_recorder import MacOSAudioRecorder

        rec = create_audio_recorder("darwin")
        self.assertIsInstance(rec, AudioRecorderPort)
        self.assertIsInstance(rec, MacOSAudioRecorder)

    def test_unsupported_platform_raises_not_implemented(self):
        with self.assertRaises(NotImplementedError) as ctx:
            create_audio_recorder("linux")
        self.assertIn("linux", str(ctx.exception))

    def test_app_boots_with_platform_recorder(self):
        from src.infrastructure.audio.macos_recorder import MacOSAudioRecorder
        from src.presentation.app import app, recorder

        if sys.platform == "win32":
            self.assertIsInstance(recorder, WASAPIAudioRecorder)
        elif sys.platform == "darwin":
            self.assertIsInstance(recorder, MacOSAudioRecorder)
        else:
            self.assertIsInstance(recorder, AudioRecorderPort)

        client = TestClient(app)
        res_levels = client.get("/api/audio/levels")
        self.assertEqual(res_levels.status_code, 200)
        self.assertIn("mic", res_levels.json())
        self.assertIn("loopback", res_levels.json())

        res_meetings = client.get("/api/meetings")
        self.assertEqual(res_meetings.status_code, 200)
        self.assertIsInstance(res_meetings.json(), list)


if __name__ == "__main__":
    unittest.main()
