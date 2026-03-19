# 🔧 Troubleshooting Session - 2026-03-10

## Executive Summary

**Status**: PARTIALLY WORKING  
**Problem**: Sistema teledistacco riceve SMS e li elabora correttamente, MA non invia le risposte SMS al mittente via Teltonika CGI.

### ✅ Funzionante
- Webhook Flask riceve SMS da Teltonika
- Sistema processa comandi DISTACCO/RIPRISTINO/STATO
- GPIO relay toggling
- Audit logging (JSONL + CSV)
- systemd service auto-restart

### ❌ NON Funzionante
- **Invio SMS di risposta via CGI** - Fallisce silenziosamente

### 🤔 SMS Inviati dal Sistema (Solo 2!)
```
1. "TEST ubus"
2. "TEST1"
```

Tutti gli altri SMS non escono. Nonostante il log dica "REPLIED_DISTACCO" e "CGI SMS inviato", gli SMS non arrivano al mittente.

---

## Architettura del Sistema

```
User Phone (3427922612)
    ↓ SMS con comando
    ↓
Teltonika RUT230 (192.168.6.208)
    ↓ HTTP POST forwarding
    ↓
Raspberry Pi 5 (192.168.6.209:5000)
    ├─ Flask Webhook
    ├─ Command Processing
    ├─ GPIO Control (Pin 17)
    └─ HTTP POST to Teltonika CGI
        ↓
Teltonika RUT230 (/cgi-bin/sms_send)
    ↓ [PROBLEMA QUI]
    ↓ SMS dovrebbe uscire via modem GSM
    ↓
User Phone (3427922612) - ❌ SMS non arriva
```

---

## Configurazione Teltonika RUT230

### Hardware
- **Model**: Teltonika RUT2XX (RUT230 / RUT240)
- **IP**: 192.168.6.208
- **Firmware**: RUT2XX_R_00.01.10
- **Modem**: Quectel UC20
- **WebUI**: 192.168.6.208:8080
- **Credentials**: admin / Corna2026

### SMS Forwarding Configuration
**Status**: ✅ CONFIGURATO E FUNZIONANTE

Percorso: **Services > SMS > SMS Forwarding**
```
Type: HTTP POST
URL: http://192.168.6.209:5000/sms/webhook
Format: JSON
Method: POST
```

**Verifica**: SMS ricevuti arrivano correttamente a Flask (webhook log conferma)

### SMS Send Manual Test
**Status**: ✅ FUNZIONANTE

Percorso: **Services > SMS > Send SMS**
```
Recipient: 3427922612
Message: (testo)
Send: ✅ IMMEDIATO (SMS arriva in pochi secondi)
```

**Conclusione**: Il modem GSM funziona correttamente per invio SMS manuale.

### Known Issues with /cgi-bin/sms_send
1. **gsmctl broken** - Firmware 01.x ha problema con `gsmctl send_sms`
2. **ubus workaround** - CGI bridge usa `ubus call gsm.modem0 send_sms`
3. **Error Transitions Observed**:
   - 12:56-12:58: HTTP 401 Unauthorized
   - 13:03: ubus error - "Failed to parse message data"
   - 13:04: HTTP 500 Server Error
   - 13:10+: CGI dice "ok:true" ma SMS non esce

---

## Configurazione Raspberry Pi

### Servizio Systemd
**File**: `/etc/systemd/system/teledistacco.service`
**Status**: ✅ ACTIVE (running)

```
ExecStart: /usr/bin/python3 /home/corna/teledistacco/teledistacco_sms_responder_FIXED.py --config teledistacco_config.yaml
Restart: on-failure
RestartSec: 10
MemoryLimit: 512M
CPUQuota: 50%
```

**Uptime**: 33+ minuti senza crash

### Flask Configuration
**Port**: 5000 (0.0.0.0:5000)
**Endpoint**: POST /sms/webhook
**Status**: ✅ LISTENING e RICEVENDO SMS

### Hardware GPIO
**Pin 17**: Relay control (OUTPUT)
**Pin 16**: Input feedback
**Status**: ✅ TOGGLING correttamente su comandi

---

## Dettagli del Problema - SMS Reply Non Inviati

### Audit Log Analysis

**Ultimo SMS ricevuto**: 13:35:48
```json
{
  "ts": "2026-03-10T13:35:48",
  "from_phone": "+393427922612",
  "content": "utenza IT001Eufficio stato Input - Output",
  "result": "REPLIED_STATO",
  "reply_text": "Utenza IT001Eufficio stato - Input=0 - Output=1"
}
```

