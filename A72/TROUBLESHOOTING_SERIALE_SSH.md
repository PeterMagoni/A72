# Troubleshooting Seriale e SSH — Teledistacco RUT230

**Data:** 6 Marzo 2026  
**Problemi affrontati:** `/dev/ttyS0 Permission denied`, `microcom: command not found`

---

## 1. Problema: `/dev/ttyS0: Permission denied`

### Causa
L'utente `corna` non ha permessi di lettura/scrittura sulla porta seriale.

### Diagnostica

```bash
# Verifica permessi attuali
ls -la /dev/ttyS0
# crw-rw---- 1 root dialout 4, 64 Mar  6 10:15 /dev/ttyS0

# Verifica gruppo dell'utente
id corna
# uid=1000(corna) gid=1000(corna) groups=1000(corna)
# ❌ NON è nel gruppo 'dialout'
```

### Soluzione

```bash
# 1. Aggiungi utente al gruppo dialout
sudo usermod -aG dialout corna

# 2. IMPORTANTE: L'utente DEVE fare logout/login per attivare
exit
# Ricollegati al Raspberry
ssh corna@192.168.6.209

# 3. Verifica che il gruppo sia attivo
id corna
# groups=1000(corna),118(dialout)  ← 'dialout' deve essere presente
```

### Alternativa (se no dialout)

Se il gruppo `dialout` non esiste (molto raro):

```bash
sudo addgroup dialout
sudo usermod -aG dialout corna
```

---

## 2. Problema: `microcom: command not found`

### Causa
Il pacchetto `microcom` non è installato su Bullseye/Trixie.

### Diagnostica

```bash
which microcom
# (nulla, comando non trovato)

apt-cache search microcom | grep -w microcom
# microcom - minimalist serial communication program
```

### Soluzione

```bash
# Installa microcom
sudo apt-get update
sudo apt-get install -y microcom

# Verifica
which microcom
# /usr/bin/microcom

# Test: connessione a seriale
microcom -s 115200 /dev/ttyS0
# Ctrl+X per uscire
```

### Quando usare microcom

`microcom` è una **console seriale interattiva**. Utile per debug, ma non per automazione.

**Test manuale:**
```bash
microcom -s 115200 /dev/ttyS0
# Digitare: AT
# Premere Enter
# Risposta: OK
# Premere Ctrl+X
```

**Per automazione:** usare `modem_sms.py` (v. sotto).

---

## 3. Problema: Seriale locale vs SSH tunneling

### Quando usare seriale locale?

```
[Raspberry Pi] --[USB]-- [Modem locale] --[GSM]-- [Rete]
```

**Prerequisiti:**
- Modem fisicamente connesso al Raspberry
- `/dev/ttyUSB0` oppure `/dev/ttyS0` presente
- Permessi dialout configurati
- Dipendenza: `pyserial`

**Comando test:**
```bash
python3 modem_sms_enhanced.py --port /dev/ttyUSB0 --init --list-sms
```

### Quando usare SSH tunneling? (RACCOMANDATO per RUT230)

```
[Raspberry Pi] --[SSH:22]-- [Router RUT230] --[modem interno]-- [Rete]
```

**Prerequisiti:**
- SSH attivo sul router (di solito si)
- Credenziali root valide
- Dipendenza: `paramiko`

**Comando test:**
```bash
python3 modem_sms_enhanced.py \
  --ssh-host 192.168.6.208 \
  --ssh-user root \
  --ssh-pass "Corna2025" \
  --init --list-sms
```

**Vantaggi SSH tunneling:**
- ✅ Non serve hardware modem connesso al Pi
- ✅ Centralizza tutto sul router
- ✅ Accesso da remoto (Pi dietro firewall)
- ✅ Niente problemi di permessi seriale
- ✅ Più robusto per polling automatico

---

## 4. Configurazione SSH sul Router RUT230

### Verifica che SSH sia abilitato

