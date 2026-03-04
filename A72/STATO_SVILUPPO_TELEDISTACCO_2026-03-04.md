# Stato Sviluppo Teledistacco — 2026-03-04

## 1. Architettura attuale

```
SMS in arrivo ──► [Teltonika RUT240]
                     │ forward HTTP
                     ▼
              [Flask /sms/webhook]  ◄── modalità teltonika
              [HiLink polling]      ◄── modalità hilink (produzione)
                     │
                     ▼
              handle_message()
                     │
              ┌──────┴──────┐
              ▼             ▼
        HardwareIOManager  SmsApi (reply)
        GPIO 17 (relay)    ├── HiLinkApi        (HTTP XML)
        GPIO 16 (feedback) ├── TeltonikaApi     (JSON-RPC /ubus)
                           └── TeltonikaModbusApi (Modbus TCP)
                     │
                     ▼
              Audit CSV + JSONL
              (ts, from, content, result, gpio_input_state)
```

---

## 2. Cosa è stato completato in questa sessione

### 2.1 Nuova classe `TeltonikaModbusApi`
File: `A72/teledistacco_sms_responder.py` — righe 233-350

Implementa l'invio SMS via Modbus TCP seguendo la mappa registri ufficiale Teltonika:

| Registro | Tipo   | Descrizione |
|----------|--------|-------------|
| 396      | uint16 | Trigger invio — scrivi 1 per inviare |
| 397-406  | String | Buffer numero (10 reg = 20 byte ASCII, formato +39...) |
| 407-486  | String | Buffer testo (80 reg = 160 byte ASCII) |

**Sequenza corretta scoperta per test (critica):**
```
write_registers(397, [10_reg_numero + 80_reg_testo])  # blocco unico FC16
write_register(396, 1, no_response_expected=True)      # trigger
sleep(0.5)
write_register(396, 0, no_response_expected=True)      # reset
```

**Problemi risolti durante i test:**
- `slave=` → `device_id=` (parametro corretto in pymodbus 3.11.4)
- Scritture separate su reg 397 e reg 407 → **rifiutate** dal firmware (exception_code=2)
- Scrittura blocco unico 90 reg da 397 → **accettata**
- Trigger reg 396 non risponde (`ModbusIOException`) → risolto con `no_response_expected=True`
- **Test reale confermato**: SMS "prova" ricevuto su +393427922612

### 2.2 Normalizzazione numero E.164
Metodo `_normalize_e164()` — converte qualsiasi formato in `+39XXXXXXXXXX`:
```
3427922612     → +393427922612
0039342...     → +39342...
+393427...     → +393427... (invariato)
```

### 2.3 Hardening GPIO (`HardwareIOManager`)
- Readback fisico di entrambi i pin all'avvio (output_pin + input_pin) per conferma hardware
- `set_output()` sincronizza `input_i12` immediatamente dopo ogni cambio relè
- Log startup con livelli effettivi: `output_pin=17 (level=0), input_pin=16 (level=...)`

### 2.4 Selezione API dinamica nel webhook
`_run_teltonika_webhook()` istanzia `TeltonikaModbusApi` o `TeltonikaApi` in base a `send_strategy`:
```yaml
teltonika:
  send_strategy: "modbus"    # → TeltonikaModbusApi
  send_strategy: "jsonrpc"   # → TeltonikaApi (HTTP)
```

### 2.5 Audit esteso
Colonna `gpio_input_state` aggiunta a CSV e JSONL: registra lo stato fisico del GPIO 16
dopo ogni comando, sia su percorso HiLink che Teltonika webhook.

### 2.6 `normalize_cfg` aggiornato
- Legge `system.modem_type` e `system.whitelist` (compatibilità con config in stile nuovo)
- Campi Modbus normalizzati: `host`, `port`, `device_id`, `modbus_timeout`
- Sezione `teltonika` a livello radice ha precedenza su `modem.teltonika`

### 2.7 `requirements.txt` allineato
```
pymodbus==3.11.4   # versione installata e testata, parametro device_id= confermato
```

---

## 3. Configurazione attuale di produzione

**File:** `A72/teledistacco_config.yaml`

```yaml
modem_type: "hilink"          # PRODUZIONE: polling Huawei HiLink
                               # cambiare in "teltonika" per attivare webhook

teltonika:
  send_strategy: "modbus"     # canale invio reply: modbus | jsonrpc
  host: "192.168.6.208"
  port: 502
  device_id: 1
  modbus_timeout: 10.0

hardware:
  backend: "ionopi_gpio"
  ionopi_gpio:
    output_pin: 17    # GPIO BCM, Pin fisico 11 — relè
    input_pin: 16     # GPIO BCM, Pin fisico 36 — feedback
    relay_active_high: true
```

---

## 4. Test Modbus eseguiti oggi

| Test | Comando | Risultato |
|------|---------|-----------|
| Lettura reg 396 | `read_holding_registers(396)` | exception_code=2 (write-only) — atteso |
| Lettura reg 1,2,3,100,200 | `read_holding_registers(N)` | Leggibili: reg2=[1662 RSSI], reg200=[17636] |
| Scrittura separata num+testo | `write_registers(397,10)` + `write_registers(407,80)` | Reg 407 → exception_code=2 |
| Scrittura blocco unico | `write_registers(397, [90 reg])` | **OK** |
| Trigger | `write_register(396, 1)` | `ModbusIOException` (no response) |
| Trigger no_response_expected | `write_register(396, 1, no_response_expected=True)` | **OK, SMS ricevuto** |

