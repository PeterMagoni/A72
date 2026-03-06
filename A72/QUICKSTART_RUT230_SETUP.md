# QUICKSTART — RUT230 SSH Polling + Permessi Seriale

**Data:** 6 Marzo 2026  
**Setup:** Raspberry Pi A72-6 + Teltonika RUT230 (firmware 00.01.10)

---

## 🎯 Obiettivo

Configurare il Raspberry Pi per **polling SMS da RUT230 via SSH** con risposta automatica.

Metodo: **SSH tunneling** (NO seriale locale, NO microcom, SOLO SSH).

---

## 📋 Checklist Rapida

### Prerequisiti (verifica prima di iniziare)

- [ ] Raspberry Pi raggiungibile via SSH (`ssh corna@192.168.6.209`)
- [ ] Router RUT230 raggiungibile via SSH (`ssh root@192.168.6.208`)
- [ ] Username/password SSH coretti:
  - Raspberry: `corna` / `corna`
  - Router: `root` / `Corna2025`
- [ ] IP statico Raspberry: `192.168.6.209`
- [ ] IP router: `192.168.6.208`

---

## 🚀 Setup in 5 minuti

### 1️⃣ Copia file di setup

Dal tuo PC Windows:

```powershell
cd C:\Users\peter.CORNASRL\Documents\pi_corna\A72

# Copia lo script di setup
scp SETUP_SERIAL_RUT230_POLLING.sh corna@192.168.6.209:/home/corna/

# Copia la versione enhanced di modem_sms.py (opzionale, solo per debug)
scp modem_sms_enhanced.py corna@192.168.6.209:/home/corna/teledistacco/
```

### 2️⃣ Esegui lo script di setup automatico

```bash
ssh corna@192.168.6.209

# Esegui setup
bash SETUP_SERIAL_RUT230_POLLING.sh 192.168.6.209 corna 192.168.6.208

# Output atteso: "Setup completato!" + istruzioni prossimi passi
```

### 3️⃣ Configura SMS Gateway sul router (RUT230 WebUI)

```
http://192.168.6.208:8080 (oppure https://192.168.6.208)
Accesso: admin / admin (oppure root / password)

Sezione: Services > SMS Gateway > Forward to HTTP
  URL: http://192.168.6.209:5000/sms/webhook
  Method: POST
  [Enable]
```

### 4️⃣ Monitora i log

```bash
ssh corna@192.168.6.209 'sudo journalctl -u teledistacco-rut230-sshpoll.service -f'
```

Attendi il messaggio:
```
[... ] Webhook Flask avviato su 0.0.0.0:5000
```

### 5️⃣ Test SMS

Invia dal telefono autorizzato:
```
utenza IT001Eufficio stato Input - Output
```

Dovresti ricevere risposta entro ~15 secondi.

---

## 🔧 Se lo script non funziona

### Errore: Permission denied SSH

```bash
# Verifica che il file ha permessi esecuzione
chmod +x SETUP_SERIAL_RUT230_POLLING.sh

# Esegui con bash esplicito
bash SETUP_SERIAL_RUT230_POLLING.sh
```

### Errore: SSH Authentication failed

```bash
# Verifica credenziali router
sshpass -p "Corna2025" ssh -o ConnectTimeout=5 root@192.168.6.208 "echo OK"

# Se fallisce, reboot router (password torna a default)
# oppure accedi via WebUI per resettare
```

### Errore: Module not found (paramiko, yaml, etc.)

Lo script installa automaticamente. Se fallisce:

```bash
ssh corna@192.168.6.209 "sudo apt-get install -y python3-paramiko python3-yaml python3-flask"
```

### Errore: Webhook non in ascolto su porta 5000

```bash
ssh corna@192.168.6.209
sudo systemctl status teledistacco-rut230-sshpoll.service
sudo journalctl -u teledistacco-rut230-sshpoll.service -n 50
```

---

## 📁 File creati durante setup

Dopo l'esecuzione dello script avrai:

```
/home/corna/teledistacco/
├── teledistacco_sms_responder.py
├── teledistacco_config_rut230_ssh_poll.yaml
├── teledistacco_seen_rut230_ssh_poll.json (creato al primo run)
├── teledistacco_audit_rut230_ssh_poll.jsonl (log audit)
├── teledistacco_audit_rut230_ssh_poll.csv (log in CSV)
├── teledistacco_rut230_sshpoll.log (opzionale)
└── teledistacco_rut230_sshpoll.err.log (opzionale)

/etc/systemd/system/
└── teledistacco-rut230-sshpoll.service
```

---

## 📊 Comandi di diagnostica

### Stato servizio

```bash
ssh corna@192.168.6.209 'sudo systemctl status teledistacco-rut230-sshpoll.service'
```

