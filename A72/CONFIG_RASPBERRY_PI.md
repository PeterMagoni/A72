# Configurazione Raspberry Pi per Teledistacco — Guida Operativa

**Versione:** 1.0 — 4 Marzo 2026  
**OS testati:** Raspbian Bullseye (Debian 11), Raspbian Trixie (Debian 13)  
**Hardware testato:** Pi Zero (armv6l), Pi 3/4/5 (armv7l/aarch64)

---

## Indice

1. [Prerequisiti hardware](#1-prerequisiti-hardware)
2. [Preparazione SD card](#2-preparazione-sd-card)
3. [Primo accesso e configurazione rete](#3-primo-accesso-e-configurazione-rete)
4. [Installazione dipendenze Python](#4-installazione-dipendenze-python)
5. [File da caricare](#5-file-da-caricare)
6. [Configurazione teledistacco_config.yaml](#6-configurazione-yaml)
7. [Creazione servizio systemd](#7-servizio-systemd)
8. [Avvio e verifica](#8-avvio-e-verifica)
9. [Test manuale e comandi CLI](#9-test-manuale)
10. [GPIO e hardware Iono Pi](#10-gpio-iono-pi)
11. [Monitoraggio e log](#11-monitoraggio-e-log)
12. [Aggiornamento codice](#12-aggiornamento-codice)
13. [Troubleshooting](#13-troubleshooting)
14. [Appendice — Dati Pi in produzione](#14-appendice-produzione)

---

## 1. Prerequisiti Hardware

| Componente | Dettaglio |
|---|---|
| Raspberry Pi | Zero, 3, 4 o 5 (qualsiasi modello con GPIO) |
| SD card | ≥ 8 GB (consigliato 16 GB) |
| Alimentazione | 5V via micro-USB (Pi Zero/3) o USB-C (Pi 4/5) |
| Connessione | Ethernet (consigliato) o WiFi |
| Scheda I/O | Iono Pi (opzionale, per relè OUT1 e input DI1) |
| Router Teltonika | Sulla stessa LAN, già configurato |

### Schema cablaggio Iono Pi

```
Iono Pi (sopra il Raspberry Pi)
────────────────────────────────
OUT1 (Relè)  = GPIO 17 (BCM) = Pin fisico 11
DI1  (Input) = GPIO 16 (BCM) = Pin fisico 36

OUT1 → comanda il teleruttore (apertura/chiusura utenza)
DI1  ← feedback dal teleruttore (stato reale contatto)
```

---

## 2. Preparazione SD Card

### 2.1 OS consigliato

| Modello Pi | OS | Python | Note |
|---|---|---|---|
| **Pi Zero / Pi 1** | Raspberry Pi OS Lite **Bullseye 32-bit** | 3.9 | Unico OS per armv6l |
| **Pi Zero 2W / 3 / 4 / 5** | Raspberry Pi OS Lite **Bookworm 64-bit** | 3.11 | Migliore scelta |
| **Pi Zero (nuovo)** | Raspberry Pi OS Lite **Trixie 32-bit** | 3.13 | Solo se disponibile preinstallato |

> Sempre **Lite** (senza desktop): meno RAM, boot più veloce, meno superficie d'attacco.

### 2.2 Scrivere con Raspberry Pi Imager

1. Scarica [Raspberry Pi Imager](https://www.raspberrypi.com/software/)
2. Seleziona OS: **Raspberry Pi OS Lite (32-bit o 64-bit)**
3. Seleziona la SD card
4. Clicca sull'**ingranaggio** (⚙️) per le impostazioni avanzate:

| Campo | Valore consigliato |
|---|---|
| Hostname | `teledistacco-XX` (es. `A72-4`) |
| Enable SSH | ✅ Use password authentication |
| Username | `corna` (o `pi`) |
| Password | `corna` (o altra password, annotala!) |
| Configure WiFi | Solo se non hai Ethernet |
| Locale | `Europe/Rome`, keyboard `it` |

5. Clicca **Write** e attendi

### 2.3 IP statico (opzionale, ma consigliato)

L'IP statico non si configura da Pi Imager. Si fa dopo il primo boot (vedi sezione 3).

---

## 3. Primo Accesso e Configurazione Rete

### 3.1 Trovare il Pi sulla rete

Inserisci la SD, collega Ethernet, accendi. Poi:

```bash
# Metodo 1: hostname mDNS (il più comodo)
ssh corna@teledistacco-XX.local

# Metodo 2: scansione rete (da PowerShell sul PC)
1..254 | ForEach-Object { if (Test-Connection "192.168.6.$_" -Count 1 -Quiet -TimeoutSeconds 1) { "$_" } }

# Metodo 3: tabella ARP
ping 192.168.6.255
arp -a | Select-String "192.168.6"
# MAC Pi: b8:27:eb (Pi 3 e precedenti), dc:a6:32 (Pi 4), d8:3a:dd (Pi 5)
```

### 3.2 Impostare IP statico

#### Su Bullseye (dhcpcd)

```bash
sudo nano /etc/dhcpcd.conf

# Aggiungi in fondo:
interface eth0
static ip_address=192.168.6.209/24
static routers=192.168.6.1
static domain_name_servers=8.8.8.8

# Salva e riavvia
sudo reboot
```

#### Su Bookworm/Trixie (NetworkManager)

```bash
sudo nmcli con mod "Wired connection 1" \
  ipv4.method manual \
  ipv4.addresses 192.168.6.209/24 \
  ipv4.gateway 192.168.6.1 \
  ipv4.dns 8.8.8.8

sudo reboot
```

#### Verifica

```bash
ip addr show eth0 | grep inet
# Deve mostrare: inet 192.168.6.209/24
```

---

## 4. Installazione Dipendenze Python

### 4.1 Verifica cosa c'è già

```bash
python3 --version
python3 -c "import flask; print('flask', flask.__version__)" 2>&1 || echo "NO flask"
python3 -c "import yaml; print('yaml OK')" 2>&1 || echo "NO yaml"
python3 -c "import requests; print('requests', requests.__version__)" 2>&1 || echo "NO requests"
python3 -c "import RPi.GPIO; print('RPi.GPIO OK')" 2>&1 || echo "NO RPi.GPIO"
```

### 4.2 Installazione con apt (CONSIGLIATO)

```bash
sudo apt-get update
sudo apt-get install -y \
  python3-flask \
  python3-yaml \
  python3-requests \
  python3-serial \
  python3-pip
```

**RPi.GPIO:**
```bash
# Bullseye / Trixie
sudo apt-get install -y python3-rpi.gpio

# Bookworm (usa rpi-lgpio, stessa API)
sudo apt-get install -y python3-rpi-lgpio
```

**pymodbus (opzionale, solo per strategia Modbus):**
```bash
sudo apt-get install -y python3-pymodbus
```

> **IMPORTANTE**: Usa sempre `apt-get install` e NON `pip3 install` su Pi Zero (armv6l). pip tenta di compilare da source e ci mette ore. I pacchetti Debian sono precompilati.

### 4.3 Verifica import come root

Il servizio systemd gira come root, quindi tutti i moduli devono essere disponibili per root:

```bash
sudo python3 -c "import flask, yaml, requests, RPi.GPIO; print('Tutti gli import OK per root')"
```

Se fallisce:
```bash
# I pacchetti apt sono system-wide, dovrebbero funzionare
# Se un pacchetto manca per root ma funziona per l'utente:
sudo pip3 install pyyaml flask requests
```

---

## 5. File da Caricare

### 5.1 Lista file

| File sorgente (PC) | Destinazione (Pi) | Dimensione | Descrizione |
|---|---|---|---|
| `A72/teledistacco_sms_responder.py` | `/home/UTENTE/teledistacco/teledistacco_sms_responder.py` | ~55 KB | Script principale |
| `A72/teledistacco_config.yaml` | `/home/UTENTE/teledistacco/teledistacco_config.yaml` | ~3.6 KB | Configurazione |
| `A72/requirements.txt` | `/home/UTENTE/teledistacco/requirements.txt` | ~112 B | Lista dipendenze (riferimento) |

Dove `UTENTE` è il nome utente del Pi (`corna`, `pi`, ecc.).

### 5.2 Copia dal PC (PowerShell)

```powershell
# Crea la directory
ssh UTENTE@IP_PI "mkdir -p /home/UTENTE/teledistacco"

# Copia i file
scp A72\teledistacco_sms_responder.py UTENTE@IP_PI:/home/UTENTE/teledistacco/
scp A72\teledistacco_config.yaml UTENTE@IP_PI:/home/UTENTE/teledistacco/
scp A72\requirements.txt UTENTE@IP_PI:/home/UTENTE/teledistacco/
```

**Esempio concreto (Pi attuale):**
```powershell
ssh corna@192.168.6.209 "mkdir -p /home/corna/teledistacco"
scp A72\teledistacco_sms_responder.py corna@192.168.6.209:/home/corna/teledistacco/
scp A72\teledistacco_config.yaml corna@192.168.6.209:/home/corna/teledistacco/
```

### 5.3 Verifica sul Pi

```bash
ls -la /home/corna/teledistacco/
# teledistacco_sms_responder.py  (~55 KB)
# teledistacco_config.yaml       (~3.6 KB)
```

### 5.4 Smoke test

```bash
cd /home/corna/teledistacco
python3 -c "import teledistacco_sms_responder; print('Import OK')"
sudo python3 -c "import teledistacco_sms_responder; print('Import root OK')"
```

---

## 6. Configurazione teledistacco_config.yaml

### 6.1 Parametri DA PERSONALIZZARE per ogni sito

Apri il file e modifica questi campi:

```bash
nano /home/corna/teledistacco/teledistacco_config.yaml
```

```yaml
# === IDENTIFICATIVO SITO ===
site:
  pod_code: "IT001Eufficio"           # ← CAMBIA: codice POD dell'utenza
  plant_name: "Cliente Strato"        # ← CAMBIA: nome del cliente

# === NUMERI AUTORIZZATI ===
system:
  modem_type: "teltonika"             # NON CAMBIARE
  whitelist:
    - "+393427922612"                 # ← CAMBIA: numeri autorizzati (formato +39...)
    # - "+39XXXXXXXXXX"              # ← aggiungi altri numeri se necessario

security:
  allowed_numbers:
    - "+393427922612"                 # ← STESSI numeri della whitelist
    # - "+39XXXXXXXXXX"

# === IP ROUTER TELTONIKA ===
teltonika:
  url: "http://192.168.6.208"        # ← CAMBIA se IP router diverso
  host: "192.168.6.208"              # ← STESSO IP del router
  send_strategy: "cgi"               # NON CAMBIARE
  send_path: "/cgi-bin/sms_send"     # NON CAMBIARE

# === WEBHOOK (porta Flask) ===
runtime:
  webhook_host: "0.0.0.0"            # NON CAMBIARE (ascolta su tutte le interfacce)
  webhook_port: 5000                  # Cambia solo se conflitto porta
  webhook_path: "/sms/webhook"        # NON CAMBIARE
```

### 6.2 Parametri che NON vanno cambiati

```yaml
modem_type: "teltonika"               # Tipo di modem
teltonika:
  send_strategy: "cgi"                # Strategia invio SMS
  send_path: "/cgi-bin/sms_send"      # Path CGI bridge
  send_method: "post"
  number_field: "number"
  text_field: "text"
  default_country_code: "39"

hardware:
  backend: "ionopi_gpio"
  ionopi_gpio:
    output_pin: 17                     # GPIO relè (BCM 17)
    input_pin: 16                      # GPIO feedback (BCM 16)
    relay_active_high: true
    input_pull: "down"
```

### 6.3 Template per nuovo sito

Copia e personalizza solo i campi marcati `← CAMBIA`:

```yaml
site:
  pod_code: "IT001E_XXXXX"            # ← CAMBIA
  plant_name: "Nome Cliente"          # ← CAMBIA

system:
  modem_type: "teltonika"
  whitelist:
    - "+39XXXXXXXXXX"                  # ← CAMBIA

modem_type: "teltonika"

security:
  allowed_numbers:
    - "+39XXXXXXXXXX"                  # ← CAMBIA (stesso della whitelist)

teltonika:
  url: "http://192.168.6.XXX"         # ← CAMBIA: IP router Teltonika
  host: "192.168.6.XXX"               # ← CAMBIA: stesso IP
  send_strategy: "cgi"
  send_method: "post"
  send_path: "/cgi-bin/sms_send"
  default_country_code: "39"
  number_field: "number"
  text_field: "text"
  timeout_seconds: 10
  send_timeout_seconds: 30
  port: 502
  device_id: 1
  modbus_timeout: 10.0

hardware:
  backend: "ionopi_gpio"
  ionopi_gpio:
    output_pin: 17
    input_pin: 16
    relay_active_high: true
    input_pull: "down"

sms:
  commands:
    distacco_pattern: "DISTACCO utenza {pod}"
    ripristino_pattern: "RIPRISTINO utenza {pod}"
    stato_pattern: "utenza {pod} stato Input - Output"
    reset_pattern: "RESET utenza {pod}"
  responses:
    distacco: "Utenza {pod} distaccata - Input={input} - Output={output}"
    ripristino: "Utenza {pod} ripristinata - Input={input} - Output={output}"
    stato: "Utenza {pod} stato - Input={input} - Output={output}"
    reset: "Utenza {pod} RESET OK - Input={input} - Output={output}"
    unauthorized: "Numero non autorizzato"

runtime:
  state_file: "teledistacco_seen.json"
  audit_jsonl: "teledistacco_audit.jsonl"
  audit_csv: "teledistacco_audit.csv"
  poll_seconds: 4
  reply_delay_seconds: 10
  duplicate_window_seconds: 30
  state_read_delay_seconds: 2
  webhook_host: "0.0.0.0"
  webhook_port: 5000
  webhook_path: "/sms/webhook"
  webhook_token: ""
  webhook_default_sender: "+39XXXXXXXXXX"   # ← CAMBIA: numero del Teltonika
```

---

## 7. Creazione Servizio systemd

### 7.1 Creare il file di servizio

```bash
sudo tee /etc/systemd/system/teledistacco.service > /dev/null << 'EOF'
[Unit]
Description=Teledistacco SMS Responder (Teltonika CGI)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=/home/corna/teledistacco
ExecStart=/usr/bin/python3 /home/corna/teledistacco/teledistacco_sms_responder.py --config /home/corna/teledistacco/teledistacco_config.yaml
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF
```

> **NOTA**: Adatta i path `/home/corna/` se l'utente è diverso (es. `/home/pi/`).

### 7.2 Perché User=root

`User=root` è necessario per:
- Accesso diretto ai GPIO senza configurazione aggiuntiva
- Accesso ai device I2C (`/dev/i2c-1`) per l'RTC della Iono Pi

Se preferisci `User=corna` (più sicuro):
```bash
sudo usermod -aG gpio corna
sudo usermod -aG i2c corna
# Poi cambia User=root → User=corna nel file .service
```

---

## 8. Avvio e Verifica

### 8.1 Avviare il servizio

```bash
sudo systemctl daemon-reload
sudo systemctl enable teledistacco.service
sudo systemctl start teledistacco.service
```

### 8.2 Verifiche

```bash
# Stato del servizio (deve essere "active (running)")
sudo systemctl status teledistacco.service

# Porta 5000 in ascolto
ss -tlnp | grep 5000
# Output atteso: LISTEN ... *:5000 ...

# Ultimi 20 log
sudo journalctl -u teledistacco.service --no-pager -n 20
```

### 8.3 Se il servizio non parte

```bash
# Guarda i log per capire l'errore
sudo journalctl -u teledistacco.service --no-pager -n 50

# Errori comuni:
# "No module named 'yaml'"  → sudo apt-get install python3-yaml
# "No module named 'flask'" → sudo apt-get install python3-flask
# "Permission denied: GPIO" → il servizio deve girare come root
```

---

## 9. Test Manuale e Comandi CLI

### 9.1 Argomenti della riga di comando

```bash
python3 teledistacco_sms_responder.py [opzioni]
```

| Argomento | Descrizione |
|---|---|
| `--config FILE` | Path al file YAML di configurazione (default: `teledistacco_config.yaml`) |
| `--prime` | Marca tutti gli SMS attuali come già processati (usa con HiLink) |
| `--once` | Esegue un singolo ciclo e esce (usa con HiLink) |

> **Nota**: `--prime` e `--once` sono utili solo in modalità HiLink (polling). In modalità Teltonika il webhook Flask gira in continuo.

### 9.2 Test singolo (prima volta)

```bash
cd /home/corna/teledistacco

# Avvio manuale per vedere l'output in tempo reale
sudo python3 teledistacco_sms_responder.py --config teledistacco_config.yaml

# Dovresti vedere:
# * Running on http://0.0.0.0:5000
# Flask webhook avviato...
# Ctrl+C per uscire
```

### 9.3 Test webhook simulato (senza SMS reale)

```bash
# Da un altro terminale o dal PC
curl -X POST http://192.168.6.209:5000/sms/webhook \
  -d "number=+393427922612&text=utenza IT001Eufficio stato Input - Output"

# Risposta attesa: 200 OK con JSON di conferma
# Sul log Flask: vedrai il comando processato
```

### 9.4 Test end-to-end (SMS reale)

1. **Invia SMS** dal telefono autorizzato al Teltonika:
   ```
   utenza IT001Eufficio stato Input - Output
   ```
2. **Monitora i log** sul Pi:
   ```bash
   sudo journalctl -u teledistacco.service -f
   ```
3. **Attendi ~15-20 secondi** per la risposta SMS

### 9.5 Comandi SMS disponibili

| Comando SMS | Azione |
|---|---|
| `DISTACCO utenza IT001Eufficio` | Attiva relè OUT1 (apre il teleruttore) |
| `RIPRISTINO utenza IT001Eufficio` | Disattiva relè OUT1 (chiude il teleruttore) |
| `utenza IT001Eufficio stato Input - Output` | Legge stato GPIO senza modificare nulla |
| `RESET utenza IT001Eufficio` | Reset dello stato |

---

## 10. GPIO e Hardware Iono Pi

### 10.1 Pinout utilizzato

| Funzione | GPIO BCM | Pin fisico | Direzione | Livello attivo |
|---|---|---|---|---|
| Relè OUT1 | 17 | 11 | Output | HIGH = relè attivo |
| Feedback DI1 | 16 | 36 | Input | HIGH = contatto chiuso |

### 10.2 Test GPIO manuale

```bash
# Leggi stato input DI1 (senza toccare il relè)
python3 -c "
import RPi.GPIO as GPIO
GPIO.setmode(GPIO.BCM)
GPIO.setup(16, GPIO.IN, pull_up_down=GPIO.PUD_DOWN)
print('DI1 =', GPIO.input(16))
GPIO.cleanup()
"

# Attiva relè OUT1 per 2 secondi
python3 -c "
import RPi.GPIO as GPIO
import time
GPIO.setmode(GPIO.BCM)
GPIO.setup(17, GPIO.OUT)
GPIO.output(17, GPIO.HIGH)
print('Rele ON')
time.sleep(2)
GPIO.output(17, GPIO.LOW)
print('Rele OFF')
GPIO.cleanup()
"
```

### 10.3 Se non hai la Iono Pi

Il codice funziona anche senza hardware fisico — i comandi GPIO falliscono silenziosamente e lo stato viene restituito come `Input=0, Output=0`. Le risposte SMS vengono comunque inviate.

---

## 11. Monitoraggio e Log

### 11.1 Log in tempo reale

```bash
sudo journalctl -u teledistacco.service -f
```

### 11.2 Ultimi N log

```bash
sudo journalctl -u teledistacco.service --no-pager -n 100
```

### 11.3 File di audit

Il sistema crea automaticamente nella directory di lavoro:

| File | Formato | Contenuto |
|---|---|---|
| `teledistacco_seen.json` | JSON | ID degli SMS già processati (antiduplicazione) |
| `teledistacco_audit.jsonl` | JSON Lines | Log completo di ogni comando ricevuto e risposta |
| `teledistacco_audit.csv` | CSV | Stesso contenuto in formato tabellare |

```bash
# Visualizza gli ultimi audit
tail -10 /home/corna/teledistacco/teledistacco_audit.jsonl

# Conta quanti comandi processati
wc -l /home/corna/teledistacco/teledistacco_audit.csv
```

---

## 12. Aggiornamento Codice

### 12.1 Aggiornare lo script dal PC

```powershell
# Dal PC Windows
scp A72\teledistacco_sms_responder.py corna@192.168.6.209:/home/corna/teledistacco/
```

### 12.2 Riavviare il servizio dopo aggiornamento

```bash
ssh corna@192.168.6.209 "sudo systemctl restart teledistacco.service"
```

### 12.3 Aggiornare la configurazione

```powershell
scp A72\teledistacco_config.yaml corna@192.168.6.209:/home/corna/teledistacco/
ssh corna@192.168.6.209 "sudo systemctl restart teledistacco.service"
```

### 12.4 Comando unico "deploy + restart"

```powershell
scp A72\teledistacco_sms_responder.py corna@192.168.6.209:/home/corna/teledistacco/; scp A72\teledistacco_config.yaml corna@192.168.6.209:/home/corna/teledistacco/; ssh corna@192.168.6.209 "sudo systemctl restart teledistacco.service; sleep 3; sudo systemctl status teledistacco.service --no-pager"
```

---

## 13. Troubleshooting

### Servizio non parte

| Errore nel journal | Causa | Soluzione |
|---|---|---|
| `No module named 'yaml'` | PyYAML mancante | `sudo apt-get install python3-yaml` |
| `No module named 'flask'` | Flask mancante | `sudo apt-get install python3-flask` |
| `No module named 'requests'` | requests mancante | `sudo apt-get install python3-requests` |
| `No module named 'RPi.GPIO'` | GPIO mancante | `sudo apt-get install python3-rpi.gpio` |
| `Permission denied` su GPIO | Non gira come root | Cambia `User=root` nel .service |
| `Address already in use :5000` | Porta 5000 occupata | `sudo ss -tlnp | grep 5000` per trovare chi la usa |

### SMS ricevuto ma nessuna risposta

| Sintomo | Verifica | Soluzione |
|---|---|---|
| Webhook non chiamato | Log Flask vuoto | Controlla SMS Gateway sul Teltonika |
| Comando non riconosciuto | Log mostra "comando sconosciuto" | Verifica che `pod_code` nel YAML corrisponda al testo SMS |
| Numero non autorizzato | Log mostra "unauthorized" | Aggiungi il numero alla whitelist nel YAML |
| Risposta SMS non inviata | Log mostra errore CGI | Testa CGI bridge: `curl http://IP_ROUTER/cgi-bin/sms_send -d "number=...&text=..."` |

### Pi non raggiungibile dopo cambio IP

```bash
# Dal PC, scansiona la rete
1..254 | ForEach-Object { if (Test-Connection "192.168.6.$_" -Count 1 -Quiet -TimeoutSeconds 1) { "192.168.6.$_" } }
```

### Chiave SSH cambiata (dopo reinstallazione OS)

```powershell
ssh-keygen -R 192.168.6.209
ssh corna@192.168.6.209
# Rispondi "yes" alla domanda sulla nuova chiave
```

---

## 14. Appendice — Dati Pi in Produzione

### Pi A72-4 (192.168.6.209)

```
Hostname:    A72-4
OS:          Raspbian Trixie (Debian 13)
Kernel:      6.12.47+rpt-rpi-v6
Arch:        armv6l (Pi Zero)
Python:      3.13.5
RAM:         427 MB
Disco:       15 GB (9 GB liberi)
IP:          192.168.6.209
Username:    corna
Directory:   /home/corna/teledistacco/
```

### Pi precedente (192.168.6.207)

```
Hostname:    raspberrypi
OS:          Raspbian Bullseye (Debian 11)
Kernel:      6.1.21+
Python:      3.9.2
IP:          192.168.6.207
Username:    pi
Directory:   /home/pi/teledistacco/
```

### File sul Pi

| Path | Descrizione |
|---|---|
| `/home/corna/teledistacco/teledistacco_sms_responder.py` | Script principale (~1408 righe) |
| `/home/corna/teledistacco/teledistacco_config.yaml` | Configurazione del sito |
| `/home/corna/teledistacco/teledistacco_seen.json` | Stato SMS (creato automaticamente) |
| `/home/corna/teledistacco/teledistacco_audit.jsonl` | Audit log (creato automaticamente) |
| `/home/corna/teledistacco/teledistacco_audit.csv` | Audit CSV (creato automaticamente) |
| `/etc/systemd/system/teledistacco.service` | File servizio systemd |

---

## Checklist Rapida — Nuovo Raspberry Pi

### Preparazione
- [ ] Flash SD con Raspberry Pi OS Lite via Pi Imager
- [ ] Impostazioni Pi Imager: hostname, SSH, utente/password
- [ ] Inserisci SD, collega Ethernet, accendi

### Primo accesso
- [ ] SSH al Pi: `ssh UTENTE@HOSTNAME.local` (o trova IP)
- [ ] Imposta IP statico (sezione 3.2)
- [ ] Reboot e verifica IP statico

### Dipendenze
- [ ] `sudo apt-get update`
- [ ] `sudo apt-get install -y python3-flask python3-yaml python3-requests python3-rpi.gpio python3-serial`
- [ ] Verifica: `sudo python3 -c "import flask, yaml, requests, RPi.GPIO; print('OK')"`

### Deploy
- [ ] `mkdir -p /home/UTENTE/teledistacco`
- [ ] SCP dei 2 file: `teledistacco_sms_responder.py` + `teledistacco_config.yaml`
- [ ] Personalizza YAML: `pod_code`, `whitelist`, IP router
- [ ] Smoke test: `sudo python3 -c "import teledistacco_sms_responder; print('OK')"`

### Servizio
- [ ] Crea il file systemd (sezione 7.1, adatta i path!)
- [ ] `sudo systemctl daemon-reload`
- [ ] `sudo systemctl enable --now teledistacco.service`
- [ ] Verifica: `sudo systemctl status teledistacco.service` → "active (running)"
- [ ] Verifica: `ss -tlnp | grep 5000` → porta in ascolto

### Test
- [ ] Aggiorna URL di forward sul Teltonika con il nuovo IP
- [ ] Invia SMS di test dal telefono: `utenza XXXXX stato Input - Output`
- [ ] Verifica risposta SMS ricevuta sul telefono

---

## 15. Log Comandi Eseguiti — A72-5 (4 Marzo 2026)

Sessione completa dei comandi eseguiti sul Pi A72-5 (192.168.6.209) per riferimento
su future installazioni. L'ordine rispecchia la sequenza reale di configurazione.

### 15.1 Flash SD e primo accesso

```
Raspberry Pi Imager:
  OS:       Raspberry Pi OS Lite (Trixie, Debian 13, 32-bit)
  Hostname: A72-5
  SSH:      abilitato (password)
  Username: corna
  Password: corna
  Locale:   Europe/Rome, keyboard it
```

### 15.2 Copia file dal PC (eseguito da PowerShell Windows)

```powershell
# Dalla directory del progetto sul PC
cd C:\Users\peter.CORNASRL\Documents\pi_corna

# Copia script e config sul Pi (primo accesso, accettare fingerprint)
scp A72\teledistacco_sms_responder.py corna@a72-5.local:/home/corna/
scp A72\teledistacco_config.yaml corna@a72-5.local:/home/corna/
```

### 15.3 Primo SSH al Pi

```bash
ssh corna@a72-5.local
# Password: corna
# IP assegnato via DHCP: 192.168.6.124
```

### 15.4 Organizzazione file

```bash
mkdir -p /home/corna/teledistacco
mv /home/corna/teledistacco_sms_responder.py /home/corna/teledistacco/
mv /home/corna/teledistacco_config.yaml /home/corna/teledistacco/
cd /home/corna/teledistacco
```

### 15.5 Installazione dipendenze

```bash
sudo apt-get update
sudo apt-get install -y python3-yaml python3-flask python3-requests python3-serial
```

### 15.6 Verifica import Python

```bash
python3 --version
# Python 3.13.5

python3 -c "import yaml, flask, requests; print('OK')"
# OK

# Verifica anche come root (il servizio systemd gira come root)
sudo python3 -c "import yaml, flask, requests; print('OK')"
# OK
```

### 15.7 Configurazione IP statico

```bash
# Verifica IP attuale
ip addr show eth0 | grep inet
# inet 192.168.6.124/24

# Verifica nome connessione
nmcli con show

# Imposta IP statico 192.168.6.209
sudo nmcli con mod "Wired connection 1" \
  ipv4.method manual \
  ipv4.addresses 192.168.6.209/24 \
  ipv4.gateway 192.168.6.1 \
  ipv4.dns 8.8.8.8

# Applica (ATTENZIONE: la sessione SSH si disconnette!)
sudo nmcli con down "Wired connection 1"; sudo nmcli con up "Wired connection 1"

# Ricollegarsi dal PC:
ssh corna@192.168.6.209

# Verifica nuovo IP
ip addr show eth0 | grep inet
# inet 192.168.6.209/24
```

### 15.8 Abilitazione I2C e SPI (per Iono Pi)

```bash
sudo raspi-config nonint do_i2c 0    # Abilita I2C
sudo raspi-config nonint do_spi 0    # Abilita SPI

# Installa tool diagnostica
sudo apt-get install -y i2c-tools python3-smbus2

# Reboot per attivare
sudo reboot
```

### 15.9 Verifica hardware dopo reboot

```bash
ssh corna@192.168.6.209

# I2C attivo
ls /dev/i2c*
# /dev/i2c-1  /dev/i2c-2

# Scansione I2C (vuota perché Iono Pi non ancora montata)
sudo i2cdetect -y 1
# Griglia vuota (tutti --)

# GPIO accessibile
ls /dev/gpiomem
# /dev/gpiomem
```

### 15.10 Creazione servizio systemd

```bash
sudo tee /etc/systemd/system/teledistacco.service > /dev/null << 'EOF'
[Unit]
Description=Teledistacco SMS Responder (Teltonika CGI)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=/home/corna/teledistacco
ExecStart=/usr/bin/python3 /home/corna/teledistacco/teledistacco_sms_responder.py --config /home/corna/teledistacco/teledistacco_config.yaml
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable teledistacco.service
sudo systemctl start teledistacco.service
```

### 15.11 Verifica servizio

```bash
sudo systemctl status teledistacco.service
# Deve essere: active (running)

ss -tlnp | grep 5000
# LISTEN sulla porta 5000

sudo journalctl -u teledistacco.service --no-pager -n 20
```

### 15.12 Riepilogo stato finale A72-5

```
Hostname:     A72-5
OS:           Raspbian Trixie (Debian 13)
Python:       3.13.5
Arch:         armv6l (Pi Zero)
IP statico:   192.168.6.209/24
Gateway:      192.168.6.1
DNS:          8.8.8.8
Username:     corna
Password:     corna
I2C:          abilitato (/dev/i2c-1, /dev/i2c-2)
SPI:          abilitato
GPIO:         accessibile (/dev/gpiomem)
Iono Pi:      non ancora montata
Directory:    /home/corna/teledistacco/
Servizio:     teledistacco.service (da avviare dopo deploy completo)
Router:       Teltonika RUT240 @ 192.168.6.208
```
