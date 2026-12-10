import httpx
import re
from typing import Optional
from ...domain.models import MeetingMinutes
from ...domain.ports import LLMEnginePort
from ...domain.minutes_templates import (
    extract_action_items_from_markdown,
    get_template_by_id,
)
from ...config import config


class LocalLLMAdapter(LLMEnginePort):
    def __init__(self):
        self.endpoint = config.llm_endpoint
        self.model = config.llm_model
        self.temperature = config.llm_temperature

    def synthesize_minutes(
        self,
        scratchpad_notes: str,
        transcript_text: str,
        template_name: str = "standard",
        custom_instructions: Optional[str] = None,
        force_fallback: bool = False,
    ) -> MeetingMinutes:
        if force_fallback:
            return self._fallback_synthesis(scratchpad_notes, transcript_text)

        prompt = self._build_prompt(
            scratchpad_notes=scratchpad_notes,
            transcript_text=transcript_text,
            template_name=template_name,
            custom_instructions=custom_instructions,
        )

        # 1. Intentar llamar a Ollama local
        try:
            with httpx.Client(timeout=60.0) as client:
                res = client.post(
                    f"{self.endpoint}/api/generate",
                    json={
                        "model": self.model,
                        "prompt": prompt,
                        "stream": False,
                        "options": {"temperature": self.temperature}
                    }
                )
                if res.status_code == 200:
                    raw_text = res.json().get("response", "")
                    return self._parse_markdown_into_minutes(raw_text)
        except Exception as e:
            print(f"[LLM] No se pudo conectar a Ollama en {self.endpoint} ({e}). Usando generador inteligente de respaldo...")

        # 2. Respaldo determinista sin servidor LLM
        return self._fallback_synthesis(scratchpad_notes, transcript_text)

    def _build_prompt(
        self,
        scratchpad_notes: str,
        transcript_text: str,
        template_name: str,
        custom_instructions: Optional[str] = None,
    ) -> str:
        template_instructions = (custom_instructions or "").strip()
        if not template_instructions:
            template = get_template_by_id(config.db_path.parent, template_name)
            template_instructions = template["instructions"]

        return f"""Eres un secretario ejecutivo de alto nivel. Tu tarea es redactar un ACTA DE REUNIÓN estructurada, profesional y clara.

Tienes dos fuentes de información:
1. APUNTES MANUALES DEL USUARIO (Prioridad de contexto y temas importantes):
\"\"\"
{scratchpad_notes if scratchpad_notes.strip() else "(Sin apuntes manuales)"}
\"\"\"

2. TRANSCRIPCIÓN LITERAL CON IDENTIFICACIÓN DE ORADORES:
\"\"\"
{transcript_text[:12000] if transcript_text.strip() else "(Transcripción no disponible)"}
\"\"\"

Instrucciones:
- Redacta el acta en español neutro y profesional.
- No copies etiquetas técnicas de canal como "Interlocutor (Llamada)" o "Tú (Micrófono)"; usa nombres reales si aparecen en los apuntes o diálogo, o redacta de forma natural e impersonal.
- {template_instructions}

Entrega ÚNICAMENTE el contenido del acta en Markdown."""

    def _parse_markdown_into_minutes(self, raw_md: str) -> MeetingMinutes:
        summary_items = []
        decisions = []
        actions = extract_action_items_from_markdown(raw_md)
        topics = []

        return MeetingMinutes(
            executive_summary=summary_items,
            key_decisions=decisions,
            action_items=actions,
            topics_discussed=topics,
            raw_markdown=raw_md
        )

    def _fallback_synthesis(self, scratchpad_notes: str, transcript_text: str) -> MeetingMinutes:
        """Genera un acta preliminar estructurada a partir de las notas y la transcripción."""
        md_lines = [
            "## Resumen Ejecutivo",
            "Reunión procesada localmente en el equipo. Se integraron los apuntes tomados en vivo con la transcripción de audio.",
            "",
            "## Apuntes del Usuario en la Reunión"
        ]

        if scratchpad_notes.strip():
            for line in scratchpad_notes.splitlines():
                if line.strip():
                    md_lines.append(f"- {line.strip().lstrip('-* ')}")
        else:
            md_lines.append("*(No se registraron notas manuales durante la llamada)*")

        md_lines.extend([
            "",
            "## Tareas y Compromisos Detectados",
        ])

        # Buscar patrones de tareas o compromisos en las notas y transcripción
        tasks_found = []
        combined_text = scratchpad_notes + "\n" + transcript_text
        for line in combined_text.splitlines():
            low = line.lower()
            if any(k in low for k in ("revisar", "enviar", "preparar", "hacer", "mandar", "pendiente", "tarea", "deadline")):
                clean = line.strip().lstrip("-* 0123456789.")
                if len(clean) > 10 and clean not in tasks_found:
                    tasks_found.append(clean)

        if tasks_found:
            for t in tasks_found[:8]:
                md_lines.append(f"- [ ] {t}")
        else:
            md_lines.append("- [ ] Revisar puntos acordados en la transcripción.")

        md_lines.extend([
            "",
            "## Registro de Oradores",
            "- **Tú (Micrófono):** Participación local registrada en audio.",
            "- **Interlocutores:** Audio remoto capturado vía WASAPI Loopback.",
            "",
            "> *Nota: Para redacción con IA generativa completa, active Ollama con el modelo configurado en config.yaml.*"
        ])

        full_raw = "\n".join(md_lines)
        return MeetingMinutes(
            executive_summary=["Reunión procesada localmente."],
            key_decisions=[],
            action_items=tasks_found,
            topics_discussed=[],
            raw_markdown=full_raw
        )