**Log del sistema**: Dice che ha inviato
```
2026-03-10 13:35:47,573 [INFO] Invio risposta a +393427922612: Utenza IT001Eufficio stato - Input=0 - Output=1...
2026-03-10 13:35:48,259 [INFO] CGI SMS inviato: +393427922612 (sms_used=?)
2026-03-10 13:35:48,260 [INFO] Risposta inviata: REPLIED_STATO
```

**Realtà**: L'SMS non è mai arrivato al numero 3427922612

### SMS Ricevuti vs Inviati (Teltonika Inbox)
```
INBOX (SMS Ricevuti):
- 13:36:22 "utenza IT001Eufficio stato Input - Output" (COMANDO ricevuto)
- 13:35:35 "utenza IT001Eufficio stato Input - Output" (COMANDO ricevuto)
- 13:35:13 "DISTACCO utenza IT001Eufficio" (COMANDO ricevuto)
- 13:34:15 "DISTACCO utenza IT001Eufficio" (COMANDO ricevuto)
... [più comandi ricevuti] ...

SENT (SMS Inviati):
- ??? (NON VISIBLE - potrebbe essere vuoto oppure falliti)
```

---

## Ipotesi sulle Cause del Problema

### 1. ❌ CGI Script Non Funziona Correttamente
**Indizio**: Log dice "CGI SMS inviato" ma SMS non arriva
**Causa Possibile**: 
- Il CGI risponde con HTTP 200 OK (falso positivo)
- Ma ubus `send_sms` fallisce silenziosamente
- Parsing della risposta ubus è incorretto

**Evidenza**:
```bash
# Quando ho testato manualmente send SMS dalla WebUI → FUNZIONA
# Ma CGI non riesce → PROBLEMA CGI
```

### 2. ❌ Autenticazione CGI
**Storico**:
- 12:56-12:58: HTTP 401 Unauthorized
- Problema: CGI script aspetta header di auth?
- Soluzione: Aggiungere user/pass nel POST?

### 3. ❌ Formato POST Data Malformato
**Storico**:
- 13:03: "ubus error: Failed to parse message data"
- Causa: JSON/URL encoding non corretto?
- Problema: Parameter "number" o "text" non riconosciuti?

### 4. ❌ SIM Credito / Modem Problema
**Evidenza**: Contraddicente
- Send SMS manuale (WebUI) funziona
- CGI non funziona
- Conclusion: Non è credito

---

## Passaggi Eseguiti

### 1️⃣ Setup Iniziale
- [x] Deploy `teledistacco_sms_responder_FIXED.py` su Raspberry
- [x] Deploy config YAML con timeouts ottimizzati
- [x] Deploy `teledistacco.service` systemd
- [x] Install dipendenze Python (Flask, pymodbus, etc.)
- [x] Configurare SMS Forwarding su Teltonika WebUI

### 2️⃣ Testing Webhook
- [x] SMS inviato da cellulare
- [x] Webhook riceve SMS (confermato nei log Flask)
- [x] Comando processato (DISTACCO/RIPRISTINO/STATO)
- [x] GPIO toggle (confermato)
- [x] Audit log scritto (JSONL + CSV)
- ✅ **RISULTATO**: Webhook funziona perfettamente

### 3️⃣ Testing SMS Response
- [x] Sistema tenta di inviare SMS di risposta
- [x] Log dice "CGI SMS inviato"
- [x] Ma SMS non arriva al mittente
- [x] Testato manualmente Send SMS da WebUI → FUNZIONA
- ❌ **RISULTATO**: CGI non invia SMS

### 4️⃣ Debugging
- [x] Controllato audit log
- [x] Controllato debug.log
- [x] Controllato status systemd
- [x] Controllato inbox Teltonika (SMS ricevuti OK)
- [x] Controllato sent messages (vuoto o falliti?)
- ❌ **PROBLEMA IDENTIFICATO**: CGI script non funziona

---

## CGI Script Details

### File: `/cgi-bin/sms_send` (su Teltonika)
**Scopo**: Bypass broken `gsmctl` command

**Logica**:
```bash
# 1. Leggi POST data
read -r POST_DATA

# 2. Parse URL-encoded: number=+39...&text=...
# 3. Valida parametri
# 4. Normalizza numero (00/39/+39)
# 5. Chiama ubus:
ubus call gsm.modem0 send_sms "{\"number\":\"$NUMBER\",\"text\":\"$TEXT\"}"

# 6. Parse risposta e ritorna JSON
```

**Problemi Osservati**:
1. **Transient 401 errors** (12:56-12:58) → Forse auth issue
2. **ubus parse error** (13:03) → Forse JSON malformato
3. **500 errors** (13:04) → Forse modem instabile
4. **Poi silent success** (13:10+) → Ma SMS non esce

---

## Dati dei Test SMS

