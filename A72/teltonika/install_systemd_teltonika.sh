#!/usr/bin/env bash
set -euo pipefail

SERVICE_NAME="teledistacco-teltonika.service"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC_SERVICE="${ROOT_DIR}/teltonika/${SERVICE_NAME}"
DST_SERVICE="/etc/systemd/system/${SERVICE_NAME}"

echo "[1/6] Stop eventuale servizio"
sudo systemctl stop "${SERVICE_NAME}" 2>/dev/null || true

echo "[2/6] Copia unit file"
sudo cp "${SRC_SERVICE}" "${DST_SERVICE}"
sudo chmod 644 "${DST_SERVICE}"

echo "[3/6] Verifica unit"
sudo systemd-analyze verify "${DST_SERVICE}"

echo "[4/6] Reload + enable"
sudo systemctl daemon-reload
sudo systemctl enable "${SERVICE_NAME}"

echo "[5/6] Restart"
sudo systemctl restart "${SERVICE_NAME}"

echo "[6/6] Stato"
sudo systemctl status "${SERVICE_NAME}" --no-pager -l
