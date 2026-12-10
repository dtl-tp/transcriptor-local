import copy
import json
import os
from pathlib import Path
from typing import Any, Dict, List


CUSTOM_TEMPLATE_FILENAME = "minutes_templates.json"

PREDEFINED_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "standard",
        "name": "Estándar / Ejecutiva",
        "description": "Acta ejecutiva equilibrada con resumen general, temas clave, decisiones y tareas.",
        "is_custom": False,
        "sections": [
            "Resumen Ejecutivo",
            "Temas Tratados",
            "Decisiones Tomadas",
            "Tareas y Próximos Pasos",
        ],
        "instructions": (
            "Estructura obligatoria en Markdown:\n"
            "  ## Resumen Ejecutivo\n"
            "  (2-3 párrafos concisos destacando el propósito y el resultado principal)\n\n"
            "  ## Temas Tratados\n"
            "  (Lista de puntos clave abordados en la conversación)\n\n"
            "  ## Decisiones Tomadas\n"
            "  (Acuerdos explícitos alcanzados entre las partes)\n\n"
            "  ## Tareas y Próximos Pasos\n"
            "  (Checklist en formato: - [ ] [Responsable]: Tarea o compromiso específico)"
        ),
    },
    {
        "id": "project_tracking",
        "name": "Seguimiento de Proyectos / Operativa",
        "description": "Enfocada en avance por proyecto, plazos, desviaciones, bloqueos y responsables.",
        "is_custom": False,
        "sections": [
            "Estado por Proyecto o Bloque",
            "Presupuesto, Plazos y Desviaciones",
            "Incidencias y Bloqueos",
            "Compromisos con Responsable",
        ],
        "instructions": (
            "Estructura obligatoria en Markdown:\n"
            "  ## Estado por Proyecto o Bloque\n"
            "  (Situación actual de cada frente o entregable revisado)\n\n"
            "  ## Presupuesto, Plazos y Desviaciones\n"
            "  (Hitos, fechas comprometidas, costes o variaciones detectadas)\n\n"
            "  ## Incidencias y Bloqueos\n"
            "  (Impedimentos activos, dependencias externas y su impacto)\n\n"
            "  ## Compromisos con Responsable\n"
            "  (Checklist en formato: - [ ] [Responsable]: Acción y fecha o plazo acordado)"
        ),
    },
    {
        "id": "technical",
        "name": "Técnica / Arquitectura y Soluciones",
        "description": "Orientada a análisis técnico, diagnóstico de problemas, tradeoffs y tareas de ingeniería.",
        "is_custom": False,
        "sections": [
            "Contexto Técnico",
            "Problemas Analizados",
            "Decisiones y Tradeoffs",
            "Riesgos y Tareas Técnicas",
        ],
        "instructions": (
            "Estructura obligatoria en Markdown:\n"
            "  ## Contexto Técnico\n"
            "  (Arquitectura, componentes, entorno o alcance técnico tratado)\n\n"
            "  ## Problemas Analizados\n"
            "  (Causas raíz, cuellos de botella o hallazgos técnicos relevantes)\n\n"
            "  ## Decisiones y Tradeoffs\n"
            "  (Alternativas evaluadas, solución elegida y compromisos técnicos asumidos)\n\n"
            "  ## Riesgos y Tareas Técnicas\n"
            "  (Checklist en formato: - [ ] [Responsable]: Tarea técnica, prueba o mitigación)"
        ),
    },
    {
        "id": "one_on_one",
        "name": "1:1 / Reunión Rápida",
        "description": "Formato breve para conversaciones individuales, alineación rápida y seguimiento.",
        "is_custom": False,
        "sections": [
            "Objetivo y Contexto",
            "Puntos Clave Conversados",
            "Acuerdos y Feedback",
            "Próximos Pasos",
        ],
        "instructions": (
            "Estructura obligatoria en Markdown:\n"
            "  ## Objetivo y Contexto\n"
            "  (Motivo breve de la conversación y estado general)\n\n"
            "  ## Puntos Clave Conversados\n"
            "  (Resumen directo de los temas tratados entre ambas partes)\n\n"
            "  ## Acuerdos y Feedback\n"
            "  (Alineaciones, comentarios relevantes y expectativas compartidas)\n\n"
            "  ## Próximos Pasos\n"
            "  (Checklist en formato: - [ ] [Responsable]: Acción concreta de seguimiento)"
        ),
    },
    {
        "id": "training",
        "name": "Formación / Informativa",
        "description": "Ideal para sesiones formativas, onboarding, demos o comunicados internos.",
        "is_custom": False,
        "sections": [
            "Tema y Objetivo de la Sesión",
            "Conceptos Clave Explicados",
            "Ejemplos y Dudas Resueltas",
            "Recursos y Siguientes Acciones",
        ],
        "instructions": (
            "Estructura obligatoria en Markdown:\n"
            "  ## Tema y Objetivo de la Sesión\n"
            "  (Propósito de la sesión formativa o informativa y audiencia prevista)\n\n"
            "  ## Conceptos Clave Explicados\n"
            "  (Resumen estructurado de los contenidos, procesos o herramientas presentadas)\n\n"
            "  ## Ejemplos y Dudas Resueltas\n"
            "  (Casos prácticos mostrados y preguntas respondidas durante la sesión)\n\n"
            "  ## Recursos y Siguientes Acciones\n"
            "  (Checklist en formato: - [ ] [Responsable]: Material compartido o acción posterior)"
        ),
    },
]