```bash
# Dal Pi
ssh root@192.168.6.208 "echo 'SSH OK'"
# Risposta attesa: SSH OK
```

Se fallisce:

```bash
# 1. Ping il router
ping 192.168.6.208
# Se fallisce, il router non è raggiungibile

# 2. Controlla firewall sul router
ssh root@192.168.6.208 "ufw status"
# Se bloccato, apri porta 22:
# ufw allow 22/tcp

# 3. Riavvia SSH sul router
ssh root@192.168.6.208 "/etc/init.d/sshd restart"
```

### Password SSH del router

Configurata in `teledistacco_config_rut230_ssh_poll.yaml`:

```yaml
teltonika:
  ssh_username: "root"
  ssh_password: "Corna2025"  # ← CAMBIA se diversa
```

Se non conosci la password, rebootare il router tornerà ai defaults (`admin`/`admin`).

---

## 5. Diagnostica Completa

### Script di diagnostica

```bash
#!/bin/bash

echo "=== DIAGNOSTICA MODEM ==="
echo ""

# 1. Seriale locale
echo "[1] Porta seriale locale:"
ls -la /dev/ttyS0 /dev/ttyUSB* 2>/dev/null || echo "  Nessuna seriale trovata"
echo ""

# 2. Permessi utente
echo "[2] Utente e gruppi:"
id corna
echo ""

# 3. SSH verso router
echo "[3] SSH verso router:"
sshpass -p "Corna2025" ssh -o ConnectTimeout=5 root@192.168.6.208 "echo SSH OK" && \
  echo "  ✓ SSH connesso" || echo "  ✗ SSH fallito"
echo ""

# 4. Stato modem su router (da SSH)
echo "[4] Stato modem sul router:"
sshpass -p "Corna2025" ssh -o ConnectTimeout=5 root@192.168.6.208 \
  "gsmctl -m && gsmctl -q" 2>/dev/null || echo "  gsmctl non disponibile"
echo ""

# 5. Python modules
echo "[5] Python modules:"
python3 -c "import serial; print('  ✓ pyserial')" 2>/dev/null || echo "  ✗ pyserial"
python3 -c "import paramiko; print('  ✓ paramiko')" 2>/dev/null || echo "  ✗ paramiko"
python3 -c "import yaml; print('  ✓ yaml')" 2>/dev/null || echo "  ✗ yaml"
echo ""

# 6. Configurazione YAML
echo "[6] Configurazione YAML:"
if [ -f "teledistacco_config_rut230_ssh_poll.yaml" ]; then
  grep -E "modem_type|ssh_host|ssh_user|send_path" \
    teledistacco_config_rut230_ssh_poll.yaml
else
  echo "  File config non trovato"
fi
```

### Esegui diagnostica

```bash
cd /home/corna/teledistacco
bash diagnostica.sh
```

---

## 6. Flusso decision per scegliere il metodo

```
┌─ Hai un modem connesso fisicamente al Raspberry?
│
├─ NO
│  └─ Usa SSH tunneling (RACCOMANDATO per RUT230)
│     cmd: python3 modem_sms_enhanced.py --ssh-host 192.168.6.208
│     config: modem_type: "teltonika_ssh_poll"
│     servizio: teledistacco-rut230-sshpoll.service
│
└─ SI (es. Iono Pi con modem USB)
   ├─ Verifica permessi: ls -la /dev/ttyUSB*
   │  └─ Permission denied?
   │     └─ sudo usermod -aG dialout corna; exit; ssh corna@...
   │
   └─ Usa seriale locale
      cmd: python3 modem_sms_enhanced.py --port /dev/ttyUSB0 --init
      config: modem_type: "modem_sms"  (locale)
```

---

## 7. Test end-to-end RUT230 SSH polling

### Step 1: Verifica SSH

```bash
sshpass -p "Corna2025" ssh root@192.168.6.208 "gsmctl -S -t"
# Output: <current>,<max> SMS in memoria
```

### Step 2: Test lettura SMS via python

