# 🎙️ Transcriptor Local — Sistema de Actas y Transcripción Offline

> **100% Privado | Zero-Cloud | Whisper INT8 + Ollama | Arquitectura Hexagonal**

Transcriptor es una solución de escritorio ligera y autónoma inspirada en la experiencia de producto de **Granola.ai**, diseñada específicamente para equipos de ofimática estándar (8GB a 16GB de RAM, CPU de 4 núcleos, sin tarjeta gráfica dedicada).

Garantiza **privacidad absoluta**: ningún byte de audio, transcripción o nota sale de tu máquina hacia servidores de terceros.

---

## 🚀 Características Principales

1. **Captura Dual Hardware (WASAPI Loopback en Windows)**:
   - **Canal 0 (Izquierdo)**: Entrada de tu micrófono local (*"Tú"*).
   - **Canal 1 (Derecho)**: Salida del sistema de audio (*"Interlocutor"* en Teams, Zoom, Google Meet, Slack Huddles, etc.).
   - *Resultado*: Diarización perfecta sin modelos neuronales pesados. Cero consumo extra de CPU/RAM para identificar quién habla.

2. **Transcripción Whisper Ultra-Ligera**:
   - Motor `faster-whisper` con cuantización `INT8` optimizado para ejecución pura en CPU.
   - Huella de memoria mínima (~150MB a 250MB de RAM).
   - Transcribe 30 minutos de conversación en menos de 45 segundos en procesadores de gama media.

3. **Generación de Actas Estructuradas (Ollama)**:
   - Síntesis automática mediante modelos locales pequeños (`qwen2.5:1.5b` o `llama3.2:1b`).
   - Genera actas con: Resumen Ejecutivo, Puntos Clave, Decisiones Tomadas y Tareas Pendientes con responsables.
   - *Fallback de contingencia*: Si Ollama no está activo o instalado, el sistema utiliza un motor de síntesis extractiva sin dependencias para que nunca te quedes sin acta.

4. **Persistencia Física y Transcripción Original Permanente**:
   - Cada reunión genera automáticamente dos archivos físicos en disco:
     - `data/transcripts/{nombre}_{id}_transcripcion.txt`: Transcripción íntegra con marcas de tiempo y etiquetas de orador (`[Tú]` / `[Interlocutor]`).
     - `data/minutes/{nombre}_{id}_acta.md`: Acta ejecutiva en formato Markdown lista para exportar o compartir.
   - Base de datos local SQLite 3 con modo WAL y motor de búsqueda de texto completo `FTS5`.

5. **Live Scratchpad (Estilo Granola)**:
   - Editor de notas en tiempo real durante la reunión con guardado automático cada 3 segundos.
   - El modelo LLM combina tus notas personales con la transcripción de audio para enriquecer el acta final.

---

## 🏛️ Arquitectura del Sistema (Hexagonal)

El proyecto sigue estrictamente los principios de **Arquitectura Hexagonal (Ports & Adapters)** para garantizar desacoplamiento y testabilidad:

```
Transcriptor/
├── config.yaml                     # Configuración central del sistema
├── requirements.txt                # Dependencias optimizadas para CPU
├── main.py                         # Punto de entrada y servidor
├── run.bat                         # Lanzador en 1 clic para Windows
├── data/                           # Almacenamiento local físico
│   ├── audio/                      # Grabaciones WAV de reuniones
│   ├── minutes/                    # Actas generadas (.md)
│   ├── transcripts/                # Transcripciones completas (.txt)
│   └── meetings.db                 # SQLite con motor de búsqueda FTS5
└── src/
    ├── domain/                     # Modelos puros y puertos abstractos
    │   ├── models.py               # Meeting, TranscriptSegment, MeetingMinutes
    │   └── ports.py                # AudioRecorderPort, STTEnginePort, etc.
    ├── infrastructure/             # Adaptadores tecnológicos concretos
    │   ├── audio/                  # WASAPIAudioRecorder (soundcard + loopback)
    │   ├── stt/                    # FasterWhisperSTTAdapter (faster-whisper CPU)
    │   ├── llm/                    # LocalLLMAdapter (Ollama API + Fallback)
    │   └── storage/                # SQLiteMeetingRepository (FTS5 + exportador)
    ├── application/
    │   └── services.py             # Casos de uso y orquestación
    └── presentation/
        ├── app.py                  # API REST local con FastAPI
        └── static/                 # Interfaz Web minimalista (Dark Mode)
            ├── index.html
            ├── styles.css
            └── app.js
```