---

## 5. Prossimi passaggi consigliati

### P1 — Deploy e test end-to-end in modalità teltonika (priorità alta)

**Cosa fare:**
1. Sul Raspberry Pi, modificare `teledistacco_config.yaml`:
   ```yaml
   modem_type: "teltonika"
   teltonika:
     send_strategy: "modbus"
   ```
2. Configurare il Teltonika in WebUI: `Services → SMS Utilities → SMS Gateway` — forward SMS in arrivo verso `http://192.168.6.207:5000/sms/webhook`
3. Avviare il servizio: `python teledistacco_sms_responder.py --config teledistacco_config.yaml`
4. Inviare SMS di test dal numero autorizzato: `DISTACCO utenza IT001Eufficio`
5. Verificare:
   - Relè GPIO 17 si attiva
   - GPIO 16 legge il feedback corretto
   - SMS di risposta arriva via Modbus
   - Riga audit scritta nel CSV con `gpio_input_state`

**File da aggiornare sul Pi:**
```bash
scp A72/teledistacco_sms_responder.py pi@192.168.6.207:/home/pi/teledistacco/
scp A72/teledistacco_config.yaml      pi@192.168.6.207:/home/pi/teledistacco/
```

---

### P2 — Verifica whitelist e sicurezza (priorità alta)

Il numero `+39XXXXXXXXXX` in `security.allowed_numbers` è un placeholder.
**Rimuoverlo** o sostituirlo con un numero reale prima del deploy in produzione:
```yaml
security:
  allowed_numbers:
    - "+393427922612"   # unico numero autorizzato
```
In `normalize_cfg` il confronto avviene su ultimi 10 digit → formato non critico,
ma è buona pratica avere solo numeri validi in lista.

---

### P3 — Testo SMS in ASCII puro (priorità media)

I template di risposta in `teledistacco_config.yaml` contengono caratteri accentati
(`distaccata`, `ripristinata`, `stato`) che pymodbus converte in `?` con
`encode("ascii", errors="replace")`. Modificare i template:

```yaml
sms:
  responses:
    distacco:   "Utenza {pod} DISTACCATA - In={input} Out={output}"
    ripristino: "Utenza {pod} RIPRISTINATA - In={input} Out={output}"
    stato:      "Utenza {pod} STATO - In={input} Out={output}"
    reset:      "Utenza {pod} RESET OK - In={input} Out={output}"
```

---

### P4 — Systemd unit per modalità teltonika (priorità media)

Il file `teledistacco-hilink.service` è hardcoded per HiLink.
Creare `teledistacco-teltonika.service` (o parametrizzare con `--config`):

```ini
[Unit]
Description=Teledistacco SMS Responder (Teltonika Modbus)
After=network.target

[Service]
Type=simple
User=pi
WorkingDirectory=/home/pi/teledistacco
ExecStart=/home/pi/teledistacco/.venv/bin/python teledistacco_sms_responder.py \
          --config teledistacco_config.yaml
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
```

---

### P5 — Retry automatico su invio Modbus (priorità bassa)

`TeltonikaModbusApi.send_sms()` non ha retry in caso di `ConnectionError` transitoria.
Aggiungere un decoratore di retry con backoff (3 tentativi, 2s tra l'uno e l'altro):

```python
# Logica da aggiungere in send_sms():
for attempt in range(1, 4):
    try:
        self._do_send(normalized_number, text, client)
        return
    except ConnectionError as exc:
        if attempt == 3:
            raise
        print(f"Modbus retry {attempt}/3: {exc}")
        time.sleep(2 * attempt)
```

---

### P6 — Conferma invio SMS Modbus (priorità bassa / sperimentale)

Il firmware Teltonika non fornisce un registro di stato post-invio documentato.
Opzionale: dopo il trigger, rileggere reg 396 dopo 2s e verificare che sia tornato a 0
come conferma implicita che l'SMS è stato processato (non garantito da tutti i firmware).

---

## 6. Struttura file finale

```
A72/
├── teledistacco_sms_responder.py   # Responder principale (1082 righe)
│   ├── HiLinkApi                   # Polling XML Huawei HiLink
│   ├── TeltonikaApi                # HTTP JSON-RPC /ubus
│   ├── TeltonikaModbusApi          # Modbus TCP (NUOVO, testato)
│   ├── HardwareIOManager           # GPIO reale Iono Pi (hardened)
│   └── handle_message()            # DISTACCO/RIPRISTINO/STATO/RESET
├── teledistacco_config.yaml        # Configurazione attiva
├── teledistacco-hilink.service     # Systemd per HiLink (in uso)
├── teledistacco_audit.csv          # Audit comandi (+ gpio_input_state)
├── teledistacco_audit.jsonl        # Audit JSONL parallelo
├── requirements.txt                # pymodbus==3.11.4 fissato
└── STATO_SVILUPPO_TELEDISTACCO_2026-03-04.md  # questo file
```
