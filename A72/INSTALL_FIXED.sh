#!/bin/bash
set -e

echo "=========================================="
echo "INSTALLAZIONE TELEDISTACCO FIXED"
echo "=========================================="
echo ""

# Colori per output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

RASPBERRY_USER="corna"
RASPBERRY_HOME="/home/$RASPBERRY_USER"
DISTACCO_DIR="$RASPBERRY_HOME/teledistacco"

# 1. Verifica connettività Raspberry
echo -e "${YELLOW}[1/6] Verifica connettività Raspberry...${NC}"
if ping -c 1 -W 2 192.168.6.209 &> /dev/null; then
    echo -e "${GREEN}✓ Raspberry raggiungibile${NC}"
else
    echo -e "${RED}✗ Raspberry NON raggiungibile (192.168.6.209)${NC}"
    exit 1
fi
echo ""

# 2. Backup config originale
echo -e "${YELLOW}[2/6] Backup configurazione originale...${NC}"
ssh corna@192.168.6.209 "cd $DISTACCO_DIR && \
  cp -v teledistacco_sms_responder.py teledistacco_sms_responder.py.backup && \
  cp -v teledistacco_config.yaml teledistacco_config.yaml.backup"
echo -e "${GREEN}✓ Backup completato${NC}"
echo ""

# 3. Copia file FIXED
echo -e "${YELLOW}[3/6] Copia file FIXED...${NC}"
scp teledistacco_sms_responder_FIXED.py corna@192.168.6.209:$DISTACCO_DIR/
scp teledistacco_config_FIXED.yaml corna@192.168.6.209:$DISTACCO_DIR/
echo -e "${GREEN}✓ File copiati${NC}"
echo ""

# 4. Configura systemd
echo -e "${YELLOW}[4/6] Installa servizio systemd...${NC}"
sudo scp teledistacco.service root@192.168.6.209:/etc/systemd/system/
ssh root@192.168.6.209 "systemctl daemon-reload && systemctl enable teledistacco.service"
echo -e "${GREEN}✓ Servizio systemd installato${NC}"
echo ""

# 5. Installa dipendenze (se mancano)
echo -e "${YELLOW}[5/6] Verifica dipendenze Python...${NC}"
ssh corna@192.168.6.209 "python3 -m pip list | grep -E 'Flask|pymodbus|pyyaml|requests' || true"
echo ""
echo -e "${YELLOW}    Installazione dipendenze (opzionale)...${NC}"
ssh corna@192.168.6.209 "pip3 install --break-system-packages Flask pymodbus pyyaml requests werkzeug 2>&1 | tail -5"
echo -e "${GREEN}✓ Dipendenze check completato${NC}"
echo ""

# 6. Start servizio
echo -e "${YELLOW}[6/6] Avvia servizio...${NC}"
ssh root@192.168.6.209 "systemctl start teledistacco.service && sleep 2 && systemctl status teledistacco.service | head -10"
echo ""

# Verifica finale
echo -e "${YELLOW}Verifica finale...${NC}"
if ssh corna@192.168.6.209 "curl -s http://localhost:5000/sms/webhook --connect-timeout 2 &>/dev/null && echo OK || echo FAIL" | grep -q "OK"; then
    echo -e "${GREEN}✓ Webhook risponde su porta 5000${NC}"
else
    echo -e "${YELLOW}⚠ Webhook non risponde yet, attendere qualche secondo...${NC}"
fi

echo ""
echo -e "${GREEN}=========================================="
echo "INSTALLAZIONE COMPLETATA!"
echo "==========================================${NC}"
echo ""
echo "📋 PROSSIMI PASSI:"
echo "  1. Testa invio SMS dal Teltonika"
echo "  2. Monitora log: ssh corna@192.168.6.209 'tail -f teledistacco/teledistacco.log'"
echo "  3. Verifica systemd: systemctl status teledistacco.service"
echo "  4. Recupera audit: scp corna@192.168.6.209:teledistacco/teledistacco_audit.jsonl ."
echo ""
