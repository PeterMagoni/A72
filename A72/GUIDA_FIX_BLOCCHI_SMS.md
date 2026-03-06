# GUIDA: Fix Blocchi Ricezione SMS Teltonika-Raspberry

## 📋 Riepilogo Problemi Trovati

| # | Problema | Severità | Impatto |
|---|----------|----------|---------|
| 1 | Flask webhook single-threaded | 🔴 CRITICO | Blocco fino a 30s su timeout |
| 2 | Nessun servizio systemd | 🔴 CRITICO | Servizio non si riavvia |
| 3 | Timeout SMS eccessivo (30s) | 🔴 GRAVE | Blocco lungo su fallimenti |
| 4 | Exception handling insufficiente | 🔴 GRAVE | Webhook crasha su errori |
| 5 | Nessun timeout HTTP request | 🟡 MEDIO | Possibili hang request |
| 6 | Flask development server | 🟡 MEDIO | Basse performance produzione |

---

## ✅ Soluzioni Implementate

### 1. **Webhook Flask Multithreaded**

**PRIMA (problematico):**
```python
app.run(host=webhook_host, port=webhook_port)  # Single-threaded!
```

**DOPO (fixed):**
```python
app.config["THREADED"] = True
# Usa ThreadingWSGIServer per multithreading reale
from werkzeug.serving import ThreadingWSGIServer
server = ThreadingWSGIServer((webhook_host, webhook_port), app)
server.serve_forever()
```

**Beneficio**: Il webhook può ora servire più richieste contemporaneamente senza bloccare.

---

### 2. **Timeout SMS Ridotto**

**PRIMA:**
```yaml
send_timeout_seconds: 30  # Troppo lungo!
```

**DOPO:**
```yaml
send_timeout_seconds: 10  # Ridotto a 10 secondi
```

**Beneficio**: Se il Teltonika non risponde, il blocco è massimo 10 secondi invece di 30.

---

### 3. **Exception Handling Robusto**

**PRIMA:**
```python
result, reply = handle_message(msg, cfg, api, ...)  # No try/except
```

**DOPO:**
```python
try:
    result, reply = handle_message(msg, cfg, api, ...)
except requests.Timeout:
    logger.error(f"Timeout invio SMS a {msg.phone}")
    return jsonify({"ok": False, "error": "TIMEOUT"}), 400
except Exception as exc:
    logger.error(f"Errore handle_message: {exc}", exc_info=True)
    return jsonify({"ok": False, "error": str(exc)}), 400
```

**Beneficio**: Il webhook non crasha su errori imprevisti, continua a servire richieste.

---

### 4. **Servizio Systemd Auto-Restart**

Crea `/etc/systemd/system/teledistacco.service`:

```ini
[Unit]
Description=Teledistacco SMS Responder
After=network.target
StartLimitInterval=60
StartLimitBurst=3

[Service]
Type=simple
User=corna
WorkingDirectory=/home/corna/teledistacco
ExecStart=/usr/bin/python3 /home/corna/teledistacco/teledistacco_sms_responder_FIXED.py
Restart=on-failure
RestartSec=10
StandardOutput=append:/home/corna/teledistacco/teledistacco.log

[Install]
WantedBy=multi-user.target
```

**Benefici**:
- Auto-restart se processo muore
- Log persistente in `teledistacco.log`
- Avvia automaticamente al boot Raspberry
- Limita restart frequency (max 3 volte in 60 secondi)

---

### 5. **Logging Completo**

Aggiunto logging a file + console:

```python
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("teledistacco_debug.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)
```

**Beneficio**: Facile debugging di problemi con tracce complete.

---

## 🚀 INSTALLAZIONE (Metodo Rapido)

### Opzione A: Script automatico (CONSIGLIATO)

```bash
chmod +x INSTALL_FIXED.sh
./INSTALL_FIXED.sh
```

Lo script:
1. Verifica connettività Raspberry
2. Esegue backup config originale
3. Copia file FIXED
4. Installa servizio systemd
5. Verifica dipendenze
6. Avvia servizio

---

### Opzione B: Manuale

**1. SSH al Raspberry:**
```bash
ssh corna@192.168.6.209
cd /home/corna/teledistacco
```

**2. Backup originali:**
```bash
cp teledistacco_sms_responder.py teledistacco_sms_responder.py.backup
cp teledistacco_config.yaml teledistacco_config.yaml.backup
```

**3. Copia file FIXED dal PC:**
```bash
# Da PC (dalla cartella con i file FIXED)
scp teledistacco_sms_responder_FIXED.py corna@192.168.6.209:/home/corna/teledistacco/
scp teledistacco_config_FIXED.yaml corna@192.168.6.209:/home/corna/teledistacco/
```

**4. Sul Raspberry - Installa servizio:**
```bash
sudo cp teledistacco.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable teledistacco.service
sudo systemctl start teledistacco.service
```