Output atteso:
```
● teledistacco-rut230-sshpoll.service - Teledistacco RUT230 SSH Poll
   Loaded: loaded (...)
   Active: active (running) ...
```

### Test webhook manuale

```bash
curl -X POST http://192.168.6.209:5000/sms/webhook \
  -d "number=%2B393427922612&text=DISTACCO+utenza+IT001Eufficio"
```

Dovrebbe ricevere un JSON di conferma.

### Leggi ultimi log

```bash
ssh corna@192.168.6.209 'tail -50 /home/corna/teledistacco/teledistacco_audit_rut230_ssh_poll.jsonl | jq'
```

(Se `jq` non disponibile, ometti `| jq`)

---

## 🔐 ATTENZIONE: Permessi Seriale

**Non serve la seriale locale per il polling SSH.**

Se però vedi errori come:
```
-bash: /dev/ttyS0: Permission denied
-bash: microcom: command not found
```

Non è un blocco per il polling SSH. Questi errori sono:
- ✅ OK per il polling SSH (non serve la seriale)
- ❌ Problema SOLO se volessi accedere alla seriale locale

Se comunque vuoi risolvere:

```bash
ssh corna@192.168.6.209
sudo usermod -aG dialout corna
exit
# Ricollegati per attivare i permessi
ssh corna@192.168.6.209
```

---

## 📝 Configurazione personalizzata

Se hai necessità di modificare la configurazione:

```bash
ssh corna@192.168.6.209 "nano /home/corna/teledistacco/teledistacco_config_rut230_ssh_poll.yaml"
```

Campi che puoi personalizzare:

```yaml
site:
  pod_code: "IT001Eufficio"        # ← Cambio nome sito
  plant_name: "RUT230 Local Test"  # ← Cambio descrizione

system:
  whitelist:
    - "+393427922612"              # ← Aggiungi numeri autorizzati

teltonika:
  ssh_password: "Corna2025"        # ← Se password diversa
  send_path: "/cgi-bin/sms_api"    # ← Lascia così per RUT230
```

Dopo i cambi:
```bash
sudo systemctl restart teledistacco-rut230-sshpoll.service
```

---

## 🐛 Troubleshooting avanzato

Per una guida completa di troubleshooting, vedi: **TROUBLESHOOTING_SERIALE_SSH.md**

Problemi comuni:
| Sintomo | Soluzione |
|---------|----------|
| SMS ricevuto ma nessuna risposta | Verifica webhook on on router (WebUI SMS Gateway) |
| "Numero non autorizzato" | Aggiungi numero alla `whitelist` nel YAML |
| Servizio non parte | `ssh corna@... "sudo systemctl status ... " per vedere errore` |
| Timeout SSH | Verifica firewall router, SSH deve essere accessibile |

---

## 📞 Comandi SMS disponibili

Una volta configurato, puoi inviare:

| SMS | Azione |
|-----|--------|
| `DISTACCO utenza IT001Eufficio` | Attiva relè OUT1 |
| `RIPRISTINO utenza IT001Eufficio` | Disattiva relè OUT1 |
| `utenza IT001Eufficio stato Input - Output` | Leggi stato GPIO |
| `RESET utenza IT001Eufficio` | Reset dello stato |

---

## 📦 File di progetto

| File | Descrizione |
|------|-----------|
| `SETUP_SERIAL_RUT230_POLLING.sh` | **Setup automatico** (esegui questo!) |
| `modem_sms_enhanced.py` | Versione enhanced per debug |
| `teledistacco_config_rut230_ssh_poll.yaml` | Config per RUT230 SSH polling |
| `teledistacco-rut230-sshpoll.service` | File servizio systemd |
| `TROUBLESHOOTING_SERIALE_SSH.md` | Guida completa di troubleshooting |

---

## ✅ Prossimi step dopo setup

1. [ ] Verifica webhook attivo: `curl http://192.168.6.209:5000/sms/webhook`
2. [ ] Configura SMS Gateway sul router
3. [ ] Testa SMS di prova
4. [ ] Monitora log: `journalctl -u teledistacco-rut230-sshpoll.service -f`
5. [ ] Recupera audit log per verifica

---

## 📞 Supporto

Se hai problemi:

1. Leggi **TROUBLESHOOTING_SERIALE_SSH.md**
2. Verifica i log: `sudo journalctl -u teledistacco-rut230-sshpoll.service`
3. Testa SSH manuale: `sshpass -p "Corna2025" ssh root@192.168.6.208 "echo OK"`
4. Testa webhook: `curl -X POST http://192.168.6.209:5000/sms/webhook -d "number=...&text=..."`

---

**Fine QUICKSTART**

Domande? Consulta TROUBLESHOOTING_SERIALE_SSH.md per una guida completa.