```bash
cd /home/corna/teledistacco

python3 modem_sms_enhanced.py \
  --ssh-host 192.168.6.208 \
  --ssh-user root \
  --ssh-pass "Corna2025" \
  --list-sms
```

Output atteso:
```
[2026-03-06 10:15:30] modem_sms [INFO] Utilizzando SSH transport: 192.168.6.208
[2026-03-06 10:15:30] modem_sms [INFO] Lettura SMS...
#1 | +393427922612 | 26/03/06,10:12:00+08 | Test SMS
```

### Step 3: Attiva servizio systemd

```bash
sudo systemctl status teledistacco-rut230-sshpoll.service
sudo systemctl start teledistacco-rut230-sshpoll.service
sudo journalctl -u teledistacco-rut230-sshpoll.service -f
```

### Step 4: Invia SMS di test

Invia dal telefono autorizzato:
```
utenza IT001Eufficio stato Input - Output
```

Verifica risposta entro ~15 secondi.

---

## 8. Errori comuni e soluzioni

| Errore | Causa | Soluzione |
|--------|-------|----------|
| `Permission denied: /dev/ttyS0` | Utente non nel gruppo dialout | `sudo usermod -aG dialout corna; exit; ricollegati` |
| `microcom: command not found` | Pacchetto non installato | `sudo apt-get install -y microcom` |
| `SSH Connection refused` | Router SSH non attivo | Verifica SSH nel router WebUI |
| `SSH password wrong` | Credenziali errate | Controlla file config YAML |
| `No module named paramiko` | Dipendenza mancante | `pip3 install paramiko --break-system-packages` |
| `AT ERROR: TIMEOUT` | Modem non risponde | Controlla modem on/off, baud rate |
| `SMS not sent` | Errore invio | Controlla numero destinatario (E.164 con +) |

---

## 9. Comandi di manutenzione

### Monitora servizio

```bash
# Log in tempo reale
ssh corna@192.168.6.209 'sudo journalctl -u teledistacco-rut230-sshpoll.service -f'

# Ultimi 50 log
ssh corna@192.168.6.209 'sudo journalctl -u teledistacco-rut230-sshpoll.service -n 50 --no-pager'

# Ricerca errori
ssh corna@192.168.6.209 'sudo journalctl -u teledistacco-rut230-sshpoll.service -p err'
```

### Recupera audit log

```bash
scp corna@192.168.6.209:/home/corna/teledistacco/teledistacco_audit* .
```

### Restart servizio

```bash
ssh corna@192.168.6.209 'sudo systemctl restart teledistacco-rut230-sshpoll.service'
```

### Reset stato SMS (antiduplicazione)

```bash
ssh corna@192.168.6.209 'rm /home/corna/teledistacco/teledistacco_seen_rut230_ssh_poll.json'
```

---

## 10. Glossario

| Termine | Significato |
|---------|-----------|
| `dialout` | Gruppo Unix che ha accesso a porte seriali (`/dev/ttyS*`) |
| `microcom` | Terminale seriale minimale (debug, non automazione) |
| `ssh_poll` | Polling degli SMS del router via SSH |
| `E.164` | Formato numeri internazionali (es. `+393427922612`) |
| `/dev/ttyS0` | Porta seriale UART hardware (es. su Raspberry Pi) |
| `/dev/ttyUSB0` | Porta seriale USB emulata (es. modem USB) |
| `CMGL` | Comando AT per listare SMS |
| `CMGS` | Comando AT per inviare SMS |
| `mobifd` | Daemon modem moderno (RUT240) |
| `gsmd` | Daemon modem legacy (RUT230) |

---

## 11. Riferimenti

- [Pyserial docs](https://pyserial.readthedocs.io/)
- [Paramiko SSH](https://docs.paramiko.org/)
- [Raspberry Pi GPIO groups](https://www.raspberrypi.com/documentation/computers/remote-access.html)
- [Teltonika RUT230 AT commands](https://www.teltonika-networks.com/)