DEFAULT_CUSTOM_TEMPLATE: Dict[str, Any] = {
    "id": "custom",
    "name": "Personalizada",
    "description": "Plantilla editable definida por el usuario.",
    "is_custom": True,
    "sections": [
        "Resumen",
        "Puntos Clave",
        "Acuerdos y Tareas",
    ],
    "instructions": (
        "Estructura obligatoria en Markdown:\n"
        "  ## Resumen\n"
        "  (Síntesis clara de la reunión según el enfoque del usuario)\n\n"
        "  ## Puntos Clave\n"
        "  (Lista de los aspectos más relevantes tratados)\n\n"
        "  ## Acuerdos y Tareas\n"
        "  (Checklist en formato: - [ ] [Responsable]: Acción o acuerdo específico)"
    ),
}


def _custom_template_path(data_dir: Path) -> Path:
    return Path(data_dir) / CUSTOM_TEMPLATE_FILENAME


def _load_custom_template(data_dir: Path) -> Dict[str, Any]:
    custom = copy.deepcopy(DEFAULT_CUSTOM_TEMPLATE)
    path = _custom_template_path(data_dir)
    if not path.exists():
        return custom

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            stored = raw.get("custom", raw)
            if isinstance(stored, dict):
                name = str(stored.get("name", "")).strip()
                instructions = str(stored.get("instructions", "")).strip()
                description = str(stored.get("description", "")).strip()
                if name:
                    custom["name"] = name
                if instructions:
                    custom["instructions"] = instructions
                if description:
                    custom["description"] = description
                sections = stored.get("sections")
                if isinstance(sections, list) and all(isinstance(s, str) for s in sections):
                    custom["sections"] = list(sections)
    except Exception:
        # Si el archivo está dañado o es ilegible, usar la plantilla personalizada por defecto
        return copy.deepcopy(DEFAULT_CUSTOM_TEMPLATE)

    return custom


def load_templates(data_dir: Path) -> List[Dict[str, Any]]:
    """Retorna las 5 plantillas predefinidas seguidas de la plantilla personalizada."""
    templates = [copy.deepcopy(t) for t in PREDEFINED_TEMPLATES]
    templates.append(_load_custom_template(data_dir))
    return templates


def get_template_by_id(data_dir: Path, template_id: str) -> Dict[str, Any]:
    """Obtiene una plantilla por ID o recurre a 'standard' si no existe."""
    templates = load_templates(data_dir)
    for tpl in templates:
        if tpl["id"] == template_id:
            return tpl
    return copy.deepcopy(PREDEFINED_TEMPLATES[0])


def save_custom_template(
    data_dir: Path,
    name: str,
    instructions: str,
    description: str = "Plantilla personalizada del usuario",
) -> Dict[str, Any]:
    """Valida y persiste de forma atómica la plantilla personalizada en data_dir/minutes_templates.json."""
    clean_instructions = (instructions or "").strip()
    if not clean_instructions:
        raise ValueError("Las instrucciones de la plantilla personalizada no pueden estar vacías.")

    clean_name = (name or "").strip() or DEFAULT_CUSTOM_TEMPLATE["name"]
    clean_description = (description or "").strip() or DEFAULT_CUSTOM_TEMPLATE["description"]

    sections = [
        line.strip().lstrip("#").strip()
        for line in clean_instructions.splitlines()
        if line.strip().startswith("##")
    ] or list(DEFAULT_CUSTOM_TEMPLATE["sections"])

    custom_entry: Dict[str, Any] = {
        "id": "custom",
        "name": clean_name,
        "description": clean_description,
        "is_custom": True,
        "sections": sections,
        "instructions": clean_instructions,
    }

    target_dir = Path(data_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = _custom_template_path(target_dir)
    temp_path = target_path.with_suffix(".json.tmp")
    temp_path.write_text(json.dumps(custom_entry, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp_path, target_path)
    return custom_entry


def extract_action_items_from_markdown(raw_md: str) -> List[str]:
    """Extrae tareas en formato checklist Markdown (- [ ], * [ ], - [x])."""
    actions: List[str] = []
    for line in (raw_md or "").splitlines():
        line_str = line.strip()
        if line_str.startswith("- [ ]") or line_str.startswith("* [ ]") or line_str.startswith("- [x]"):
            actions.append(line_str)
    return actions
