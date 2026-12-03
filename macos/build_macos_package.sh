#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# Transcriptor Local — Empaquetador Offline para macOS Apple Silicon (arm64)
# ==============================================================================
# Uso:
#   ./macos/build_macos_package.sh [--skip-model] [--output-dir dist]
# ==============================================================================

SKIP_MODEL=false
OUTPUT_DIR="dist"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --skip-model)
      SKIP_MODEL=true
      shift
      ;;
    --output-dir)
      OUTPUT_DIR="$2"
      shift 2
      ;;
    *)
      echo "[ERROR] Argumento desconocido: $1" >&2
      exit 1
      ;;
  esac
done

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "[ERROR] Este script debe ejecutarse en macOS (Apple Silicon arm64)." >&2
  exit 1
fi

ARCH="$(uname -m)"
if [[ "$ARCH" != "arm64" ]]; then
  echo "[!] Aviso: arquitectura del host es '$ARCH'; compilando cruzado para target arm64-apple-macos14.2."
fi

DIST_ROOT="${REPO_ROOT}/${OUTPUT_DIR}"
STAGE_DIR="${DIST_ROOT}/Transcriptor-macOS-arm64"
APP_BUNDLE="${STAGE_DIR}/Transcriptor.app"
CONTENTS_DIR="${APP_BUNDLE}/Contents"
MACOS_DIR="${CONTENTS_DIR}/MacOS"
RESOURCES_DIR="${CONTENTS_DIR}/Resources"
BIN_DIR="${RESOURCES_DIR}/bin"
RUNTIME_DIR="${RESOURCES_DIR}/runtime"
APP_DIR="${RESOURCES_DIR}/app"
ZIP_PATH="${DIST_ROOT}/Transcriptor-macOS-arm64.zip"

rm -rf "$STAGE_DIR" "$ZIP_PATH"
mkdir -p "$MACOS_DIR" "$BIN_DIR" "$RUNTIME_DIR" "$APP_DIR"

echo "==================================================================="
echo "  TRANSCRIPTOR LOCAL — BUILD OFFLINE macOS (Apple Silicon arm64)"
echo "==================================================================="

echo "[1/7] Compilando helper Core Audio Process Tap (Swift arm64)..."
swiftc -O -target arm64-apple-macos14.2 \
  -framework CoreAudio \
  -framework AVFoundation \
  -framework AudioToolbox \
  -framework Foundation \
  "${REPO_ROOT}/macos/audio-tap/main.swift" \
  -o "${BIN_DIR}/transcriptor-audio-tap"
chmod +x "${BIN_DIR}/transcriptor-audio-tap"

echo "[2/7] Compilando launcher nativo Mach-O para Transcriptor.app..."
swiftc -O -target arm64-apple-macos14.2 \
  -framework Foundation \
  "${REPO_ROOT}/macos/launcher/main.swift" \
  -o "${MACOS_DIR}/Transcriptor"
chmod +x "${MACOS_DIR}/Transcriptor"

echo "[3/7] Descargando runtime portable python-build-standalone (Python 3.12 arm64)..."
PYTHON_TAR_URL="$(python3 - <<'PY'
import json
import os
import re
import urllib.request

api_url = "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest"
req = urllib.request.Request(api_url, headers={"Accept": "application/vnd.github+json", "User-Agent": "transcriptor-builder"})
token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
if token:
    req.add_header("Authorization", f"Bearer {token}")

with urllib.request.urlopen(req, timeout=30) as resp:
    release = json.loads(resp.read().decode("utf-8"))

pattern = re.compile(r"^cpython-3\.12\.\d+\+.*-aarch64-apple-darwin-install_only_stripped\.tar\.gz$")
for asset in release.get("assets", []):
    name = asset.get("name", "")
    if pattern.match(name):
        print(asset["browser_download_url"])
        raise SystemExit(0)

raise SystemExit("No se encontró asset Python 3.12 aarch64-apple-darwin-install_only_stripped.tar.gz")
PY
)"

echo "    Asset seleccionado: ${PYTHON_TAR_URL}"
TMP_TAR="${DIST_ROOT}/python-standalone.tar.gz"
curl -fsSL "$PYTHON_TAR_URL" -o "$TMP_TAR"
tar -xzf "$TMP_TAR" -C "$RUNTIME_DIR" --strip-components=1
rm -f "$TMP_TAR"

RUNTIME_PY="${RUNTIME_DIR}/bin/python3"
"$RUNTIME_PY" --version

echo "[4/7] Instalando dependencias macOS arm64 en el runtime embebido..."
"$RUNTIME_PY" -m pip install --no-cache-dir --upgrade pip
"$RUNTIME_PY" -m pip install --no-cache-dir -r "${REPO_ROOT}/requirements-macos.txt"

echo "[5/7] Copiando código fuente y metadatos del bundle..."
cp "${REPO_ROOT}/macos/bundle/Info.plist" "${CONTENTS_DIR}/Info.plist"
cp "${REPO_ROOT}/main.py" "${APP_DIR}/main.py"
cp "${REPO_ROOT}/config.yaml" "${APP_DIR}/config.yaml"
cp "${REPO_ROOT}/requirements-macos.txt" "${APP_DIR}/requirements-macos.txt"
rsync -a --exclude="__pycache__" --exclude="*.pyc" "${REPO_ROOT}/src/" "${APP_DIR}/src/"

# Incluir fuente Swift dentro del bundle para habilitar fallback Opción B (compilación local sin cuarentena)
mkdir -p "${APP_DIR}/macos/audio-tap"
cp "${REPO_ROOT}/macos/audio-tap/main.swift" "${APP_DIR}/macos/audio-tap/main.swift"

if [[ "$SKIP_MODEL" == "false" ]]; then
  echo "[6/7] Descargando modelo offline Systran/faster-whisper-small (~464 MB)..."
  MODEL_DIR="${APP_DIR}/models/faster-whisper-small"
  mkdir -p "$MODEL_DIR"
  HF_BASE="https://huggingface.co/Systran/faster-whisper-small/resolve/main"
  for fname in config.json model.bin tokenizer.json vocabulary.txt; do
    echo "    Descargando ${fname}..."
    curl -fsSL "${HF_BASE}/${fname}" -o "${MODEL_DIR}/${fname}"
  done
else
  echo "[6/7] --skip-model activo: omitiendo descarga del modelo Whisper."
fi

echo "[7/7] Aplicando firma ad-hoc, scripts de instalación y creando ZIP portable..."
cp "${REPO_ROOT}/macos/instalar_mac.command" "${STAGE_DIR}/instalar_mac.command"
cp "${REPO_ROOT}/macos/desinstalar_mac.command" "${STAGE_DIR}/desinstalar_mac.command"
if [[ -f "${REPO_ROOT}/macos/GUIA_PRUEBAS_MAC.md" ]]; then
  cp "${REPO_ROOT}/macos/GUIA_PRUEBAS_MAC.md" "${STAGE_DIR}/GUIA_PRUEBAS_MAC.md"
fi
chmod +x "${STAGE_DIR}/instalar_mac.command" "${STAGE_DIR}/desinstalar_mac.command"

codesign --force --deep --sign - "$APP_BUNDLE" || true

# Usar ditto para preservar symlinks de frameworks/dylibs del runtime Python y metadatos del .app
ditto -c -k --sequesterRsrc --keepParent "$STAGE_DIR" "$ZIP_PATH"

echo "==================================================================="
echo "  [OK] Paquete macOS generado en: ${ZIP_PATH}"
ls -lh "$ZIP_PATH"
echo "==================================================================="