**5. Verifica:**
```bash
systemctl status teledistacco.service
curl http://localhost:5000/sms/webhook  # Deve rispondere
```

---

## 📊 Test e Verifica

### Test 1: Servizio in esecuzione
```bash
systemctl status teledistacco.service
# Deve mostrare: active (running)
```

### Test 2: Webhook risponde
```bash
curl -X GET "http://192.168.6.209:5000/sms/webhook?phone=%2B393427922612&text=test"
# Risposta attesa: {"ok": true, "result": "..."}
```

### Test 3: Dal Teltonika
```bash
# Sul Teltonika
curl -X GET "http://192.168.6.209:5000/sms/webhook?phone=%2B393427922612&text=DISTACCO%20utenza%20IT001Eufficio"
```

### Test 4: Monitoraggio log
```bash
tail -f /home/corna/teledistacco/teledistacco.log
# Deve mostrare: SMS ricevuto, invio risposta, etc.
```

### Test 5: Audit dump
```bash
tail -20 /home/corna/teledistacco/teledistacco_audit.jsonl
# Mostra ultimi messaggi processati con timestamp
```

---

## 🔧 Configurazione del Teltonika RUT230

### Prerequisiti: Configura SMS forwarding
Accedi a WebUI del Teltonika (192.168.6.208):

1. **Services > SMS > SMS Forwarding**
   - Crea nuova regola
   - Type: **HTTP POST**
   - URL: `http://192.168.6.209:5000/sms/webhook`
   - Method: **POST**
   - Send as: **JSON**
   - Payload formato:
     ```json
     {
       "phone": "$PHONE",
       "text": "$TEXT",
       "timestamp": "$TIMESTAMP"
     }
     ```

2. **Services > Modbus > Modbus TCP Server** (se usi Modbus polling)
   - Enable: ON
   - Port: 502
   - Custom register block: ON
   - First register: 1025
   - Count: 128

---

## 🆘 Troubleshooting

### Problema: "Servizio non risponde"
```bash
# Verifica se è in esecuzione
ps aux | grep teledistacco_sms_responder

# Riavvia manualmente
systemctl restart teledistacco.service

# Controlla log
journalctl -u teledistacco.service -n 50 -f
```

### Problema: "Webhook timeout"
```bash
# Aumenta brevemente timeout per debug
# Nel teledistacco_config_FIXED.yaml:
send_timeout_seconds: 15  # Prova 15 secondi
systemctl restart teledistacco.service
```

### Problema: "Teltonika non raggiunge Raspberry"
```bash
# Dal Teltonika, testa ping al Raspberry
ping 192.168.6.209

# Verifica firewall Raspberry
sudo ufw status
sudo ufw allow 5000/tcp  # Se UFW è attivo
```

### Problema: "Exception durante send_sms"
```bash
# Consulta log di debug
tail -100 /home/corna/teledistacco/teledistacco.log | grep -A2 "Exception\|Error"

# Verifica connettività al Teltonika
curl -v http://192.168.6.208/cgi-bin/sms_send?number=%2B393427922612&text=test
```

---

## 📈 Monitoraggio Continuativo

### Creare uno script di healthcheck

```bash
#!/bin/bash
# healthcheck.sh
while true; do
  status=$(systemctl is-active teledistacco.service)
  if [ "$status" != "active" ]; then
    echo "⚠️ ALLARME: Servizio non attivo! Status: $status"
    systemctl restart teledistacco.service
  fi

  # Verifica webhook
  if ! curl -s http://localhost:5000/sms/webhook &>/dev/null; then
    echo "⚠️ ALLARME: Webhook non risponde!"
    systemctl restart teledistacco.service
  fi

  sleep 60
done
```

Aggiungi a crontab:
```bash
crontab -e
# Aggiungi:
@reboot /home/corna/healthcheck.sh &
```

---

## 📝 Changelog Versione FIXED

```
v1.1-FIXED (2026-03-06)
- ✅ Webhook multithreading (ThreadingWSGIServer)
- ✅ Timeout SMS ridotto da 30s a 10s
- ✅ Exception handling robusto nel webhook
- ✅ Logging dettagliato a file + console
- ✅ Timeout su requests.Timeout catturato
- ✅ Servizio systemd con auto-restart
- ✅ Graceful error handling (no crash)
```

---

## 📞 Supporto

Se hai problemi:

1. **Consulta i log:**
   ```bash
   tail -100 teledistacco.log | grep ERROR
   ```

2. **Verifica connettività:**
   ```bash
   ping 192.168.6.208  # Teltonika
   ping 192.168.6.209  # Raspberry
   ```

3. **Testa webhook manualmente:**
   ```bash
   curl -v http://192.168.6.209:5000/sms/webhook?phone=%2B393427922612&text=TEST
   ```

4. **Controlla systemd:**
   ```bash
   systemctl status teledistacco.service -l
   ```

---

**Versione documento**: 1.0
**Data**: 2026-03-06
**Autore**: Claude Debug Analysis
