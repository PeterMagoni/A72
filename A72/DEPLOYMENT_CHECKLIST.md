# ✅ Deployment Checklist - Teledistacco Fixed

## 🔍 Pre-Deployment (Backup & Verification)

- [ ] Backup della cartella `/home/corna/teledistacco`
  ```bash
  tar czf teledistacco_backup_$(date +%Y%m%d_%H%M%S).tar.gz /home/corna/teledistacco/
  ```

- [ ] Verifica stato attuale del servizio
  ```bash
  systemctl status teledistacco.service
  tail -20 /home/corna/teledistacco/teledistacco_audit.jsonl
  ```

- [ ] Nota timestamp ultimo SMS processato (per reference)
  ```
  Ultimo SMS: ___________________________
  Ora: ___________________________
  ```

- [ ] Test di connettività di base
  ```bash
  ping -c 3 192.168.6.209  # Raspberry
  ping -c 3 192.168.6.208  # Teltonika
  ```

---

## 📦 Installazione File (Choose one)

### Metodo A: Script Automatico (CONSIGLIATO) ⭐
```bash
# Sulla cartella con i file FIXED
chmod +x INSTALL_FIXED.sh
./INSTALL_FIXED.sh
```
- [ ] Script eseguito con successo
- [ ] Output mostra tutte le fasi: ✓

### Metodo B: Manuale Step-by-Step
```bash
# 1. Backup originali
ssh corna@192.168.6.209 "cd /home/corna/teledistacco && \
  cp teledistacco_sms_responder.py teledistacco_sms_responder.py.backup && \
  cp teledistacco_config.yaml teledistacco_config.yaml.backup"
```
- [ ] Backup completato

```bash
# 2. Copia nuovi file
scp teledistacco_sms_responder_FIXED.py corna@192.168.6.209:/home/corna/teledistacco/
scp teledistacco_config_FIXED.yaml corna@192.168.6.209:/home/corna/teledistacco/
```
- [ ] File copiati

```bash
# 3. Installa servizio systemd
sudo scp teledistacco.service root@192.168.6.209:/etc/systemd/system/
ssh root@192.168.6.209 "systemctl daemon-reload && \
  systemctl enable teledistacco.service"
```
- [ ] Servizio systemd installato

```bash
# 4. Installa dipendenze
ssh corna@192.168.6.209 "pip3 install --break-system-packages Flask pymodbus pyyaml requests werkzeug"
```
- [ ] Dipendenze installate

```bash
# 5. Avvia servizio
ssh root@192.168.6.209 "systemctl start teledistacco.service"
```
- [ ] Servizio avviato

---

## ✅ Post-Deployment Testing

### Test 1: Stato del Servizio
```bash
ssh root@192.168.6.209 "systemctl status teledistacco.service"
```
**Atteso**: `active (running)`
- [ ] Servizio in running

### Test 2: Webhook Responsivo
```bash
ssh corna@192.168.6.209 "curl -s http://localhost:5000/sms/webhook"
```
**Atteso**: Risposta JSON, non timeout
- [ ] Webhook risponde

### Test 3: Log Generato
```bash
ssh corna@192.168.6.209 "ls -lh teledistacco/*.log"
```
**Atteso**: File di log creati
- [ ] Log file creato: _____________________

### Test 4: Connettività dal Teltonika
```bash
# Dal Teltonika SSH
gsmctl -S -l all  # Lista SMS
# Invia test dal Teltonika WebUI o CLI
```
**Atteso**: SMS ricevuto sul Raspberry
- [ ] SMS ricevuto dal Teltonika

### Test 5: Audit Update
```bash
ssh corna@192.168.6.209 "tail -5 teledistacco/teledistacco_audit.jsonl"
```
**Atteso**: Nuovi record dopo deployment
- [ ] Audit aggiornato

---

## 🧪 Smoke Tests

### Test SMS End-to-End
1. Invia SMS di test dal Teltonika:
   - **Numero**: 192.168.6.209 (se configurato come fallback)
   - **Testo**: `DISTACCO utenza IT001Eufficio`
   - **Atteso**: Risposta SMS sul Teltonika entro 20 secondi

- [ ] SMS inviato
- [ ] Risposta ricevuta
- [ ] Tempo risposta: ______ secondi

### Test Comando Ripristino
1. Invia: `RIPRISTINO utenza IT001Eufficio`
   - **Atteso**: Risposta con stato GPIO

- [ ] SMS inviato
- [ ] Risposta ricevuta

### Test Query Stato
1. Invia: `utenza IT001Eufficio stato Input - Output`
   - **Atteso**: Risposta con stato attuale

- [ ] SMS inviato
- [ ] Risposta ricevuta

---

## 📊 Performance Baseline

Prima di dichiarare "completo", registra baseline:

