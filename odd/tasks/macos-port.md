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

## T2 Technical Contract (Verified)
- **Helper Swift (`macos/audio-tap/main.swift`)**: archivo único sin dependencias SPM, compilable con `swiftc -O -target arm64-apple-macos14.2` (habilita Opción A precompilada en GitHub Actions y Opción B compilación local en ~3s sin cuarentena de Gatekeeper). Basado en patrón `makeusabrew/audiotee` (MIT): `AudioHardwareCreateProcessTap` (`CATapDescription`, macOS 14.2+) + private Aggregate Device (`kAudioAggregateDeviceTapListKey`) + `IOProc`.
- **Contrato de Streams**: `stdout` = PCM raw signed 16-bit little-endian (`int16`), 1 canal (mono), 16,000 Hz; `stderr` = eventos JSON de una línea (`started`, `restarted`, `tcc_silence_suspected`, `error`); parada limpia vía `SIGTERM`/`SIGINT`.
- **Resiliencia Bluetooth/AirPods (A2DP ↔ HFP) y TCC**: listener de cambio de dispositivo y sample rate + **buffer flow watchdog** (>2.5s sin callbacks `IOProc` → `teardown` + espera ~300ms + recreación automática del tap sin cortar la reunión ni perder el *wall-clock alignment*). Si se reciben >3s iniciales con `RMS == 0.0`, emitir evento `tcc_silence_suspected` guiando al permiso `NSAudioCaptureUsageDescription` en *Privacidad y Seguridad*.
- **Adaptador Python (`src/infrastructure/audio/macos_recorder.py`)**: Canal 0 (Izquierdo, Micrófono) vía `sounddevice` (rueda PyPI `universal2` con `libportaudio.dylib` embebido, cero Homebrew); Canal 1 (Derecho, Sistema) vía subproceso `transcriptor-audio-tap`; alineación *wall-clock* idéntica a `WASAPIAudioRecorder` escribiendo WAV estéreo 16 kHz 16-bit bit-a-bit compatible con `FasterWhisperSTTAdapter`.
- **Runtime y STT Offline (`arm64`)**: `astral-sh/python-build-standalone` **Python 3.12** (`aarch64-apple-darwin-install_only_stripped.tar.gz`) + ruedas oficiales `macosx_arm64` de `faster-whisper`/`ctranslate2` (`device="cpu"`, `compute_type="int8"` con Apple Accelerate + ARM NEON), `sounddevice`, `soundfile`, `numpy`, `fastapi`, `uvicorn`.

## Tasks
- [x] T0 | Specs: S1-S8 | Route: inline (Gemini 4 Neon High/Medium) | Model: Gemini 4 Neon (High -> Medium) | Commit: 9404cb3
- [x] T1 | Specs: S2, S8 | Route: inline (Orchestrator Estándar Ágil: Neon Med + Hydrogen Med) | Model: Orchestrator (Neon Med + Hydrogen Med) | Commit: 86a0f7c
- [x] T2 | Specs: S1, S3, S6, S7 | Route: research (search_web; GitHub MCP devolvió Bad credentials) | Model: Gemini 4 Neon (Medium) | Commit: docs(odd) T2 contract
- [x] T3a | Specs: S1, S2, S3, S7 | Route: inline/standalone | Model: Gemini 4 Neon (High, escalar a xhigh solo si hay race/timing crítico) | Commit: 08b77da, 2856617
- [x] T3b | Specs: S2, S3 | Route: Orchestrator Alta Precisión | Model: Orchestrator (Neon High + Hydrogen High) | Commit: 14103d9
- [ ] T4 | Specs: S1, S4, S5, S6 | Route: Orchestrator Alta Precisión | Model: Orchestrator (Neon High + Hydrogen High) | Commit: pending
- [ ] T5 | Specs: S1, S3, S5 | Route: diagnóstico + fixes acotados | Model: Gemini 4 Neon (High) -> Orchestrator (Neon Med + Hyd Med) | Commit: pending
- [ ] T6 | Specs: S5, S6, S7, S8 | Route: inline | Model: Gemini 4 Hydrogen (Medium) | Commit: pending

## Log
- L1: Solicitud inicial del usuario: "Ya tenemos una versión estable que he estado probando durante estas semanas y no me ha dado ningún problema reseñable, por lo que en Windows lo podemos considerar que por ahora no requiere ningún cambio. Tengo otros compañeros en el trabajo que tienen un Mac y quiero que evalúes la posibilidad de realizar esta misma aplicación con la misma funcionalidad, la misma estabilidad, replicarla para que sea apta para utilizar en un Mac. [...] También apunta o plantea el plan dentro del ecosistema de Gemini aplicando la misma metodología ODD para realizar este plan."
- L2: Datos de hardware y estrategia del usuario: compañero con Mac M1 versión macOS 27.0.1; MDM desconocido (asumir NO por defecto, con comando de verificación entregado); solo Apple Silicon; versión inicial 100% autocontenida (sin Ollama por ahora); build con GitHub Actions desde Windows; disponibilidad para 2-3 pruebas reales en Mac M1.
- L3: Cierre de decisiones Fase 0: repo GitHub público sanitizado sin datos privados/personales/corporativos; entrega Opción A (`.app`) con fallback automático a Opción B (compilación local Swift + `.command` si MDM restringe); distribución por Google Drive o GitHub Releases; reglas macOS en formato ligero (ODD + Engram).
- L4: Autorización del usuario: "Adelante con cierre de T0 y T1".
- L5: Autorización del usuario ("sí, adelante") y cierre de T2 (investigación técnica verificada: patrón `makeusabrew/audiotee` MIT, Core Audio Process Taps + watchdog AirPods A2DP↔HFP + detección TCC, `sounddevice` universal2 para mic, `python-build-standalone` Python 3.12 `arm64`, `faster-whisper`/`ctranslate2` INT8 con Apple Accelerate + ARM NEON). Nota: MCP `github` devolvió `Authentication Failed: Bad credentials`.
- L6: Autorización del usuario ("Adelante con T3a") y cierre de T3a en dos slices atómicos: `08b77da` (`macos/audio-tap/main.swift` con Core Audio Process Tap, fallback tap-only ante transición Bluetooth, watchdog 2.5s, detección TCC 3s y salida `pcm_s16le` 16kHz) y `2856617` (`src/infrastructure/audio/macos_recorder.py` con `sounddevice` mic + subproceso tap auto-recuperable + fallback Opción B `swiftc` + wall-clock alignment estéreo + actualización `tests/test_audio_factory.py`, 4/4 tests OK en Windows; compilación Swift real y validación CoreAudio pendientes de T4/T5).
- L7: Autorización del usuario ("Adelante con T3b") y cierre de T3b (`14103d9`): añadido `restart_delay_sec` configurable en `MacOSAudioRecorder` y suite `tests/test_macos_recorder.py` (6 tests de contrato con streams PCM sintéticos: pipe chunks impares, wall-clock padding en canal sistema, modo mono presencial sin tap, flag/limpieza `tcc_warning`, auto-reinicio tras EOF prematuro e idempotencia/env). Verificado `10/10 OK` en `.\runtime\python.exe -m unittest discover -s tests -v`.
