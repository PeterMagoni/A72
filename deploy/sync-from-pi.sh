#!/bin/bash
# ============================================================
# Sync dati dal Raspberry Pi al PC per analisi
# ============================================================
# Uso dal PC (Git Bash / WSL):
#   ./deploy/sync-from-pi.sh [IP_PI]
#
# Cosa fa:
#   1. Scarica solar_monitor.db dal Pi
#   2. Scarica i JSON recenti (ultimi 7 giorni)
#   3. Puoi poi lanciare solar_performance.py sul PC
# ============================================================

PI_HOST="${1:-corna@192.168.6.207}"
PI_DIR="/home/pi/corna_monitoring"
LOCAL_DIR="$(dirname "$0")/.."

echo "============================================================"
echo "  SYNC dati da Raspberry Pi -> PC"
echo "  Host: $PI_HOST"
echo "============================================================"

# 1. Database SQLite
echo ""
echo "[1/3] Scaricamento database..."
scp "$PI_HOST:$PI_DIR/solar_monitor.db" "$LOCAL_DIR/solar_monitor.db"
echo "  solar_monitor.db scaricato"

# 2. JSON recenti (ultimi 7 giorni)
echo ""
echo "[2/3] Scaricamento JSON recenti (7 giorni)..."
ssh "$PI_HOST" "find $PI_DIR/letture -name '*.json' -mtime -7" | while read f; do
    fname=$(basename "$f")
    if [ ! -f "$LOCAL_DIR/letture/$fname" ]; then
        scp "$PI_HOST:$f" "$LOCAL_DIR/letture/$fname"
    fi
done
echo "  JSON sincronizzati"

# 3. Timestamp
echo ""
echo "[3/3] Verifica..."
DB_ROWS=$(sqlite3 "$LOCAL_DIR/solar_monitor.db" "SELECT COUNT(*) FROM power_logs" 2>/dev/null || echo "?")
JSON_COUNT=$(ls "$LOCAL_DIR/letture/"*.json 2>/dev/null | wc -l)
echo "  DB: $DB_ROWS record"
echo "  JSON: $JSON_COUNT file"

echo ""
echo "============================================================"
echo "  Sync completato! Ora puoi lanciare:"
echo "  python solar_performance.py --days 7"
echo "============================================================"
