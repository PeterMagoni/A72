# Guida Deploy Teledistacco su Raspberry Pi

## Riepilogo Sessione 4 Marzo 2026

### Cosa è stato fatto (dal PC)

1. **File caricati sul Pi** via SFTP (paramiko) in `/home/pi/teledistacco/`:
   - `teledistacco_sms_responder.py` (55 KB, ~1408 righe) — responder principale
   - `teledistacco_config.yaml` (3.6 KB) — configurazione completa
   - `requirements.txt` — lista dipendenze

2. **Verifiche completate**:
   - Pi raggiungibile: `pi@192.168.6.207`, password `solar@net`
   - Python 3.9.2 presente
   - Pacchetti di sistema già installati: `flask 1.1.2`, `requests 2.25.1`, `pymodbus 2.1.0`, `RPi.GPIO`, `PyYAML` (come `yaml`)
   - Smoke test `import teledistacco_sms_responder` → **OK**

3. **Problema riscontrato**:
   - Il servizio systemd gira come `User=root`, e `yaml` non era trovato da root
   - `pip3 install` bloccato su compilazione pymodbus 3.x (armv6l troppo lento)
   - **Da risolvere manualmente** (vedi sotto)

### Cosa resta da fare (manualmente sul Pi)

- Risolvere import `yaml` per root
- Creare/attivare il servizio systemd
- Verificare Flask in ascolto su porta 5000
- Testare SMS end-to-end

---

## Guida Passo-Passo: Deploy Manuale

### Prerequisiti

| Componente | Valore |
|---|---|
| Raspberry Pi | Qualsiasi (Zero, 3, 4, 5) con Raspbian/Debian |
| IP Pi | 192.168.6.207 (o altro, modificare config) |
| IP Router Teltonika | 192.168.6.208 |
| Utente Pi | `pi` |
| Scheda I/O | Iono Pi (GPIO 17 = relè, GPIO 16 = feedback) |

### STEP 0: Accesso al Pi

```bash
ssh pi@192.168.6.207
# password: solar@net
```

### STEP 1: Creare la directory di lavoro

```bash
mkdir -p /home/pi/teledistacco
cd /home/pi/teledistacco
```

### STEP 2: Copiare i file (dal PC Windows)

Dal PC, apri PowerShell:

```powershell
# Opzione A: scp (ti chiede la password)
scp A72\teledistacco_sms_responder.py pi@192.168.6.207:/home/pi/teledistacco/
scp A72\teledistacco_config.yaml pi@192.168.6.207:/home/pi/teledistacco/
scp A72\requirements.txt pi@192.168.6.207:/home/pi/teledistacco/

# Opzione B: WinSCP (GUI drag & drop)
```

### STEP 3: Verificare i file sul Pi

```bash
ls -la /home/pi/teledistacco/
# Dovresti vedere:
# teledistacco_sms_responder.py  (~55 KB)
# teledistacco_config.yaml       (~3.6 KB)
# requirements.txt
```

### STEP 4: Installare le dipendenze Python

```bash
# Controlla cosa c'è già
python3 -c "import flask; print('flask', flask.__version__)"
python3 -c "import yaml; print('yaml OK')"
python3 -c "import requests; print('requests', requests.__version__)"
python3 -c "import RPi.GPIO; print('RPi.GPIO OK')"

# Se manca qualcosa, installa con apt (PREFERITO su Pi, non compila da source):
sudo apt-get update
sudo apt-get install -y python3-flask python3-yaml python3-requests python3-pip python3-serial

# pymodbus: la versione apt è 2.1.0 (sufficiente per CGI strategy)
sudo apt-get install -y python3-pymodbus

# RPi.GPIO dovrebbe essere già presente. Se manca:
sudo apt-get install -y python3-rpi.gpio
```

> **IMPORTANTE**: Usa `apt-get install` e NON `pip3 install` sul Pi Zero (armv6l).
> pip3 tenta di compilare da source e ci mette ore. I pacchetti Debian sono precompilati.

### STEP 5: Verificare che TUTTI gli import funzionino (anche come root)

```bash
# Come utente pi
python3 -c "import flask, yaml, requests, RPi.GPIO; print('Tutti gli import OK')"

# Come root (il servizio gira come root per accesso GPIO)
sudo python3 -c "import flask, yaml, requests, RPi.GPIO; print('Import root OK')"
```

Se `sudo python3` non trova un modulo:
```bash
# Il motivo: pip3 --user installa solo per l'utente corrente
# Soluzione: installare con apt (system-wide) oppure:
sudo pip3 install pyyaml flask requests
```

### STEP 6: Smoke test del modulo

```bash
cd /home/pi/teledistacco
python3 -c "import teledistacco_sms_responder; print('Import OK')"
sudo python3 -c "import teledistacco_sms_responder; print('Import root OK')"
```

### STEP 7: Test manuale (singolo ciclo)