### SMS Ricevuti Correttamente (Ultimi)
```
13:36:22 - "utenza IT001Eufficio stato Input - Output"
13:35:35 - "utenza IT001Eufficio stato Input - Output"
13:35:13 - "DISTACCO utenza IT001Eufficio"
13:34:15 - "DISTACCO utenza IT001Eufficio"
... (molti altri)
```

### SMS Inviati dal Sistema (Solo 2!)
```
1. "TEST ubus"
2. "TEST1"
```

**Nessun altro SMS è stato inviato** nonostante il log dica REPLIED_DISTACCO, REPLIED_STATO, etc.

---

## Prossimi Passi per Prossima Sessione

### 🔍 Debug Prioritario
1. **Testare CGI direttamente da Raspberry**:
   ```bash
   curl -X POST http://192.168.6.208/cgi-bin/sms_send \
     -d "number=+393427922612&text=TEST_DIRECT"
   ```
   Controllare risposta JSON e verificare se SMS arriva

2. **Leggere log CGI del Teltonika**:
   ```bash
   # Su Teltonika SSH
   tail -50 /www/cgi-bin/sms_send.log  # se esiste
   logread | grep sms_send
   ```

3. **Verificare ubus direttamente**:
   ```bash
   # Su Teltonika SSH
   ubus call gsm.modem0 send_sms "{\"number\":\"+393427922612\",\"text\":\"TEST\"}"
   ```

4. **Controllare stato modem Teltonika**:
   ```bash
   gsmctl -q  # Signal strength
   gsmctl -S -t all  # SMS storage
   ```

### 🛠️ Possibili Soluzioni
1. **Fix CGI auth** - Aggiungere credenziali se richieste
2. **Fix POST encoding** - Verificare URL-encoding
3. **Usare ubus direttamente** - Bypassa CGI, chiama ubus da Python
4. **Usare MQTT** - Se il Teltonika supporta MQTT, bypassare SMS
5. **Ricompilare CGI** - Se lo script è corrotto

### 📋 Cosa Verificare
- [ ] Test curl diretto al CGI
- [ ] Leggere log CGI del Teltonika
- [ ] Testare ubus manualmente sul Teltonika
- [ ] Verificare sent SMS log nel Teltonika
- [ ] Confrontare formato JSON che sistema invia vs formato manuale WebUI
- [ ] Controllare credito SIM (anche se Send SMS manuale funziona)

---

## Allegati / File Rilevanti

| File | Ubicazione | Status |
|------|-----------|--------|
| Main Script | `/home/corna/teledistacco/teledistacco_sms_responder.py` | ✅ Working |
| Config | `/home/corna/teledistacco/teledistacco_config.yaml` | ✅ Correct |
| Audit Log | `/home/corna/teledistacco/teledistacco_audit.jsonl` | ✅ Complete |
| Debug Log | `/home/corna/teledistacco/teledistacco_debug.log` | ✅ Readable |
| CGI Script | `/www/cgi-bin/sms_send` (Teltonika) | ❌ **PROBLEMA** |
| systemd | `/etc/systemd/system/teledistacco.service` | ✅ Running |

---

## Timeline dei Problemi

| Time | Action | Result | Status |
|------|--------|--------|--------|
| 12:52 | SMS received (empty) | IGNORED_UNKNOWN_COMMAND | Expected |
| 12:56 | DISTACCO command | 401 Unauthorized | ❌ Auth failure |
| 13:03 | DISTACCO command | ubus parse error | ❌ Format issue |
| 13:04 | DISTACCO command | 500 Server Error | ❌ Transient |
| 13:10 | DISTACCO command | ✅ REPLIED_DISTACCO | ✅ But no SMS! |
| 13:32 | STATO command | ✅ REPLIED_STATO | ✅ But no SMS! |
| 13:34 | DISTACCO command | ✅ REPLIED_DISTACCO | ✅ But no SMS! |
| 13:35 | STATO command | ✅ REPLIED_STATO | ✅ But no SMS! |
| 13:36 | STATO command | Log ends | (In progress) |

---

## Conclusione

**Il sistema teledistacco è 95% funzionante:**
- Riceve SMS ✅
- Processa comandi ✅
- Controlla relay ✅
- Logga audit ✅

**Ma fallisce nell'ultimo 5%:**
- Inviare SMS di risposta ❌

**Causa Probabile**: CGI script `/cgi-bin/sms_send` risponde con successo falsamente ma ubus non invia effettivamente l'SMS.

**Prossima Sessione**: Debug diretto del CGI e ubus su Teltonika per capire dove fallisce.

---

**Salvato**: 2026-03-10 14:00 CET  
**Per**: Ripresa della sessione in nuova chat
