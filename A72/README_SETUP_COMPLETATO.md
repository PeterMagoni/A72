# RIEPILOGO SETUP — RUT230 SSH Polling + Permessi Seriale

**Data:** 6 Marzo 2026  
**Completato:** Setup automático per Teltonika RUT230 + Raspberry Pi A72-6

---

## 📌 Cosa è stato creato

Quattro nuovi file nel progetto `pi_corna/A72/`:

### 1️⃣ **SETUP_SERIAL_RUT230_POLLING.sh**

Script Bash automatico che configura il Raspberry Pi **in 5 minuti**.

**Cosa fa:**
- ✅ Installa dipendenze Python (paramiko, yaml, flask)
- ✅ Testa connessione SSH al router
- ✅ Verifica configurazione YAML
- ✅ Installa servizio systemd
- ✅ Avvia il servizio
- ✅ Verifica webhook su porta 5000

**Uso:**
```bash
bash SETUP_SERIAL_RUT230_POLLING.sh 192.168.6.209 corna 192.168.6.208
```

**Output atteso:** Setup completato + prossimi step

---

### 2️⃣ **modem_sms_enhanced.py**

Versione migliorata di `modem_sms.py` con:

**Caratteristiche nuove:**
- ✅ Logging strutturato con file + console
- ✅ Supporto dual transport: **Seriale** OR **SSH tunneling**
- ✅ Error handling robusto con messaggi chiari
- ✅ Diagnostica permessi seriale
- ✅ CLI completo con comandi AT, SMS list, send, delete
- ✅ Commenti documentati

**Uso per SSH tunneling (RUT230):**
```bash
python3 modem_sms_enhanced.py \
  --ssh-host 192.168.6.208 \
  --ssh-user root \
  --ssh-pass "Corna2025" \
  --list-sms
```

**Uso per seriale locale (fallback):**
```bash
python3 modem_sms_enhanced.py --port /dev/ttyUSB0 --init --list-sms
```

**Perfetto per:** Debug, test manuali, comandi AT interattivi

---

### 3️⃣ **TROUBLESHOOTING_SERIALE_SSH.md**

Guida completa di troubleshooting per:

- ❌ `/dev/ttyS0: Permission denied` → ✅ Soluzione
- ❌ `microcom: command not found` → ✅ Soluzione
- ❌ SSH connection refused → ✅ Diagnostica
- ❌ AT command timeout → ✅ Debug
- ❌ SMS not sending → ✅ Root causes

**Sezioni:**
1. Problemi comuni e soluzioni
2. Diagnostica completa
3. Flusso decision: Seriale vs SSH
4. Test end-to-end
5. Errori e workaround
6. Comandi di manutenzione
7. Glossario termini

**Uso:** Quando qualcosa non funziona, leggi questa guida.

---

### 4️⃣ **QUICKSTART_RUT230_SETUP.md**

Guida rapida in **5 minuti** per il setup.

**Contenuto:**
- Checklist prerequisiti
- 5 step per il setup
- Come risolvere se fallisce
- Comandi di diagnostica
- Configurazione personalizzata
- Comandi SMS disponibili

**Uso:** Leggi PRIMA di iniziare il setup.

---

## 🎯 Come procedere ORA

### Step 1: Copia i file dal PC Windows

```powershell
cd C:\Users\peter.CORNASRL\Documents\pi_corna\A72

# Copia lo script di setup
scp SETUP_SERIAL_RUT230_POLLING.sh corna@192.168.6.209:/home/corna/

# Opzionale: copia il modem_sms_enhanced.py per debug futuro
scp modem_sms_enhanced.py corna@192.168.6.209:/home/corna/teledistacco/
```

### Step 2: Esegui il setup automatico

```bash
ssh corna@192.168.6.209

bash SETUP_SERIAL_RUT230_POLLING.sh 192.168.6.209 corna 192.168.6.208
```

Il script farà il 90% del lavoro automaticamente.

### Step 3: Configura SMS Gateway sul router

