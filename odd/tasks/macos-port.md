Feature: macos-port
Branch: feat/macos-support
Target: Apple Silicon arm64 / macOS 14.2+ (referencia validada: M1 macOS 27.0.1 Golden Gate)

## Specs
- S1: Target exclusivo Apple Silicon (`arm64`) en macOS 14.2+ (referencia compañero: M1, macOS 27.0.1). No incluir soporte Mac Intel inicialmente si requiere trabajo extra.
- S2: Arquitectura hexagonal compartida en un único repositorio; Windows (`WASAPIAudioRecorder`) no requiere cambios y debe permanecer 100% estable sin regresiones.
- S3: Captura de audio del sistema mediante Core Audio Process Taps (`AudioHardwareCreateProcessTap`) vía helper Swift (`NSAudioCaptureUsageDescription`) y detección activa de silencio por permisos TCC, sin drivers virtuales tipo BlackHole. Canal 0 = Micrófono ("Tú"), Canal 1 = Sistema ("Interlocutores"), manteniendo sincronización wall-clock y paridad funcional con Windows.
- S4: Versión inicial 100% autocontenida offline (Whisper `small` + acta determinista de respaldo). La integración de Ollama local en Mac queda para una fase futura.
- S5: Distribución macOS con Opción A (`Transcriptor.app` en `~/Applications`) y fallback automático a Opción B (compilación local del micro-helper Swift + lanzador `.command`) en caso de restricción MDM/Gatekeeper sin firma Apple Developer ID.
- S6: Repositorio GitHub público sanitizado (sin archivos privados, sin información personal ni referencias corporativas) usando GitHub Actions (`macos` runner) desde Windows para compilar/empaquetar y distribuir el paquete offline vía GitHub Releases o Google Drive.
- S7: Documentación ligera de reglas e invariantes macOS dentro de este documento ODD y su espejo en Engram, sin crear una skill adicional dedicada.
- S8: Recordar al usuario en cada transición de fase qué modelo, perfil `Orchestrator` y nivel `--effort` de Antigravity seleccionar según `preferences/antigravity-model-matrix`.

## Tasks
- [ ] T0 | Specs: S1-S8 | Route: inline (Gemini 4 Neon High/Medium) | Model: Gemini 4 Neon (High -> Medium) | Commit: pending
- [ ] T1 | Specs: S2, S8 | Route: inline (Orchestrator Estándar Ágil: Neon Med + Hydrogen Med) | Model: Orchestrator (Neon Med + Hydrogen Med) | Commit: pending
- [ ] T2 | Specs: S1, S3, S6, S7 | Route: research (GitHub MCP + search_web) | Model: Gemini 4 Neon (Medium) | Commit: pending
- [ ] T3a | Specs: S1, S2, S3, S7 | Route: inline/standalone | Model: Gemini 4 Neon (High, escalar a xhigh solo si hay race/timing crítico) | Commit: pending
- [ ] T3b | Specs: S2, S3 | Route: Orchestrator Alta Precisión | Model: Orchestrator (Neon High + Hydrogen High) | Commit: pending
- [ ] T4 | Specs: S1, S4, S5, S6 | Route: Orchestrator Alta Precisión | Model: Orchestrator (Neon High + Hydrogen High) | Commit: pending
- [ ] T5 | Specs: S1, S3, S5 | Route: diagnóstico + fixes acotados | Model: Gemini 4 Neon (High) -> Orchestrator (Neon Med + Hyd Med) | Commit: pending
- [ ] T6 | Specs: S5, S6, S7, S8 | Route: inline | Model: Gemini 4 Hydrogen (Medium) | Commit: pending

## Log
- L1: Solicitud inicial del usuario: "Ya tenemos una versión estable que he estado probando durante estas semanas y no me ha dado ningún problema reseñable, por lo que en Windows lo podemos considerar que por ahora no requiere ningún cambio. Tengo otros compañeros en el trabajo que tienen un Mac y quiero que evalúes la posibilidad de realizar esta misma aplicación con la misma funcionalidad, la misma estabilidad, replicarla para que sea apta para utilizar en un Mac. [...] También apunta o plantea el plan dentro del ecosistema de Gemini aplicando la misma metodología ODD para realizar este plan."
- L2: Datos de hardware y estrategia del usuario: compañero con Mac M1 versión macOS 27.0.1; MDM desconocido (asumir NO por defecto, con comando de verificación entregado); solo Apple Silicon; versión inicial 100% autocontenida (sin Ollama por ahora); build con GitHub Actions desde Windows; disponibilidad para 2-3 pruebas reales en Mac M1.
- L3: Cierre de decisiones Fase 0: repo GitHub público sanitizado sin datos privados/personales/corporativos; entrega Opción A (`.app`) con fallback automático a Opción B (compilación local Swift + `.command` si MDM restringe); distribución por Google Drive o GitHub Releases; reglas macOS en formato ligero (ODD + Engram).
- L4: Autorización del usuario: "Adelante con cierre de T0 y T1".