```bash
cd /home/pi/teledistacco

# Test singolo: avvia, processa un ciclo, esce
sudo python3 teledistacco_sms_responder.py --config teledistacco_config.yaml --once

# Prime: marca tutti gli SMS esistenti come "già letti" (prima esecuzione)
sudo python3 teledistacco_sms_responder.py --config teledistacco_config.yaml --prime
```

### STEP 8: Creare il servizio systemd

```bash
sudo tee /etc/systemd/system/teledistacco.service > /dev/null << 'EOF'
[Unit]
Description=Teledistacco SMS Responder (Teltonika CGI)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=/home/pi/teledistacco
ExecStart=/usr/bin/python3 /home/pi/teledistacco/teledistacco_sms_responder.py --config /home/pi/teledistacco/teledistacco_config.yaml
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF
```

> **Nota**: `User=root` è necessario per accesso GPIO senza configurazione aggiuntiva.
> Se preferisci `User=pi`, aggiungi `pi` al gruppo `gpio`: `sudo usermod -aG gpio pi`

### STEP 9: Avviare il servizio

```bash
sudo systemctl daemon-reload
sudo systemctl enable teledistacco.service
sudo systemctl start teledistacco.service
```

### STEP 10: Verificare che funzioni

```bash
# Stato del servizio
sudo systemctl status teledistacco.service

# Deve mostrare "active (running)"

# Verifica porta 5000 in ascolto
ss -tlnp | grep 5000
# Output atteso: LISTEN ... *:5000 ...

# Log in tempo reale
sudo journalctl -u teledistacco.service -f
```

### STEP 11: Test SMS end-to-end

1. **Dal telefono** (+393427922612), invia SMS al numero del Teltonika:
   ```
   utenza IT001Eufficio stato Input - Output
   ```

2. **Verifica nei log** del Pi:
   ```bash
   sudo journalctl -u teledistacco.service -f
   ```
   Dovresti vedere il webhook ricevere l'SMS e inviare la risposta.

3. **Controlla** di ricevere SMS di risposta:
   ```
   Utenza IT001Eufficio stato - Input=0 - Output=0
   ```

---

## Comandi Utili di Manutenzione

```bash
# Riavviare il servizio
sudo systemctl restart teledistacco.service

# Fermare il servizio
sudo systemctl stop teledistacco.service

# Vedere gli ultimi 50 log
sudo journalctl -u teledistacco.service --no-pager -n 50

# Verificare il file di stato (SMS già processati)
cat /home/pi/teledistacco/teledistacco_seen.json

# Verificare l'audit log
tail -20 /home/pi/teledistacco/teledistacco_audit.jsonl

# Aggiornare il codice (dal PC)
scp A72\teledistacco_sms_responder.py pi@192.168.6.207:/home/pi/teledistacco/
ssh pi@192.168.6.207 "sudo systemctl restart teledistacco.service"
```

---

## Architettura del Sistema

```
┌──────────────┐     SMS in      ┌─────────────────┐    HTTP POST     ┌──────────────────┐
│  Telefono    │ ──────────────► │ Teltonika RUT240 │ ──────────────► │  Raspberry Pi    │
│  Operatore   │                 │  192.168.6.208   │   :5000/sms/    │  192.168.6.207   │
│              │ ◄────────────── │  CGI bridge      │ ◄────────────── │  Flask webhook   │
│              │     SMS out     │  /cgi-bin/sms_   │   HTTP POST     │  teledistacco_   │
│              │                 │  send (ubus)     │   /cgi-bin/     │  sms_responder   │
└──────────────┘                 └─────────────────┘                  └────────┬─────────┘
                                                                               │ GPIO
                                                                      ┌───────┴────────┐
                                                                      │   Iono Pi       │
                                                                      │  OUT1 = GPIO 17 │
                                                                      │  DI1  = GPIO 16 │
                                                                      │  (Teleruttore)  │
                                                                      └────────────────┘
```

### Flusso SMS in ricezione:
1. SMS arriva al Teltonika RUT240 (SIM WINDTRE)
2. SMS Gateway del router fa HTTP POST a `http://192.168.6.207:5000/sms/webhook`
3. Flask riceve il POST con campi `number` (mittente) e `text` (corpo SMS)
4. Il responder verifica whitelist, parsa il comando, esegue GPIO, prepara risposta

### Flusso SMS in invio (risposta):
1. Il responder chiama `TeltonikaApi._send_sms_cgi()`
2. HTTP POST a `http://192.168.6.208/cgi-bin/sms_send` con `number=+39...&text=...`
3. Lo script CGI sul router chiama `ubus call gsm.modem0 send_sms` (bypassa gsmctl rotto)
4. Il modem Quectel invia l'SMS fisico

---

## Configurazione Router Teltonika

### SMS Gateway Forward (già configurato)

Il router deve inoltrare gli SMS ricevuti al Pi. Verifica:

