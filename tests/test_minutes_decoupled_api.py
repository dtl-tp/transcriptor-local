import os
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest import mock

import numpy as np
from fastapi.testclient import TestClient

_TEST_BOOTSTRAP_DIR = tempfile.mkdtemp(prefix="transcriptor_n1_bootstrap_")
os.environ.setdefault("TRANSCRIPTOR_DATA_DIR", _TEST_BOOTSTRAP_DIR)

from src.application.services import MeetingService
from src.config import config
from src.domain.minutes_templates import (
    CUSTOM_TEMPLATE_FILENAME,
    get_template_by_id,
    load_templates,
    save_custom_template,
)
from src.domain.models import Meeting, MeetingStatus, MeetingType, TranscriptSegment
from src.infrastructure.llm.local_llm_adapter import LocalLLMAdapter
from src.infrastructure.storage.sqlite_repository import SQLiteMeetingRepository
import src.presentation.app as app_module


def _write_short_stereo_wav(path: Path, duration_sec: float = 0.25, sr: int = 16000) -> None:
    samples = int(duration_sec * sr)
    stereo = np.zeros((samples, 2), dtype="<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(stereo.tobytes())


class TestMinutesDecoupledAPI(unittest.TestCase):
    """Tests unitarios y de contrato API para flujo en 2 pasos (N1) y plantillas de acta."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="transcriptor_n1_")
        self.data_dir = Path(self._tmp.name)
        self.db_path = self.data_dir / "transcriptor.db"
        self.audio_dir = self.data_dir / "audio"
        self.transcripts_dir = self.data_dir / "transcripts"
        self.minutes_dir = self.data_dir / "minutes"
        for d in (self.audio_dir, self.transcripts_dir, self.minutes_dir):
            d.mkdir(parents=True, exist_ok=True)

        self._config_patches = [
            mock.patch.object(config, "db_path", self.db_path),
            mock.patch.object(config, "audio_dir", self.audio_dir),
            mock.patch.object(config, "transcripts_dir", self.transcripts_dir),
            mock.patch.object(config, "minutes_dir", self.minutes_dir),
        ]
        for p in self._config_patches:
            p.start()

        self.repo = SQLiteMeetingRepository(db_path=self.db_path)
        self.recorder = mock.MagicMock()
        self.stt = mock.MagicMock()
        self.llm = LocalLLMAdapter()
        self.service = MeetingService(
            recorder=self.recorder,
            stt=self.stt,
            llm=self.llm,
            repository=self.repo,
        )

    def tearDown(self):
        for p in reversed(self._config_patches):
            p.stop()
        self._tmp.cleanup()

    def _create_sample_meeting(self, status: MeetingStatus = MeetingStatus.RECORDED) -> Meeting:
        wav_path = self.audio_dir / "sample.wav"
        _write_short_stereo_wav(wav_path)
        meeting = Meeting(
            title="Reunión Arquitectura",
            meeting_type=MeetingType.VIRTUAL,
            status=status,
            duration_seconds=30,
            audio_file_path=str(wav_path),
            scratchpad_notes="- Revisar integración Gemini Nano",
            segments=[
                TranscriptSegment(
                    speaker_channel=0,
                    speaker_label="Tú",
                    start_sec=1.0,
                    end_sec=4.0,
                    text="Debemos revisar el envío del informe el viernes.",
                )
            ],
        )
        self.repo.save(meeting)
        return meeting

    def test_pipeline_stops_at_transcribed_without_calling_llm(self):
        """El Paso 1 transcribe audio, comprime y termina en TRANSCRIBED sin llamar al LLM."""
        wav_path = self.audio_dir / "step1.wav"
        _write_short_stereo_wav(wav_path)
        meeting = Meeting(
            title="Prueba Paso 1",
            meeting_type=MeetingType.VIRTUAL,
            status=MeetingStatus.RECORDED,
            duration_seconds=1,
            audio_file_path=str(wav_path),
        )
        self.repo.save(meeting)

        fake_segments = [
            TranscriptSegment(
                meeting_id=meeting.id,
                speaker_channel=0,
                speaker_label="Tú",
                start_sec=0.0,
                end_sec=0.2,
                text="Hola equipo.",
            )
        ]
        self.stt.transcribe.return_value = fake_segments

        with mock.patch.object(self.service, "llm", mock.MagicMock()) as llm_mock:
            self.service._run_meeting_pipeline(meeting.id, threading.Event())
            llm_mock.synthesize_minutes.assert_not_called()

        stored = self.repo.get_by_id(meeting.id)
        self.assertIsNotNone(stored)
        self.assertEqual(stored.status, MeetingStatus.TRANSCRIBED)
        self.assertEqual(len(stored.segments), 1)
        self.assertEqual(stored.minutes.raw_markdown, "")
        self.assertTrue(stored.audio_file_path.endswith(".ogg"))

    def test_save_client_minutes_persists_markdown_actions_and_export(self):
        """Guardar acta cliente pasa la reunión a COMPLETED, extrae tareas y exporta _acta.md."""
        meeting = self._create_sample_meeting(status=MeetingStatus.TRANSCRIBED)
        md = (
            "## Resumen Ejecutivo\nReunión completada.\n\n"
            "## Tareas y Próximos Pasos\n"
            "- [ ] [Ana]: Enviar informe final\n"
            "- - [ ] Validar nota duplicada\n"
            "- [x] Revisar presupuesto\n"
        )

        updated = self.service.save_client_minutes(
            meeting_id=meeting.id,
            raw_markdown=md,
            engine="chrome-nano",
            template_id="standard",
        )

        self.assertEqual(updated.status, MeetingStatus.COMPLETED)
        self.assertEqual(
            updated.minutes.action_items,
            [
                "- [ ] [Ana]: Enviar informe final",
                "- [ ] Validar nota duplicada",
                "- [x] Revisar presupuesto",
            ],
        )
        exported_files = list(self.minutes_dir.glob(f"*_{meeting.id[:8]}_acta.md"))
        self.assertEqual(len(exported_files), 1)
        self.assertIn("Enviar informe final", exported_files[0].read_text(encoding="utf-8"))

        with self.assertRaises(ValueError):
            self.service.save_client_minutes(meeting.id, "   ")

    def test_synthesize_minutes_backend_fallback_skips_ollama_and_supports_custom_template(self):
        """El motor 'fallback' no llama a Ollama y las instrucciones personalizadas llegan al adaptador."""
        meeting = self._create_sample_meeting(status=MeetingStatus.TRANSCRIBED)
        custom = self.service.update_custom_template(
            name="Comité Semanal",
            instructions="## Bloque Semanal\n- Resume decisiones clave.",
        )
        self.assertEqual(custom["id"], "custom")
        self.assertTrue((self.data_dir / CUSTOM_TEMPLATE_FILENAME).exists())

        with mock.patch("src.infrastructure.llm.local_llm_adapter.httpx.Client") as http_client:
            res = self.service.synthesize_minutes_backend(
                meeting_id=meeting.id,
                engine="fallback",
                template_id="technical",
            )
            http_client.assert_not_called()

        self.assertEqual(res.status, MeetingStatus.COMPLETED)
        self.assertIn("Resumen Ejecutivo", res.minutes.raw_markdown)

        captured_prompt = self.llm._build_prompt(
            scratchpad_notes="Notas",
            transcript_text="[00:01] Tú: Todo listo.",
            template_name="custom",
        )
        self.assertIn("## Bloque Semanal", captured_prompt)

    def test_templates_load_and_persist_custom(self):
        """load_templates devuelve 5 predefinidas + 1 personalizada persistente."""
        templates = load_templates(self.data_dir)
        self.assertEqual(len(templates), 6)
        self.assertEqual(
            [t["id"] for t in templates],
            ["standard", "project_tracking", "technical", "one_on_one", "training", "custom"],
        )

        save_custom_template(
            data_dir=self.data_dir,
            name="Auditoría",
            instructions="## Hallazgos\n## Acciones Correctivas",
        )
        reloaded = get_template_by_id(self.data_dir, "custom")
        self.assertEqual(reloaded["name"], "Auditoría")
        self.assertEqual(reloaded["sections"], ["Hallazgos", "Acciones Correctivas"])

        with self.assertRaises(ValueError):
            save_custom_template(self.data_dir, "Vacía", "   ")

    def test_api_endpoints_decoupled_flow_and_templates(self):
        """Verifica contratos HTTP de /api/templates, /api/templates/custom, /minutes y /synthesize."""
        meeting = self._create_sample_meeting(status=MeetingStatus.TRANSCRIBED)
        client = TestClient(app_module.app)

        with mock.patch.object(app_module, "service", self.service):
            r_tpl = client.get("/api/templates")
            self.assertEqual(r_tpl.status_code, 200)
            self.assertEqual(len(r_tpl.json()["templates"]), 6)

            r_upd = client.put(
                "/api/templates/custom",
                json={"name": "Mi Plantilla", "instructions": "## Objetivo\n## Siguientes Pasos"},
            )
            self.assertEqual(r_upd.status_code, 200)
            self.assertEqual(r_upd.json()["template"]["name"], "Mi Plantilla")

            r_bad_tpl = client.put(
                "/api/templates/custom",
                json={"name": "Inválida", "instructions": "  "},
            )
            self.assertEqual(r_bad_tpl.status_code, 400)

            r_min = client.put(
                f"/api/meetings/{meeting.id}/minutes",
                json={
                    "raw_markdown": "## Objetivo\nCompletado.\n\n- [ ] [Tú]: Compartir notas",
                    "engine": "chrome-nano",
                    "template_id": "custom",
                },
            )
            self.assertEqual(r_min.status_code, 200)
            self.assertEqual(r_min.json()["status"], "completed")
            self.assertEqual(r_min.json()["action_items"], ["- [ ] [Tú]: Compartir notas"])

            r_missing = client.put(
                "/api/meetings/no-existe/minutes",
                json={"raw_markdown": "## Acta"},
            )
            self.assertEqual(r_missing.status_code, 404)

            r_synth = client.post(
                f"/api/meetings/{meeting.id}/synthesize",
                json={"engine": "fallback", "template_id": "one_on_one"},
            )
            self.assertEqual(r_synth.status_code, 200)
            self.assertEqual(r_synth.json()["status"], "completed")

    def test_frontend_static_assets_and_privacy_contract(self):
        """Verifica que la UI estática exponga los controles N2 y que nano_minutes.js no realice llamadas de red."""
        client = TestClient(app_module.app)

        r_html = client.get("/")
        r_nano = client.get("/nano_minutes.js")
        r_app = client.get("/app.js")
        r_css = client.get("/styles.css")

        self.assertEqual(r_html.status_code, 200)
        self.assertEqual(r_nano.status_code, 200)
        self.assertEqual(r_app.status_code, 200)
        self.assertEqual(r_css.status_code, 200)

        html = r_html.text
        nano_pos = html.find('<script src="nano_minutes.js"></script>')
        app_pos = html.find('<script src="app.js"></script>')
        self.assertNotEqual(nano_pos, -1)
        self.assertNotEqual(app_pos, -1)
        self.assertLess(nano_pos, app_pos)

        for required_id in (
            'id="select-ai-engine"',
            'id="select-minutes-template"',
            'id="btn-generate-minutes"',
            'id="btn-inline-copy-minutes"',
            'id="modal-custom-template"',
        ):
            self.assertIn(required_id, html)

        nano_js = r_nano.text.lower()
        self.assertNotIn("http://", nano_js)
        self.assertNotIn("https://", nano_js)
        self.assertNotIn("fetch(", nano_js)
        self.assertNotIn("xmlhttprequest", nano_js)


if __name__ == "__main__":
    unittest.main()
