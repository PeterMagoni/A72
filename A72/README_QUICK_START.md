# ⚡ Quick Start - Teledistacco SMS Fixed

## 📦 Cosa hai ricevuto

Cartella con **6 file** per risolvere i blocchi sulla ricezione SMS:

| File | Descrizione |
|------|-------------|
| `teledistacco_sms_responder_FIXED.py` | Script principale con fix multithreading & timeout |
| `teledistacco_config_FIXED.yaml` | Config ottimizzata (timeout 10s invece di 30s) |
| `teledistacco.service` | Unità systemd con auto-restart |
| `INSTALL_FIXED.sh` | Script automatico di installazione |
| `requirements_FIXED.txt` | Dipendenze Python |
| `GUIDA_FIX_BLOCCHI_SMS.md` | Documentazione completa (dettagliata) |
| `DEPLOYMENT_CHECKLIST.md` | Checklist passo-passo per deploy |
| `README_QUICK_START.md` | **Questo file** |

---

## 🚀 Installazione (60 secondi)

### Opzione A: VELOCE (Script automatico)

```bash
cd /percorso/cartella/con/file
chmod +x INSTALL_FIXED.sh
./INSTALL_FIXED.sh
```

**Done!** ✅ Il servizio si avvia automaticamente.

---

### Opzione B: Manuale (Se lo script non funziona)

```bash
# 1. Backup
ssh corna@192.168.6.209 "cd /home/corna/teledistacco && \
  cp -v *.py *.yaml /tmp/backup_$(date +%s)/"

# 2. Copia file
scp teledistacco_sms_responder_FIXED.py corna@192.168.6.209:/home/corna/teledistacco/
scp teledistacco_config_FIXED.yaml corna@192.168.6.209:/home/corna/teledistacco/

# 3. Installa servizio
sudo scp teledistacco.service root@192.168.6.209:/etc/systemd/system/
ssh root@192.168.6.209 "systemctl daemon-reload && systemctl start teledistacco.service"

# 4. Dipendenze
ssh corna@192.168.6.209 "pip3 install --break-system-packages Flask pymodbus"
```

---

## ✅ Verifica Rapida

```bash
# È in running?
ssh root@192.168.6.209 "systemctl status teledistacco.service"

# Webhook risponde?
ssh corna@192.168.6.209 "curl -s http://localhost:5000/sms/webhook | head"

# Log ok?
ssh corna@192.168.6.209 "tail -10 teledistacco/teledistacco.log"
```

---

## 🧪 Test SMS (Opzionale ma raccomandato)

Dal Teltonika, invia:
```
Numero: non importante (fallback è +393427922612)
Testo: DISTACCO utenza IT001Eufficio
```

**Atteso**: Risposta SMS entro 10-15 secondi.

---

## 🔧 Configurazione Teltonika (Importante!)

Accedi a **192.168.6.208:8080** (WebUI):

1. **Services > SMS > SMS Forwarding**
   - Type: **HTTP POST**
   - URL: `http://192.168.6.209:5000/sms/webhook`
   - Format: **JSON**

2. Salva e testa

---

## 📊 Cosa è Stato Fixato

| Problema | PRIMA | DOPO | Impatto |
|----------|-------|------|---------|
| Webhook blocco | Single-threaded | Multi-threaded | ✅ No più blocchi |
| Timeout SMS | 30 secondi | 10 secondi | ✅ Blocchi ridotti 3x |
| Exception | Crash silenzioso | Try/catch robusto | ✅ Nessun crash |
| Servizio | Offline se muore | Auto-restart | ✅ Sempre online |
| Logging | Minimal | Completo | ✅ Debug facile |

---

## 📖 Per Approfondimenti

- **Dettagli tecnici**: Leggi `GUIDA_FIX_BLOCCHI_SMS.md`
- **Passo-passo deploy**: Leggi `DEPLOYMENT_CHECKLIST.md`
- **Troubleshooting**: Sezione "Supporto" della guida

---

## 🆘 Se Non Funziona

```bash
# 1. Controlla log
tail -50 /home/corna/teledistacco/teledistacco.log

# 2. Verifica servizio
systemctl status teledistacco.service

# 3. Rollback (se necessario)
# Vedi DEPLOYMENT_CHECKLIST.md sezione "Rollback"
```

---

## 📝 Checklist Minima

- [ ] Script installato (`INSTALL_FIXED.sh` eseguito OPPURE manuale completato)
- [ ] Servizio in running (`systemctl status` = active)
- [ ] Webhook risponde (`curl` su :5000 = JSON)
- [ ] Teltonika configurato (SMS Forwarding → webhook URL)
- [ ] Test SMS inviato e risposta ricevuta

---

**Versione**: 1.0 (2026-03-06)
**Tempo stimato setup**: 5-10 minuti
**Difficulty**: ⭐⭐ (facile con script automatico)