```bash
# Latenza risposta media (da quando SMS ricevuto a quando inviata risposta)
# Dai log: grep "SMS ricevuto" teledistacco.log | wc -l

Numero SMS processati dal deployment: __________
Errori riscontrati: __________
Timeout riscontrati: __________
Crash/restart forzati: __________
```

---

## 🔄 Rollback (Se Problemi)

Se il nuovo codice causa problemi:

```bash
# 1. Ripristina file originali
ssh corna@192.168.6.209 "cd /home/corna/teledistacco && \
  cp teledistacco_sms_responder.py.backup teledistacco_sms_responder.py && \
  cp teledistacco_config.yaml.backup teledistacco_config.yaml"
```
- [ ] File ripristinati

```bash
# 2. Riavvia servizio
ssh root@192.168.6.209 "systemctl restart teledistacco.service"
```
- [ ] Servizio riavviato

---

## 📋 Configurazione Teltonika (Verifica)

Accedi a 192.168.6.208:8080 (WebUI Teltonika):

### SMS Forwarding (Webhook)
- [ ] Services > SMS > SMS Forwarding
  - [ ] Status: **Enabled**
  - [ ] Type: **HTTP POST**
  - [ ] URL: `http://192.168.6.209:5000/sms/webhook`
  - [ ] Method: **POST**
  - [ ] Format: **JSON**
  - [ ] Test: Invia SMS di test

### Modbus Server (Alternativa - Opzionale)
- [ ] Services > Modbus > Modbus TCP Server
  - [ ] Status: **Enabled**
  - [ ] Port: **502**
  - [ ] Custom Register Block: **Enabled**
  - [ ] First Register: **1025**
  - [ ] Register Count: **128**

---

## 📝 Documentazione & Logging

- [ ] GUIDA_FIX_BLOCCHI_SMS.md letto e compreso
- [ ] DEPLOYMENT_CHECKLIST.md (questo file) completato
- [ ] requirements_FIXED.txt verificato
- [ ] teledistacco.service installato e abilitato

### Logging Setup
- [ ] Log file: `/home/corna/teledistacco/teledistacco.log`
- [ ] Debug log: `/home/corna/teledistacco/teledistacco_debug.log`
- [ ] Audit log: `/home/corna/teledistacco/teledistacco_audit.jsonl`

```bash
# Monitora log in tempo reale
ssh corna@192.168.6.209 "tail -f teledistacco/teledistacco.log"
```

---

## ⚙️ Configurazioni Importanti

### send_timeout_seconds (CRITICO)
- **PRIMA**: 30 secondi (causava blocchi lunghi)
- **DOPO**: 10 secondi (response rapida)
- **Dove**: `teledistacco_config_FIXED.yaml` linea ~27

### webhook Flask threading
- **PRIMA**: Single-threaded (blocco su timeout)
- **DOPO**: Multi-threaded con ThreadingWSGIServer
- **Dove**: `teledistacco_sms_responder_FIXED.py` linea ~780

### Systemd Auto-Restart
- **PRIMA**: Nessun servizio (crash = offline)
- **DOPO**: Auto-restart su failure
- **Dove**: `teledistacco.service` `Restart=on-failure`

---

## 🎯 Success Criteria

Deployment è **COMPLETATO** se:

- [x] Servizio attivo in systemd
- [x] Webhook risponde su :5000
- [x] SMS ricevuti da Teltonika processati
- [x] Risposte inviate correttamente
- [x] Log senza errori critici per 5+ minuti
- [x] Nessun restart involontario in 5+ minuti
- [x] Audit log aggiornato con nuovi record

---

## 📞 Supporto & Debugging

Se qualcosa non funziona:

1. **Verifica servizio:**
   ```bash
   systemctl status teledistacco.service
   journalctl -u teledistacco.service -n 100
   ```

2. **Consulta log:**
   ```bash
   tail -100 /home/corna/teledistacco/teledistacco.log | grep ERROR
   tail -100 /home/corna/teledistacco/teledistacco_audit.jsonl
   ```

3. **Testa webhook manualmente:**
   ```bash
   curl -v 'http://192.168.6.209:5000/sms/webhook?phone=%2B393427922612&text=TEST'
   ```

4. **Verifica connettività:**
   ```bash
   ping 192.168.6.209  # Raspberry
   ping 192.168.6.208  # Teltonika
   ```

5. **Rollback se necessario:**
   ```bash
   # Vedi sezione "ROLLBACK" sopra
   ```

---

**Status Deployment**: [ ] IN CORSO [ ] COMPLETATO ✅ [ ] ROLLBACK

**Data Deployment**: _________________________

**Responsabile**: _________________________

**Note Aggiuntive**:
```
_______________________________________________________________
_______________________________________________________________
_______________________________________________________________
```

