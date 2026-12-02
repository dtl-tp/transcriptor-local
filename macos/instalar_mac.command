#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# Transcriptor Local — Instalador macOS Apple Silicon (Opción A + Fallback B)
# ==============================================================================
# Opción A (default): Instala Transcriptor.app en ~/Applications y limpia
#                     el atributo com.apple.quarantine.
# Opción B (fallback): Si MDM/Gatekeeper bloquea el .app o se pasa --local-build,
#                      prepara ~/Library/Application Support/Transcriptor/app,
#                      compila el helper Swift localmente (cero cuarentena) y
#                      crea el lanzador "Iniciar Transcriptor.command" en Escritorio.
# ==============================================================================

FORCE_LOCAL_BUILD=false
for arg in "$@"; do
  case "$arg" in
    --local-build|--fallback)
      FORCE_LOCAL_BUILD=true
      ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SOURCE_APP="${SCRIPT_DIR}/Transcriptor.app"
DEST_APPS_DIR="${HOME}/Applications"
DEST_APP="${DEST_APPS_DIR}/Transcriptor.app"
SUPPORT_DIR="${HOME}/Library/Application Support/Transcriptor"
DATA_DIR="${SUPPORT_DIR}/data"
FALLBACK_APP_DIR="${SUPPORT_DIR}/app"
DESKTOP_LAUNCHER="${HOME}/Desktop/Iniciar Transcriptor.command"

echo "==================================================================="
echo "  INSTALADOR TRANSCRIPTOR LOCAL — macOS Apple Silicon (Offline)"
echo "==================================================================="
echo ""

ARCH="$(uname -m)"
if [[ "$ARCH" != "arm64" ]]; then
  echo "[ERROR] Esta versión está compilada exclusivamente para Apple Silicon (M1/M2/M3/M4)."
  echo "        Arquitectura detectada: $ARCH"
  exit 1
fi

MACOS_VER="$(sw_vers -productVersion 2>/dev/null || echo '0.0')"
echo "[*] Hardware verificado: Apple Silicon ($ARCH) | macOS $MACOS_VER"

echo "[*] Deteniendo instancias previas de Transcriptor..."
pkill -f "Transcriptor.*/main\.py" >/dev/null 2>&1 || true
sleep 0.5

mkdir -p "$DATA_DIR"

install_option_b_fallback() {
  echo ""
  echo "[*] Activando Opción B (modo local sin bloqueos de Gatekeeper/MDM)..."
  rm -rf "$FALLBACK_APP_DIR"
  mkdir -p "$FALLBACK_APP_DIR"

  if [[ -d "${SOURCE_APP}/Contents/Resources/app" ]]; then
    rsync -a "${SOURCE_APP}/Contents/Resources/app/" "${FALLBACK_APP_DIR}/"
  else
    # Si se ejecuta desde el código fuente clonado
    REPO_CANDIDATE="$(cd "${SCRIPT_DIR}/.." && pwd)"
    rsync -a --exclude=".git" --exclude="__pycache__" --exclude="dist" "${REPO_CANDIDATE}/" "${FALLBACK_APP_DIR}/"
  fi

  local PY_EXEC=""
  if [[ -x "${SOURCE_APP}/Contents/Resources/runtime/bin/python3" ]] && \
     "${SOURCE_APP}/Contents/Resources/runtime/bin/python3" --version >/dev/null 2>&1; then
    rsync -a "${SOURCE_APP}/Contents/Resources/runtime/" "${SUPPORT_DIR}/runtime/"
    PY_EXEC="${SUPPORT_DIR}/runtime/bin/python3"
  elif command -v python3 >/dev/null 2>&1; then
    echo "[*] Creando entorno virtual local con python3 del sistema..."
    python3 -m venv "${SUPPORT_DIR}/.venv"
    PY_EXEC="${SUPPORT_DIR}/.venv/bin/python3"
    if [[ -f "${FALLBACK_APP_DIR}/requirements-macos.txt" ]]; then
      "$PY_EXEC" -m pip install --upgrade pip
      "$PY_EXEC" -m pip install -r "${FALLBACK_APP_DIR}/requirements-macos.txt"
    fi
  else
    echo "[ERROR] No se encontró python3 utilizable para la Opción B." >&2
    exit 1
  fi

  local LOCAL_TAP_BIN="${DATA_DIR}/bin/transcriptor-audio-tap"
  mkdir -p "${DATA_DIR}/bin"
  local SWIFT_SRC="${FALLBACK_APP_DIR}/macos/audio-tap/main.swift"
  if command -v swiftc >/dev/null 2>&1 && [[ -f "$SWIFT_SRC" ]]; then
    echo "[*] Compilando helper Core Audio Tap localmente (sin cuarentena)..."
    swiftc -O -target arm64-apple-macos14.2 \
      -framework CoreAudio -framework AVFoundation -framework AudioToolbox -framework Foundation \
      "$SWIFT_SRC" -o "$LOCAL_TAP_BIN"
    chmod +x "$LOCAL_TAP_BIN"
  elif [[ -x "${SOURCE_APP}/Contents/Resources/bin/transcriptor-audio-tap" ]]; then
    cp "${SOURCE_APP}/Contents/Resources/bin/transcriptor-audio-tap" "$LOCAL_TAP_BIN"
    xattr -d com.apple.quarantine "$LOCAL_TAP_BIN" >/dev/null 2>&1 || true
    chmod +x "$LOCAL_TAP_BIN"
  fi

  cat > "$DESKTOP_LAUNCHER" <<EOF
#!/usr/bin/env bash
set -euo pipefail
export TRANSCRIPTOR_DATA_DIR="${DATA_DIR}"
export TRANSCRIPTOR_AUDIO_TAP_BIN="${LOCAL_TAP_BIN}"
export PYTHONUTF8=1
export PYTHONDONTWRITEBYTECODE=1
cd "${FALLBACK_APP_DIR}"
exec "${PY_EXEC}" "${FALLBACK_APP_DIR}/main.py"
EOF
  chmod +x "$DESKTOP_LAUNCHER"

  echo ""
  echo "==================================================================="
  echo "  [OK] INSTALACIÓN OPCIÓN B COMPLETADA"
  echo "==================================================================="
  echo "1. Ejecutá doble clic en tu Escritorio sobre:"
  echo "     Iniciar Transcriptor.command"
  echo "2. Si macOS pide permiso de Micrófono / Audio del Sistema para Terminal,"
  echo "   aceptalos (son obligatorios para grabar tu voz y la llamada)."
  echo "3. Tus actas, grabaciones y transcripciones se guardan en:"
  echo "     ${DATA_DIR}"
}

