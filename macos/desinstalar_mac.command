#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# Transcriptor Local — Desinstalador macOS
# ==============================================================================

DEST_APP="${HOME}/Applications/Transcriptor.app"
DESKTOP_LAUNCHER="${HOME}/Desktop/Iniciar Transcriptor.command"
SUPPORT_DIR="${HOME}/Library/Application Support/Transcriptor"
DATA_DIR="${SUPPORT_DIR}/data"

echo "==================================================================="
echo "  DESINSTALADOR — TRANSCRIPTOR LOCAL (macOS)"
echo "==================================================================="

echo "[*] Deteniendo procesos activos..."
pkill -f "Transcriptor.*/main\.py" >/dev/null 2>&1 || true
pkill -f "transcriptor-audio-tap" >/dev/null 2>&1 || true
sleep 0.5

if [[ -d "$DEST_APP" ]]; then
  rm -rf "$DEST_APP"
  echo "[OK] Eliminado ${DEST_APP}"
fi

if [[ -f "$DESKTOP_LAUNCHER" ]]; then
  rm -f "$DESKTOP_LAUNCHER"
  echo "[OK] Eliminado ${DESKTOP_LAUNCHER}"
fi

rm -rf "${SUPPORT_DIR}/app" "${SUPPORT_DIR}/runtime" "${SUPPORT_DIR}/.venv"

if [[ -d "$DATA_DIR" ]]; then
  read -r -p "¿Deseás eliminar también tus actas, audios y transcripciones en ${DATA_DIR}? [s/N]: " RESP
  if [[ "$RESP" =~ ^[sSyY]$ ]]; then
    rm -rf "$SUPPORT_DIR"
    echo "[OK] Datos eliminados."
  else
    echo "[*] Tus actas, audios y transcripciones se conservaron en: ${DATA_DIR}"
  fi
fi

echo "[OK] Desinstalación finalizada."
