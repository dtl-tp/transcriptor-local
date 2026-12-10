# Feature: chrome-gemini-nano-minutes
- Branch: `feat/chrome-gemini-nano-minutes`
- Base: `main` (keeping `main` and `D:\Transcriptor-Corporativo.zip` untouched until validated)

## Specs
- `S1`: Flujo desacoplado en 2 pasos bajo demanda: el Paso 1 transcribe el audio (Whisper STT + compresión Opus) y deja la reunión en estado `MeetingStatus.TRANSCRIBED` (sin generar el acta automáticamente); el Paso 2 genera o regenera el acta bajo demanda para reuniones en estado `TRANSCRIBED` o `COMPLETED`.
- `S2`: IA integrada de Chrome (`window.LanguageModel` con idioma de salida explícito en español `expectedOutputs: [{ type: 'text', languages: ['es'] }]`, respaldo con `window.Summarizer` y chunking Map-Reduce respetando `inputQuota`/`inputUsage`) ejecutándose 100 % en local, con cero llamadas a la nube y sin requerir flags ni generar alertas.
- `S3`: Prioridad de motores de IA y selector manual en UI: `1. Chrome Gemini Nano (Local)` (por defecto cuando está disponible) -> `2. Ollama (Local)` (si el usuario lo tiene configurado) -> `3. Respaldo Extractivo (Sin IA)`.
- `S4`: Plantillas configurables de acta (5 predefinidas + 1 personalizada editable por el usuario = 6 en total): `standard` (Estándar / Ejecutiva), `project_tracking` (Seguimiento de Proyectos / Operativa), `technical` (Técnica / Arquitectura y Soluciones), `one_on_one` (1:1 / Reunión Rápida), `training` (Formación / Informativa) y `custom` (Personalizada).
- `S5`: Persistencia de la plantilla personalizada en `config.db_path.parent / "minutes_templates.json"` para que las actualizaciones en Windows (`robocopy /E`) y macOS (`TRANSCRIPTOR_DATA_DIR`) no la sobrescriban.
- `S6`: Retrocompatibilidad y rollback seguro: las reuniones ya existentes en SQLite siguen siendo válidas; `src/infrastructure/audio/wasapi_recorder.py`, la rama `main` y `D:\Transcriptor-Corporativo.zip` permanecen intactos.
- `S7`: Recordatorio por fase del modelo u opción de Antigravity recomendada según `preferences/antigravity-model-matrix`.

## Tasks
- [x] `N0` | S1-S7 | inline | 0541468 | Crear rama `feat/chrome-gemini-nano-minutes` desde `main`, bitácora ODD y espejo en Engram (`Orchestrator`: Neon Medium + Hydrogen Medium)
- [x] `N1` | S1, S3-S6 | inline | 0943dbd | Desacoplamiento backend (`MeetingStatus.TRANSCRIBED`), dominio y persistencia de 6 plantillas de acta y endpoints REST + pruebas unitarias (`Orchestrator`: Neon Medium + Hydrogen Medium)
- [x] `N2` | S1-S5 | inline | fd40669 | Motor frontend Chrome Gemini Nano (`LanguageModel` en español + Map-Reduce + fallback `Summarizer`) y controles UI para flujo en 2 pasos, selector de motor y 6 plantillas (`Orchestrator` Alta Precisión: Neon High + Hydrogen High)
- [x] `N3` | S1-S6 | inline | 3591c38, 9ceba2c | Verificación integral y prueba real en Chrome (`Orchestrator` / `Gemini 4 Carbon Low` o `Hydrogen Medium`)
- [x] `N4` | S6 | inline | main | Empaquetado (`D:\Transcriptor-Corporativo.zip`) y merge a `main` tras confirmación explícita del usuario (`Gemini 4 Hydrogen Medium`)

## Log
- `L1`: "En la parte de Windows he descubierto que Chrome usa por defecto una IA en local con Gemini Nano (Modelo local de IA de Chrome (OptGuideOnDeviceModel)) y quería saber si podemos utilizar este modelo de IA en local para realizar el acta del transcriptor sin que se intercambie ni salga info de local y no se comparta información."
- `L2`: "Prefiero que siga siendo bajo demanda y separado del proceso de transcripción. 1º Transcribir bajo demanda y una vez transcrito tener la opción de generar el acta con Gemini Nano si está disponible. Para generar el acta estaría bien poder configurar alguna tipología de acta al gusto del usuario, dar 3 opciones más uno personalizable (si es posible). ... Si el usuario tuviera Ollama que lo pudiera configurar pero por defecto Gemini Nano local y después Respaldo extractivo determinista. Me parece bien tener un selector manual en la UI."
- `L3`: "Vamos con la propuesta 1 pero generamos otra versión para dejar la versión actual estable hasta confirmar que todo funciona ok. OK a las 2 propuestas de tipo de acta y añadamos otras 2: 1:1/Reunión rápida y Formación/informativa además de la 5ª que sería la personalizada. Si tenemos una actualización de Transcriptor se pierde la personalizada si lo guardamos en json del backend local? Si no lo perdemos me parece bien. Adelante con N0 y N1."
- `L4`: Prueba real en Chrome sobre `http://127.0.0.1:8766` validada tras ajustar nomenclatura natural de oradores (`3591c38`), renderizado de listas Markdown con `* ` y barra directa de copiado/descarga (`9ceba2c`). Usuario solicita guardar diarización ligera por ONNX en backlog (`transcriptor/backlog-onnx-speaker-diarization`) y preparar paso a `N4`.
