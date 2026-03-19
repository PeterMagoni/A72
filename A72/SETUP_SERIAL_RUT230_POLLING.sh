#!/bin/bash
#
# SETUP_SERIAL_RUT230_POLLING.sh — Setup automatico Teledistacco RUT230 SSH Polling
#
# Configura il Raspberry Pi per polling SMS da RUT230 via SSH
# IMPORTANTE: Polling è INTERAMENTE via SSH, non usa seriale locale
#
# Prerequisiti:
#   - Raspberry Pi raggiungibile via SSH
#   - Router RUT230 raggiungibile via SSH da Raspberry
#   - Credenziali: corna/corna (Pi), root/Corna2025 (Router)
#
# Uso:
#   bash SETUP_SERIAL_RUT230_POLLING.sh [RASPBERRY_IP] [RASPBERRY_USER] [ROUTER_IP]
#   bash SETUP_SERIAL_RUT230_POLLING.sh 192.168.6.209 corna 192.168.6.208
#

set -e

# Colori
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

# Parametri
RASPBERRY_IP="${1:-192.168.6.209}"
RASPBERRY_USER="${2:-corna}"
ROUTER_IP="${3:-192.168.6.208}"

# Helper functions
log_header() {
    echo -e "${BLUE}════════════════════════════════════════════════════════════${NC}"
    echo -e "${BLUE}  $1${NC}"
    echo -e "${BLUE}════════════════════════════════════════════════════════════${NC}"
}

log_step() {
    echo -e "${YELLOW}[$1] $2${NC}"
}

log_success() {
    echo -e "${GREEN}✓ $1${NC}"
}

log_error() {
    echo -e "${RED}✗ $1${NC}"
}

log_warn() {
    echo -e "${YELLOW}⚠ $1${NC}"
}

log_info() {
    echo "  $1"
}

# ============================================================================
# HEADER
# ============================================================================
log_header "SETUP RUT230 SSH POLLING (Raspberry Pi)"
echo ""
log_info "Raspberry IP:  $RASPBERRY_IP"
log_info "Raspberry User: $RASPBERRY_USER"
log_info "Router IP:     $ROUTER_IP"
echo ""

# ============================================================================
# 1. VERIFICA CONNESSIONE RASPBERRY
# ============================================================================
log_step "1/7" "Verifica connessione Raspberry..."
if ping -c 1 -W 2 "$RASPBERRY_IP" &> /dev/null; then
    log_success "Raspberry raggiungibile"
else
    log_error "Raspberry NON raggiungibile ($RASPBERRY_IP)"
    exit 1
fi
echo ""

# ============================================================================
# 2. VERIFICA AUTENTICAZIONE INIZIALE
# ============================================================================
log_step "2/7" "Verifica autenticazione SSH al Raspberry..."
if ! ssh -o ConnectTimeout=5 "$RASPBERRY_USER@$RASPBERRY_IP" "echo 'SSH OK'" &> /dev/null; then
    log_error "Impossibile connettersi con SSH come $RASPBERRY_USER@$RASPBERRY_IP"
    log_info "Verificare: username, password, authorized_keys"
    exit 1
fi
log_success "Autenticazione SSH OK"
echo ""

# ============================================================================
# 3. INSTALLA DIPENDENZE
# ============================================================================
log_step "3/7" "Installazione dipendenze Python..."
ssh -o ConnectTimeout=5 "$RASPBERRY_USER@$RASPBERRY_IP" bash << 'EOF_DEPS'
set -e

echo "  Aggiornamento package list..."
sudo apt-get update > /dev/null 2>&1

echo "  Installazione pacchetti..."
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y \
    python3-paramiko \
    python3-yaml \
    python3-flask \
    python3-requests \
    python3-serial \
    sshpass \
    openssh-client \
    > /dev/null 2>&1

echo "  Verifica imports Python..."
python3 -c "import paramiko, yaml, flask, requests; print('    ✓ Tutti i moduli OK')" || {
    echo "    ✗ Errore import"
    exit 1
}
EOF_DEPS

if [ $? -eq 0 ]; then
    log_success "Dipendenze installate"
else
    log_error "Errore installazione dipendenze"
    exit 1
fi
echo ""

# ============================================================================
# 4. TEST SSH AL ROUTER
# ============================================================================
log_step "4/7" "Test SSH verso Router RUT230 ($ROUTER_IP)..."
TEST_SSH=$(ssh -o ConnectTimeout=5 "$RASPBERRY_USER@$RASPBERRY_IP" \
    "sshpass -p 'Corna2025' ssh -o ConnectTimeout=5 -o StrictHostKeyChecking=no root@$ROUTER_IP 'echo OK' 2>&1" 2>&1 || true)

if echo "$TEST_SSH" | grep -q "OK"; then
    log_success "SSH verso router funziona"
else
    log_warn "SSH verso router potrebbe non funzionare"
    log_info "Verifica: SSH abilitato, password 'Corna2025', porta 22 accessibile"
fi
echo ""

# ============================================================================
# 5. VERIFICA CONFIGURAZIONE YAML
# ============================================================================
log_step "5/7" "Verifica configurazione YAML..."
ssh -o ConnectTimeout=5 "$RASPBERRY_USER@$RASPBERRY_IP" bash << 'EOF_YAML'
set -e

TELEDISTACCO_DIR="/home/corna/teledistacco"
CONFIG_FILE="teledistacco_config_rut230_ssh_poll.yaml"