if [[ "$FORCE_LOCAL_BUILD" == "true" ]] || [[ ! -d "$SOURCE_APP" ]]; then
  install_option_b_fallback
  exit 0
fi

echo "[*] Instalando Transcriptor.app en ${DEST_APPS_DIR} (Opción A)..."
mkdir -p "$DEST_APPS_DIR"
rm -rf "$DEST_APP"
ditto "$SOURCE_APP" "$DEST_APP"

echo "[*] Retirando atributo de cuarentena (si existe) y verificando firma..."
xattr -dr com.apple.quarantine "$DEST_APP" >/dev/null 2>&1 || true

OPTION_A_OK=true
if ! codesign --verify --deep --strict "$DEST_APP" >/dev/null 2>&1; then
  echo "[!] Aviso: verificación estricta de firma falló (esperado en firma ad-hoc o restricción MDM)."
fi

if ! "${DEST_APP}/Contents/Resources/runtime/bin/python3" --version >/dev/null 2>&1; then
  echo "[!] Bloqueo detectado al ejecutar runtime embebido dentro de Transcriptor.app."
  OPTION_A_OK=false
fi

if [[ "$OPTION_A_OK" == "false" ]]; then
  rm -rf "$DEST_APP"
  install_option_b_fallback
  exit 0
fi

echo ""
echo "==================================================================="
echo "  [OK] INSTALACIÓN OPCIÓN A COMPLETADA EXITOSAMENTE"
echo "==================================================================="
echo "1. Abrí 'Transcriptor.app' desde tu carpeta ~/Applications (o Spotlight)."
echo "   - Si Gatekeeper muestra aviso al abrir una app sin firma comercial:"
echo "     Ajustes del Sistema -> Privacidad y Seguridad -> 'Abrir igualmente'."
echo "   - Si tu MDM corporativo impide abrirla, volvé a ejecutar este instalador así:"
echo "     \"${SCRIPT_DIR}/instalar_mac.command\" --local-build"
echo "2. Al iniciar la primera reunión virtual, aceptá los DOS permisos:"
echo "   - Micrófono"
echo "   - Grabación de pantalla y audio del sistema"
echo "   (Ajustes del Sistema -> Privacidad y Seguridad)"
echo "3. Tus datos persisten fuera de la app en:"
echo "   ${DATA_DIR}"
echo "==================================================================="
