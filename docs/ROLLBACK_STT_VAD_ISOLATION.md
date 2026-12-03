# Rollback y Diagnóstico: Aislamiento de Turnos VAD en Whisper STT

- **Commit atómico del fix:** `48597a6` (`fix(stt): transcribe independent VAD speech turns and resample non-16k audio`)
- **Rama donde se aplicó:** `feat/macos-support`
- **Archivos modificados en `48597a6`:**
  - `config.yaml` (`stt.vad_turn_isolation: true`)
  - `src/config.py` (`AppConfig.stt_vad_turn_isolation`)
  - `src/infrastructure/stt/whisper_adapter.py`
  - `tests/test_whisper_sync.py`
- **Sin cambios:** `src/infrastructure/audio/wasapi_recorder.py` (el problema no estaba en la captura de audio).

---

## 1. Problema Raíz Que Resuelve Este Cambio

Cuando `faster-whisper` recibía un canal completo con `vad_filter=True` y `word_timestamps=False`:
1. Silero VAD eliminaba los silencios largos intermedios (ej. 30s–180s mientras hablaba el otro participante) y **concatenaba** los fragmentos de voz en un único array continuo.
2. Si Whisper generaba un segmento que cruzaba la frontera entre dos fragmentos concatenados (por ejemplo, un carraspeo inicial en `00:05` o una frase previa en `03:17` unidos a una respuesta en `03:19` / `03:45`), `restore_speech_timestamps()` asignaba a toda la frase el timestamp inicial del primer fragmento.
3. Adicionalmente, al re-procesar archivos `.ogg` Opus (48 kHz nativo), `soundfile.read()` entregaba 48 kHz a Whisper sin resamplear a 16 kHz.

### Solución aplicada (`Opción 1`)
- **`_transcribe_isolated_turns()`**: llama a Silero VAD (`get_speech_timestamps`, `threshold=0.40`), agrupa solo pausas breves `<= 1.5s` (tope `28s`), y transcribe **cada turno por separado** (`vad_filter=False`) sumando su `offset_sec = start_sample / 16000.0` real.
- **`_resample_to_16k()`**: re-muestrea automáticamente cualquier audio cuya frecuencia sea distinta de 16,000 Hz (protege re-procesamiento de `.ogg`).
- **`_filter_cross_channel_echo()`**: elimina duplicados evidentes por sangrado acústico entre canales (`±2.5s`, similitud `>= 0.85`, `>= 4` palabras) conservando el canal con mayor RMS real.

---

## 2. Cómo Hacer Rollback (2 Niveles)

### Nivel 1 — Rollback Instantáneo por Configuración (5 segundos, sin Git)
Si en alguna reunión notas que falta texto, se corta alguna frase o quieres volver exactamente al comportamiento anterior en tu máquina instalada:

1. Abre `config.yaml` en la raíz de `Transcriptor` (o en `%LOCALAPPDATA%\Transcriptor\config.yaml` si lo probaste en la versión instalada).
2. Cambia esta línea dentro de la sección `stt:`:
   ```yaml
   vad_turn_isolation: false
   ```
3. Guarda el archivo, cierra **Transcriptor** (`⏹️ Detener y Salir`) y vuelve a abrirlo.
4. En el log (`📋 Logs de Diagnóstico` o `data/transcriptor_service.log`) confirmarás inmediatamente la línea:
   `[STT] Transcribiendo canal 0 ... [beam=5, mode=legacy-vad=True, ...]`

> Con `vad_turn_isolation: false`, `FasterWhisperSTTAdapter` vuelve directamente a la ruta clásica (`model.transcribe(..., vad_filter=True, vad_parameters=dict(threshold=0.25, min_silence_duration_ms=1200, speech_pad_ms=400))`).

### Nivel 2 — Rollback Total en Código (1 comando Git)
Como el fix se aisló en el commit atómico `48597a6`, puedes revertirlo por completo dejando esta guía intacta:

```powershell
cd D:\Transcriptor
git revert 48597a6
.\runtime\python.exe -m unittest discover -s tests -v
```

*(Si necesitas volver a habilitarlo más adelante tras revisar otro caso: basta con poner `vad_turn_isolation: true` en Nivel 1 o revertir el revert en Git).*

---

## 3. Criterios de Validación en Reunión Real (Antes de Pasar a `main` / Paquete Windows)

1. Ninguna intervención aparece adelantada varios minutos sobre su momento real en el audio (revisar especialmente el inicio tras silencios largos y alternancias rápidas entre "Tú" e "Interlocutor").
2. Todas las frases cortas del micrófono (`"Sí"`, `"Vale"`, `"De acuerdo"`) siguen transcribiéndose sin desaparecer.
3. El tiempo de transcripción por reunión se mantiene rápido y estable, sin bucles ni bloqueos.
4. Confirmar explícitamente que `.\runtime\python.exe -m unittest discover -s tests -v` pasa al 100 % antes de generar un nuevo `Transcriptor-Corporativo.zip`.