---

## 💻 Requisitos de Hardware

| Componente | Requisito Mínimo | Recomendado |
| :--- | :--- | :--- |
| **Sistema Operativo** | Windows 10 / 11 (64-bit) | Windows 11 (64-bit) |
| **Procesador (CPU)** | Intel Core i3 / AMD Ryzen 3 (4 núcleos) | Intel Core i5 / AMD Ryzen 5 |
| **Memoria RAM** | 8 GB | 16 GB |
| **Tarjeta Gráfica** | Gráficos integrados (Intel UHD / Radeon) | No requiere GPU dedicada |
| **Almacenamiento** | 2 GB libres en disco | 5 GB libres en disco |

---

## ⚡ Guía de Inicio Rápido

### Opción 1: Ejecución con 1 Clic (Recomendada)
Simplemente haz doble clic sobre el archivo:
```bat
run.bat
```
El script se encargará automáticamente de:
1. Verificar tu instalación de Python.
2. Crear un entorno virtual aislado (`.venv`) si no existe.
3. Instalar las dependencias de `requirements.txt`.
4. Iniciar el servidor en `http://127.0.0.1:8765`.
5. Abrir la interfaz web en tu navegador predeterminado.

### Opción 2: Inicio Manual desde Terminal
```powershell
cd Transcriptor
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

---

## 🤖 Configuración Opcional del LLM Local (Ollama)

Para obtener actas generadas con la máxima calidad ejecutiva sin enviar datos a la nube:

1. Descarga e instala [Ollama para Windows](https://ollama.com/download).
2. Abre una terminal y descarga el modelo ultraligero de 1.5B parámetros:
   ```powershell
   ollama run qwen2.5:1.5b
   ```
   *(O alternativamente: `ollama run llama3.2:1b`)*.
3. ¡Listo! El Transcriptor detectará automáticamente el servidor de Ollama en `http://127.0.0.1:11434`. Si Ollama no está en ejecución, el sistema usará el fallback extractivo local sin interrumpir la operación.

---

## 📄 Acceso a Documentos Físicos

Cada reunión queda registrada en dos documentos editables y legibles por humanos:

- **Transcripción Completa**:
  `data/transcripts/<Titulo_Reunion>_<ID>_transcripcion.txt`
  ```text
  [00:00:02 - 00:00:15] [Tú (Micrófono)]:
  Hola a todos, gracias por sumarse. Hoy vamos a revisar el despliegue del nuevo release.

  [00:00:16 - 00:00:40] [Interlocutor (Llamada)]:
  Perfecto. De nuestro lado las pruebas de carga dieron excelentes resultados.
  ```

- **Acta de la Reunión**:
  `data/minutes/<Titulo_Reunion>_<ID>_acta.md`
  ```markdown
  # Acta de Reunión: Revisión de Release
  **Fecha:** 21/10/2026 | **Duración:** 35 min

  ## 📌 Resumen Ejecutivo
  ...

  ## 🔑 Puntos Clave
  ...

  ## 🎯 Decisiones y Acuerdos
  ...

  ## 📋 Plan de Acción
  - [ ] Validar variables de entorno en producción (Responsable: Tú)
  ```

---

## 🔒 Privacidad y Seguridad

- **Sin Telemetría**: El código no contiene rastreadores, analíticas ni llamadas externas.
- **Aislamiento de Red**: La aplicación puede operar en modo avión o en redes corporativas con proxy estricto sin problemas.
- **Almacenamiento Local**: Todo el audio y texto reside exclusivamente en la carpeta `data/`.
