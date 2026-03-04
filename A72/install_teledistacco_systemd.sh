#!/usr/bin/env bash
set -euo pipefail

SERVICE_NAME="teledistacco-hilink.service"
SRC_SERVICE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/${SERVICE_NAME}"
DST_SERVICE="/etc/systemd/system/${SERVICE_NAME}"

if [[ ! -f "${SRC_SERVICE}" ]]; then
  echo "ERRORE: unit file non trovato: ${SRC_SERVICE}"
  exit 1
fi

echo "[1/7] Copia unit file in ${DST_SERVICE}"
sudo cp "${SRC_SERVICE}" "${DST_SERVICE}"

echo "[2/7] Permessi unit file"
sudo chmod 644 "${DST_SERVICE}"

echo "[3/7] Verifica sintassi unit"
sudo systemd-analyze verify "${DST_SERVICE}"

echo "[4/7] Reload systemd"
sudo systemctl daemon-reload

echo "[5/7] Abilita avvio automatico"
sudo systemctl enable "${SERVICE_NAME}"

echo "[6/7] Riavvia servizio"
sudo systemctl restart "${SERVICE_NAME}"

echo "[7/7] Stato servizio"
sudo systemctl status "${SERVICE_NAME}" --no-pager -l || true

echo
echo "Comandi utili:"
echo "  sudo systemctl status ${SERVICE_NAME} --no-pager"
echo "  sudo journalctl -u ${SERVICE_NAME} -n 100 --no-pager"
echo "  tail -n 100 /var/log/teledistacco-hilink.log"