```bash
# Dal PC (o da qualsiasi macchina con accesso SSH al router)
ssh root@192.168.6.208
# password: (la password del router)

# Verificare URL di forward
uci get sms_gateway.@fwd_to_http[0].url
# Deve mostrare: http://192.168.6.207:5000/sms/webhook

# Se serve cambiare IP
uci set sms_gateway.@fwd_to_http[0].url='http://NUOVO_IP:5000/sms/webhook'
uci commit sms_gateway
```

### CGI Bridge (già installato in `/www/cgi-bin/sms_send`)

Se devi reinstallarlo su un nuovo router:

```bash
ssh root@192.168.6.208

cat > /www/cgi-bin/sms_send << 'CGISCRIPT'
#!/bin/ash
# CGI bridge: HTTP POST → ubus send_sms (bypassa gsmctl rotto)
echo "Content-Type: application/json"
echo ""

urldecode() {
  printf '%b' "$(echo "$1" | sed 's/+/ /g; s/%\([0-9A-Fa-f][0-9A-Fa-f]\)/\\x\1/g')"
}

read -r BODY
NUM=$(echo "$BODY" | sed 's/.*number=\([^&]*\).*/\1/')
TXT=$(echo "$BODY" | sed 's/.*text=\([^&]*\).*/\1/')
NUM=$(urldecode "$NUM")
TXT=$(urldecode "$TXT")

if [ -z "$NUM" ] || [ -z "$TXT" ]; then
  echo '{"ok":false,"error":"missing number or text"}'
  exit 0
fi

# Set PDU mode before every send
echo -e "AT+CMGF=0\r" > /dev/ttyUSB2 2>/dev/null

RESULT=$(ubus call gsm.modem0 send_sms "{\"number\":\"$NUM\",\"text\":\"$TXT\"}" 2>&1)
RC=$?

if [ $RC -eq 0 ]; then
  USED=$(echo "$RESULT" | grep -o '"sms_used":[0-9]*' | head -1 | grep -o '[0-9]*')
  echo "{\"ok\":true,\"sms_used\":${USED:-1}}"
else
  ERR=$(echo "$RESULT" | tr '"' "'" | tr '\n' ' ')
  echo "{\"ok\":false,\"error\":\"$ERR\"}"
fi
CGISCRIPT

chmod 755 /www/cgi-bin/sms_send
```

---

## Troubleshooting

### Il servizio crasha con `ModuleNotFoundError: No module named 'yaml'`

```bash
# Installa PyYAML system-wide
sudo apt-get install -y python3-yaml
# Oppure
sudo pip3 install pyyaml
# Poi riavvia
sudo systemctl restart teledistacco.service
```

### Il servizio crasha con `ModuleNotFoundError: No module named 'requests'`

```bash
sudo apt-get install -y python3-requests
sudo systemctl restart teledistacco.service
```

### Porta 5000 non in ascolto

```bash
# Controlla se qualcos'altro usa la porta
ss -tlnp | grep 5000

# Se il servizio è attivo ma non ascolta, controlla i log
sudo journalctl -u teledistacco.service --no-pager -n 50
```

### SMS non arrivano al Pi

```bash
# Verifica che il router stia facendo forward
ssh root@192.168.6.208 "uci get sms_gateway.@fwd_to_http[0].url"
# Deve essere: http://192.168.6.207:5000/sms/webhook

# Verifica che il Pi risponda sulla porta 5000
curl -X POST http://192.168.6.207:5000/sms/webhook \
  -d "number=+393427922612&text=utenza IT001Eufficio stato Input - Output"
```

### SMS di risposta non inviati

```bash
# Testa il CGI bridge direttamente dal Pi
curl -X POST http://192.168.6.208/cgi-bin/sms_send \
  -d "number=+393427922612&text=Test dal Pi"
# Deve rispondere: {"ok":true,"sms_used":1}
```

### GPIO Permission denied

```bash
# Il servizio deve girare come root, oppure:
sudo usermod -aG gpio pi
# E cambiare User=pi nel service file
```

---

## Deploy su un NUOVO Raspberry Pi (Checklist)

1. [ ] Flash Raspbian OS su SD card
2. [ ] Configura rete (IP statico o DHCP reservation)
3. [ ] Abilita SSH: `sudo raspi-config` → Interface → SSH
4. [ ] Copia i 3 file in `/home/pi/teledistacco/`
5. [ ] Modifica `teledistacco_config.yaml`:
   - Cambia IP router Teltonika se diverso
   - Cambia whitelist numeri autorizzati
   - Cambia `pod_code` se diverso
6. [ ] Installa dipendenze: `sudo apt-get install -y python3-flask python3-yaml python3-requests python3-rpi.gpio python3-pymodbus python3-serial`
7. [ ] Testa import: `sudo python3 -c "import teledistacco_sms_responder; print('OK')"`
8. [ ] Crea servizio systemd (STEP 8 sopra)
9. [ ] Avvia: `sudo systemctl enable --now teledistacco.service`
10. [ ] Configura SMS forward sul router Teltonika con l'IP del nuovo Pi
11. [ ] Installa CGI bridge sul router se nuovo
12. [ ] Testa con SMS reale
