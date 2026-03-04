#!/bin/bash
# ============================================================
# Push codice dal PC al Raspberry Pi
# ============================================================
# Uso (da Git Bash sul PC):
#   ./deploy/push-to-pi.sh [utente@IP_PI]
#
# Copia SOLO il codice sorgente, NON i dati (db, json, venv)
# ============================================================

PI_HOST="${1:-corna@192.168.6.207}"
PI_DIR="/home/pi/corna_monitoring"
LOCAL_DIR="$(cd "$(dirname "$0")/.." && pwd)"

echo "============================================================"
echo "  PUSH codice PC -> Raspberry Pi"
echo "  From: $LOCAL_DIR"
echo "  To:   $PI_HOST:$PI_DIR"
echo "============================================================"

# Crea directory sul Pi se non esiste
ssh "$PI_HOST" "mkdir -p $PI_DIR"

# Sync solo codice sorgente (escludi dati, venv, output)
rsync -avz --progress \
    --exclude='.venv/' \
    --exclude='letture/' \
    --exclude='logs/' \
    --exclude='reports/' \
    --exclude='backups/' \
    --exclude='test_reports/' \
    --exclude='*.db' \
    --exclude='*.db-journal' \
    --exclude='*.xlsx' \
    --exclude='*.png' \
    --exclude='*.json' \
    --exclude='.env' \
    --exclude='__pycache__/' \
    --exclude='.git/' \
    --exclude='*.pyc' \
    --exclude='nul' \
    --exclude='output.txt' \
    --exclude='*.pdf' \
    --exclude='HUAWEI REGISTRI/' \
    --include='config.yaml' \
    --include='.env.example' \
    --include='requirements-pi.txt' \
    "$LOCAL_DIR/" "$PI_HOST:$PI_DIR/"

echo ""
echo "============================================================"
echo "  Push completato!"
echo "  Sul Pi, esegui:  sudo $PI_DIR/deploy/deploy-pi.sh"
echo "============================================================"