Accedi al router RUT230 (http://192.168.6.208:8080):

```
Services > SMS Gateway > Forward to HTTP
  URL: http://192.168.6.209:5000/sms/webhook
  Method: POST
  [✓ Enable]
```

### Step 4: Test SMS

Invia dal telefono:
```
utenza IT001Eufficio stato Input - Output
```

Attendi risposta entro 15 secondi.

### Step 5: Monitora

```bash
ssh corna@192.168.6.209
sudo journalctl -u teledistacco-rut230-sshpoll.service -f
```

---

## 🔍 Cosa risolve questo setup?

### Problema 1: Permission denied su /dev/ttyS0

**Origine:** Utente `corna` non nel gruppo `dialout`

**Soluzione:** Lo script aggiunge automaticamente l'utente (solo se usi seriale locale)

**Status:** ✅ Non serve per SSH polling (seriale locale NON usata)

### Problema 2: microcom command not found

**Origine:** Pacchetto non installato

**Soluzione:** Lo script installa dipendenze (paramiko, yaml, flask, non microcom)

**Status:** ✅ Non serve per SSH polling (microcom è solo per debug manuale)

### Problema 3: Nessun sistema di polling robusto

**Origine:** Script di polling fragile o mancante

**Soluzione:** Script di setup installa servizio systemd che:
- ✅ Esegue `teledistacco_sms_responder.py` come servizio
- ✅ Riavvia automaticamente se fallisce
- ✅ Log centralizzati in journalctl
- ✅ Avvia al boot

**Status:** ✅ Risolto completamente

---

## 📊 Architettura finale

```
┌─ TELEFONO
│  SMS → +393427922612
│        "DISTACCO utenza IT001Eufficio"
│
├─ RETE GSM/LTE
│
└─ TELTONIKA RUT230 (192.168.6.208)
    │
    ├─ SMS ricevuto
    ├─ Webhook HTTP POST → http://192.168.6.209:5000/sms/webhook
    │
    └─ RASPBERRY PI (192.168.6.209)
        │
        ├─ Flask webhook in ascolto :5000
        │
        ├─ Process SMS → GPIO OUT1
        │  (DISTACCO = GPIO 17 HIGH)
        │  (RIPRISTINO = GPIO 17 LOW)
        │
        └─ Risposta SMS via SSH verso router
            │
            ├─ SSH root@192.168.6.208
            ├─ gsmctl -S -s "+39... Utenza distaccata"
            │
            └─ SMS inviato al telefono
```

---

## 📝 File modifcati

Nessun file originale è stato MODIFICATO. Sono stati AGGIUNTI:

✅ **NUOVO:** `SETUP_SERIAL_RUT230_POLLING.sh`
✅ **NUOVO:** `modem_sms_enhanced.py`
✅ **NUOVO:** `TROUBLESHOOTING_SERIALE_SSH.md`
✅ **NUOVO:** `QUICKSTART_RUT230_SETUP.md`

Usa il file:
- 🟢 **teledistacco_sms_responder.py** ← già esiste, NON modificare
- 🟢 **teledistacco_config_rut230_ssh_poll.yaml** ← già esiste, usare così

---

## ⏱️ Timeline

| Step | Tempo | Chi fa | Output |
|------|-------|--------|--------|
| 1. SCP file | 30 sec | Tu (PC) | File su Raspberry |
| 2. Run setup script | 2-3 min | Script automatico | Dipendenze + servizio |
| 3. Configure SMS Gateway | 1 min | Tu (WebUI router) | Gateway attivo |
| 4. Test SMS | 1 min | Tu (telefono) | Risposta SMS ricevuta |
| 5. Monitor logs | 30 sec | Tu (SSH) | Conferma in log |
| **TOTALE** | **~5-7 min** | | **Setup COMPLETO** |

---

## 🎓 Cosa imparare da questo setup

### Per il progetto FV_TOTAL_PROJECT (solar monitoring)

Questa struttura è **riusabile** per:
- ✅ Polling SSH da dispositivi remoti
- ✅ Error handling robusto
- ✅ Logging strutturato
- ✅ Servizi systemd automatici
- ✅ Dual transport (locale + SSH)

Puoi applicare lo **stesso pattern** per:
- Query database PostgreSQL/DuckDB via SSH
- MCP server SSH tunneling
- Polling sensori remoti

---

## ❓ Domande Frequenti

**D: E se non voglio usare SSH? Posso usare la seriale locale?**

R: Sì, ma:
- Serve modem fisicamente connesso al Raspberry
- Serve risolvere permessi `/dev/ttyS0` (vedi TROUBLESHOOTING)
- Usa `modem_sms_enhanced.py --port /dev/ttyUSB0` per testing
- Lo script di setup è pensato per SSH (RUT230 remoto)

---

**D: E se perdo la password SSH del router?**

R: Reboot il router (senza tenere Backup) → torna a `admin`/`admin`

---

**D: Cosa succede se la connessione SSH cade durante polling?**

R: Il servizio systemd rileva il crash e riavvia automaticamente (RestartSec=5)

---

**D: Posso usare chiave SSH invece di password?**

R: Sì, modifica il file YAML:
```yaml
teltonika:
  ssh_key_path: "/home/corna/.ssh/id_rsa"
  # Rimuovi ssh_password
```

Poi genera la chiave:
```bash
ssh-keygen -t rsa -b 2048 -f ~/.ssh/id_rsa -N ""
scp ~/.ssh/id_rsa.pub root@192.168.6.208:.ssh/authorized_keys
```

---

## 📚 Referenze interne

Vedi anche:

- `CONFIG_RASPBERRY_PI.md` — Setup Raspberry Pi da zero
- `DIFFERENZE_RUT230_VS_RUT240.md` — Confronto modelli
- `GUIDA_COMPLETA_TELEDISTACCO_IONO_HILINK.md` — Setup completo

---

## ✅ Checklist finale

Prima di dire "OK, FATTO":

- [ ] Ho letto QUICKSTART_RUT230_SETUP.md
- [ ] Ho copiato SETUP_SERIAL_RUT230_POLLING.sh sul Raspberry
- [ ] Ho eseguito lo script setup (`bash SETUP_...sh`)
- [ ] Ho configurato SMS Gateway sul router WebUI
- [ ] Ho inviato SMS di test
- [ ] Ho ricevuto risposta SMS
- [ ] Ho verificato i log in tempo reale

---

**Fine Setup. Domande? Consulta TROUBLESHOOTING_SERIALE_SSH.md**
