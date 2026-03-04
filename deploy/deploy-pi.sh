#!/bin/bash
# ============================================================
# corna_monitoring - Deploy Script per Raspberry Pi 3B+
# ============================================================
# Uso: scp questo script sul Pi, poi:
#   chmod +x deploy-pi.sh && sudo ./deploy-pi.sh
# ============================================================

set -e

INSTALL_DIR="/home/pi/corna_monitoring"
VENV_DIR="$INSTALL_DIR/.venv"
SERVICE_USER="pi"

echo "============================================================"
echo "  corna_monitoring - Setup Raspberry Pi"
echo "============================================================"

# --- 1. Dipendenze di sistema ---
echo ""
echo "[1/7] Installazione dipendenze di sistema..."
apt-get update -qq
apt-get install -y python3 python3-pip python3-venv git \
    libatlas-base-dev libopenblas-dev \
    python3-numpy python3-pandas

# --- 2. Swap (importante per 1GB RAM) ---
echo ""
echo "[2/7] Configurazione swap (2GB)..."
if grep -q "CONF_SWAPSIZE=100" /etc/dphys-swapfile 2>/dev/null; then
    sed -i 's/CONF_SWAPSIZE=100/CONF_SWAPSIZE=2048/' /etc/dphys-swapfile
    dphys-swapfile setup
    dphys-swapfile swapon
    echo "  Swap aumentato a 2GB"
else
    echo "  Swap gia' configurato"
fi

# --- 3. Directory progetto ---
echo ""
echo "[3/7] Preparazione directory..."
mkdir -p "$INSTALL_DIR"
mkdir -p "$INSTALL_DIR/letture"
mkdir -p "$INSTALL_DIR/logs"
mkdir -p "$INSTALL_DIR/backups"
mkdir -p "$INSTALL_DIR/reports"
chown -R "$SERVICE_USER:$SERVICE_USER" "$INSTALL_DIR"

# --- 4. Virtual environment ---
echo ""
echo "[4/7] Creazione virtual environment..."
if [ ! -d "$VENV_DIR" ]; then
    sudo -u "$SERVICE_USER" python3 -m venv --system-site-packages "$VENV_DIR"
    echo "  venv creato con --system-site-packages (usa numpy/pandas di sistema)"
fi

sudo -u "$SERVICE_USER" "$VENV_DIR/bin/pip" install --upgrade pip wheel 2>/dev/null
sudo -u "$SERVICE_USER" "$VENV_DIR/bin/pip" install -r "$INSTALL_DIR/requirements-pi.txt" 2>&1 | tail -3

# --- 5. File .env ---
echo ""
echo "[5/7] Verifica configurazione..."
if [ ! -f "$INSTALL_DIR/.env" ]; then
    if [ -f "$INSTALL_DIR/.env.example" ]; then
        cp "$INSTALL_DIR/.env.example" "$INSTALL_DIR/.env"
        echo "  .env creato da .env.example — MODIFICA CON LE TUE CREDENZIALI!"
        echo "  nano $INSTALL_DIR/.env"
    fi
else
    echo "  .env gia' presente"
fi

# --- 6. Servizi systemd ---
echo ""
echo "[6/7] Installazione servizi systemd..."

# Servizio principale: polling Modbus
cat > /etc/systemd/system/corna_monitoring.service << 'UNIT'
[Unit]
Description=corna_monitoring PV Monitoring (Modbus Polling)
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=300
StartLimitBurst=5

[Service]
Type=simple
User=pi
WorkingDirectory=/home/pi/corna_monitoring
ExecStart=/home/pi/corna_monitoring/.venv/bin/python test_smartlogger.py 192.168.6.201 10 "10,2,8" --loop --interval 30
Restart=always
RestartSec=30
Environment=PYTHONUNBUFFERED=1

# Limiti memoria (protezione OOM su 1GB RAM)
MemoryMax=400M
MemoryHigh=300M

# Log
StandardOutput=journal
StandardError=journal
SyslogIdentifier=corna_monitoring

[Install]
WantedBy=multi-user.target
UNIT

# Timer: backup DB settimanale
cat > /etc/systemd/system/corna_monitoring-backup.service << 'UNIT'
[Unit]
Description=corna_monitoring DB Backup

[Service]
Type=oneshot
User=pi
ExecStart=/bin/bash -c 'cp /home/pi/corna_monitoring/solar_monitor.db /home/pi/corna_monitoring/backups/solar_monitor_$(date +%%Y%%m%%d).db && find /home/pi/corna_monitoring/backups -name "*.db" -mtime +30 -delete'
UNIT

cat > /etc/systemd/system/corna_monitoring-backup.timer << 'UNIT'
[Unit]
Description=corna_monitoring Weekly DB Backup

[Timer]
OnCalendar=Sun 03:00
Persistent=true

[Install]
WantedBy=timers.target
UNIT

# Timer: pulizia JSON vecchi (>90 giorni)
cat > /etc/systemd/system/corna_monitoring-cleanup.service << 'UNIT'
[Unit]
Description=corna_monitoring JSON Cleanup

[Service]
Type=oneshot
User=pi
ExecStart=/bin/bash -c 'find /home/pi/corna_monitoring/letture -name "*.json" -mtime +90 -delete && echo "Cleanup completato: $(date)"'
UNIT

cat > /etc/systemd/system/corna_monitoring-cleanup.timer << 'UNIT'
[Unit]
Description=corna_monitoring Daily JSON Cleanup

[Timer]
OnCalendar=daily
Persistent=true

[Install]
WantedBy=timers.target
UNIT

systemctl daemon-reload
systemctl enable corna_monitoring.service
systemctl enable corna_monitoring-backup.timer
systemctl enable corna_monitoring-cleanup.timer

echo "  Servizi installati (non ancora avviati)"

# --- 7. Test connettivita' ---
echo ""
echo "[7/7] Test connettivita'..."
if ping -c 1 -W 2 192.168.6.201 > /dev/null 2>&1; then
    echo "  SmartLogger 192.168.6.201: RAGGIUNGIBILE"
else
    echo "  SmartLogger 192.168.6.201: NON RAGGIUNGIBILE"
    echo "  Verifica che il Pi sia sulla subnet 192.168.6.x"
    echo "  Potrebbe servire: sudo nmcli con mod 'Wired connection 1' ipv4.addresses 192.168.6.100/24 ipv4.method manual"
fi

echo ""
echo "============================================================"
echo "  SETUP COMPLETATO!"
echo "============================================================"
echo ""
echo "  Prossimi passi:"
echo "  1. Copia il codice:    rsync -avz --exclude='.venv' ... pi@<IP>:$INSTALL_DIR/"
echo "  2. Configura .env:     nano $INSTALL_DIR/.env"
echo "  3. Test manuale:       sudo -u pi $VENV_DIR/bin/python $INSTALL_DIR/test_smartlogger.py 192.168.6.201 10 '10,2,8'"
echo "  4. Avvia il servizio:  sudo systemctl start corna_monitoring"
echo "  5. Verifica:           sudo journalctl -u corna_monitoring -f"
echo ""
echo "  Comandi utili:"
echo "  - Status:    sudo systemctl status corna_monitoring"
echo "  - Log:       sudo journalctl -u corna_monitoring --since '1 hour ago'"
echo "  - Stop:      sudo systemctl stop corna_monitoring"
echo "  - Restart:   sudo systemctl restart corna_monitoring"
echo ""