if [ ! -d "$TELEDISTACCO_DIR" ]; then
    echo "    ✗ Directory non trovata: $TELEDISTACCO_DIR"
    exit 1
fi

cd "$TELEDISTACCO_DIR"

if [ ! -f "$CONFIG_FILE" ]; then
    echo "    ✗ File config non trovato: $CONFIG_FILE"
    exit 1
fi

echo "    File: $CONFIG_FILE OK"

# Verifica modem_type
MODEM_TYPE=$(grep "^modem_type:" "$CONFIG_FILE" | head -1 | cut -d'"' -f2 || echo "")
if [ "$MODEM_TYPE" != "teltonika_ssh_poll" ]; then
    echo "    ⚠ modem_type non corretto (atteso: teltonika_ssh_poll, trovato: $MODEM_TYPE)"
    exit 1
fi
echo "    ✓ modem_type: teltonika_ssh_poll"

# Verifica ssh_host
SSH_HOST=$(grep "ssh_host:" "$CONFIG_FILE" | head -1 | cut -d'"' -f2 || echo "")
echo "    ✓ ssh_host: $SSH_HOST"
EOF_YAML

if [ $? -eq 0 ]; then
    log_success "Configurazione YAML OK"
else
    log_error "Errore configurazione YAML"
    exit 1
fi
echo ""

# ============================================================================
# 6. INSTALLA SERVIZIO SYSTEMD
# ============================================================================
log_step "6/7" "Installazione servizio systemd..."
ssh -o ConnectTimeout=5 "$RASPBERRY_USER@$RASPBERRY_IP" bash << 'EOF_SYSTEMD'
set -e

TELEDISTACCO_DIR="/home/corna/teledistacco"

# Verifica che lo script principale esista
if [ ! -f "$TELEDISTACCO_DIR/teledistacco_sms_responder.py" ]; then
    echo "    ✗ Script principale non trovato"
    exit 1
fi

# Crea il file servizio
sudo tee /etc/systemd/system/teledistacco-rut230-sshpoll.service > /dev/null << 'SVCFILE'
[Unit]
Description=Teledistacco RUT230 SSH Poll
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=corna
WorkingDirectory=/home/corna/teledistacco
ExecStart=/usr/bin/python3 /home/corna/teledistacco/teledistacco_sms_responder.py --config /home/corna/teledistacco/teledistacco_config_rut230_ssh_poll.yaml
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
SVCFILE

# Reload systemd
sudo systemctl daemon-reload
sudo systemctl enable teledistacco-rut230-sshpoll.service
echo "    ✓ Servizio creato e abilitato"
EOF_SYSTEMD

if [ $? -eq 0 ]; then
    log_success "Servizio systemd installato"
else
    log_error "Errore installazione servizio"
    exit 1
fi
echo ""

# ============================================================================
# 7. AVVIA E VERIFICA SERVIZIO
# ============================================================================
log_step "7/7" "Avvio servizio..."
ssh -o ConnectTimeout=5 "$RASPBERRY_USER@$RASPBERRY_IP" bash << 'EOF_START'
set -e

# Avvia il servizio
sudo systemctl restart teledistacco-rut230-sshpoll.service
sleep 3

# Verifica che sia attivo
STATUS=$(sudo systemctl is-active teledistacco-rut230-sshpoll.service 2>/dev/null || echo "inactive")

if [ "$STATUS" = "active" ]; then
    echo "    ✓ Servizio ACTIVE (running)"
else
    echo "    ✗ Servizio stato: $STATUS"
    echo ""
    echo "    Log recenti:"
    sudo journalctl -u teledistacco-rut230-sshpoll.service --no-pager -n 15 | sed 's/^/      /'
    exit 1
fi

# Verifica porta 5000
if ss -tlnp 2>/dev/null | grep -q ':5000'; then
    echo "    ✓ Webhook Flask in ascolto su :5000"
else
    echo "    ⚠ Webhook Flask non trovato su :5000 (attendi 5 secondi e riprova)"
fi
EOF_START

if [ $? -eq 0 ]; then
    log_success "Servizio avviato correttamente"
else
    log_error "Errore avvio servizio"
    exit 1
fi
echo ""

# ============================================================================
# CONCLUSIONE
# ============================================================================
log_header "SETUP COMPLETATO ✓"
echo ""
log_success "Raspberry Pi configurato per RUT230 SSH polling"
echo ""
echo "PROSSIMI PASSI:"
echo ""
echo "  1️⃣  Monitora i log in tempo reale:"
echo "     ssh $RASPBERRY_USER@$RASPBERRY_IP 'sudo journalctl -u teledistacco-rut230-sshpoll.service -f'"
echo ""
echo "  2️⃣  Configura SMS Gateway sul router RUT230:"
echo "     - Accedi a http://$ROUTER_IP:8080"
echo "     - Services > SMS Gateway > Forward to HTTP"
echo "     - URL: http://$RASPBERRY_IP:5000/sms/webhook"
echo "     - Method: POST"
echo "     - [Enable/Save]"
echo ""
echo "  3️⃣  Test SMS dal telefono autorizzato:"
echo "     - Invia: 'utenza IT001Eufficio stato Input - Output'"
echo "     - Attendi risposta SMS entro 15-20 secondi"
echo ""
echo "  4️⃣  Recupera audit log:"
echo "     scp $RASPBERRY_USER@$RASPBERRY_IP:/home/$RASPBERRY_USER/teledistacco/teledistacco_audit* ."
echo ""
