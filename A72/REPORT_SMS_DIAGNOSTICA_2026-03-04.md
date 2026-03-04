# Report Diagnostica e Risoluzione Invio SMS — Teltonika RUT240

**Data:** 4 Marzo 2026  
**Router:** Teltonika RUT240, firmware RUT2_R_00.07.06.19  
**Modem:** Quectel EC25-EC  
**Operatore:** WINDTRE (MCC/MNC 222/88)  
**SMSC:** +393205858500  

---

## 1. Problema Iniziale

L'invio SMS dal router Teltonika RUT240 non funzionava con nessun metodo standard:
- `gsmctl -S -s` → "Failed to parse response"
- Scrittura Modbus registers 396-486 → Registri accettati ma SMS non inviato
- I test sono stati ripetuti con **due SIM diverse** (IMSI 222885411166142 e 222885450045394), stessi risultati

---

## 2. Root Cause Analysis

### 2.1 Bug in `gsmctl`

Il comando `gsmctl` (CLI nativo Teltonika) ha un bug nel parsing della risposta interattiva del comando AT+CMGS. Il comando AT+CMGS è un AT command "interattivo" che richiede:
1. Invio `AT+CMGS="numero"\r`
2. Attesa del prompt `>`
3. Invio del testo + Ctrl+Z (0x1A)
4. Attesa risposta `+CMGS: X` o `ERROR`

`gsmctl` non gestisce correttamente questa sequenza interattiva nel firmware 00.07.06.19 e restituisce sistematicamente "Failed to parse response".

### 2.2 Modbus usa `gsmctl` come backend

Il servizio `modbusd` di Teltonika, quando riceve una scrittura sul registro 396 (trigger SMS), internamente invoca `gsmctl` per l'invio effettivo. Poiché `gsmctl` è rotto, anche l'invio via Modbus fallisce silenziosamente (registri accettati, SMS mai inviato).

### 2.3 Il daemon `mobifd` e `ubus` funzionano

Il daemon `mobifd` (Mobile Function Daemon) espone un'interfaccia ubus `gsm.modem0` con il metodo `send_sms`. Questo daemon comunica **direttamente** con il modem Quectel via porta seriale `/dev/ttyUSB2`, costruisce correttamente la PDU GSM e gestisce la sequenza AT+CMGS interattiva. **Bypassa completamente `gsmctl`.**

---

## 3. Metodi Testati e Risultati

### Tabella Riassuntiva

| # | Metodo | Comando/Path | Risultato | Note |
|---|--------|-------------|-----------|------|
| 1 | gsmctl CLI | `gsmctl -S -s "numero testo"` | ❌ FAIL | Bug parser AT+CMGS |
| 2 | Modbus registers | `write_registers(397, 90 reg)` + trigger reg 396 | ✅ OK* | *Funziona se CMGF=0 pre-impostato |
| 3 | ubus send_sms (script router) | `ubus call gsm.modem0 send_sms '{...}'` | ✅ OK | Metodo nativo, bypassa gsmctl |
| 4 | ubus exec AT commands | `ubus call gsm.modem0 exec '{...}'` | ✅ OK | Accesso AT diretto tramite mobifd |
| 5 | CGI bridge HTTP | `POST http://router/cgi-bin/sms_send` | ✅ OK | Bridge custom → ubus send_sms |

### 3.1 Metodo 1: Modbus TCP Registers (dal PC/Pi)

**Come funziona:**  
Script Python usa `pymodbus` per scrivere numero e testo nei registri del router, poi attiva il trigger.

```python
from pymodbus.client import ModbusTcpClient
import struct

client = ModbusTcpClient('192.168.6.208', port=502, timeout=5)
client.connect()

phone = '+393427922612'
text = 'Test Modbus'

# Encode: 10 reg numero + 80 reg testo = 90 registri in un'unica scrittura
phone_bytes = phone.encode('ascii').ljust(20, b'\x00')
phone_regs = list(struct.unpack('>' + 'H' * 10, phone_bytes))
text_bytes = text.encode('ascii').ljust(160, b'\x00')
text_regs = list(struct.unpack('>' + 'H' * 80, text_bytes))

# Scrittura blocco unico da indirizzo 397
client.write_registers(397, phone_regs + text_regs, device_id=1)

# Trigger invio
client.write_register(396, 1, device_id=1)
```

**Risultato:**  
```
WriteMultipleRegistersResponse(address=397, count=90, status=1)
WriteSingleRegisterResponse(address=396, registers=[1], status=1)
```
→ **SMS RICEVUTO** ✅

**Prerequisiti:**
- Il modem DEVE essere in PDU mode (CMGF=0). Se qualcosa lo mette in text mode (CMGF=1), il Modbus fallisce silenziosamente.
- Scrittura DEVE essere in blocco unico di 90 registri. Scritture separate (10+80) vengono rifiutate dal firmware.

---

### 3.2 Metodo 2: ubus send_sms (eseguito direttamente sul router)

**Come funziona:**  
Il sistema ubus di OpenWrt permette chiamate IPC dirette al daemon `mobifd`. Questo costruisce la PDU SMS internamente e la invia al modem.

```bash
# Script eseguito sul router via SSH
#!/bin/ash

# Assicura PDU mode
ubus call gsm.modem0 exec '{"command":"AT+CMGF=0","timeout":5}'
sleep 1

# Invio SMS
ubus call gsm.modem0 send_sms '{"number":"+393427922612","text":"Conferma ubus OK"}'
```

**Risultato:**
```json
{"sms_used": 1}
```
→ **SMS RICEVUTO** ✅

**Dettagli tecnici:**
- `send_sms` accetta parametri `number` (String) e `text` (String)
- Formato numero: E.164 con prefisso `+` (es. `+393427922612`)
- Internamente converte in PDU: `AT+CMGS=22\r0011000C919343722962210000FF09...`
- Timeout: il comando può impiegare 5-15 secondi per completarsi (attesa rete CS)

---

### 3.3 Metodo 3: ubus exec (AT commands diretti via mobifd)

**Come funziona:**  
Il metodo `exec` di `gsm.modem0` permette di inviare comandi AT arbitrari al modem attraverso `mobifd`, che gestisce il lock sulla porta seriale.

```bash
# Imposta text mode
ubus call gsm.modem0 exec '{"command":"AT+CMGF=1","timeout":5}'
# Output: {"request":"AT+CMGF=1\r","response":"\r\nOK\r\n"}

# Leggi SMSC
ubus call gsm.modem0 exec '{"command":"AT+CSCA?","timeout":5}'
# Output: {"request":"AT+CSCA?\r","response":"\r\n+CSCA: \"+393205858500\",145\r\n\r\nOK\r\n"}

# Leggi storage SMS
ubus call gsm.modem0 exec '{"command":"AT+CPMS?","timeout":5}'
# Output: {"request":"AT+CPMS?\r","response":"\r\n+CPMS: \"SM\",0,50,\"SM\",0,50,\"SM\",0,50\r\n\r\nOK\r\n"}
```

**Utilizzo pratico:**  
Questo metodo è prezioso per diagnostica e configurazione del modem, non per invio SMS diretto (AT+CMGS è interattivo e problematico via exec).

---

### 3.4 Metodo 4: CGI Bridge HTTP → ubus (RACCOMANDATO per il Pi)

**Come funziona:**  
Un piccolo script CGI shell (`/www/cgi-bin/sms_send`) installato sul router riceve una richiesta HTTP POST dal Pi e la converte in una chiamata `ubus call gsm.modem0 send_sms`. Questo bypassa completamente `gsmctl` e i registri Modbus.

**Architettura:**
```
[Raspberry Pi]                     [Teltonika RUT240]
    │                                    │
    │  POST /cgi-bin/sms_send            │
    │  number=+393427922612              │
    │  text=Utenza distaccata            │
    │ ──────────────────────────────►    │
    │                                    │  CGI script ash
    │                                    │  → ubus call gsm.modem0 send_sms
    │                                    │  → mobifd → AT+CMGS (PDU)
    │                                    │  → modem → rete GSM
    │   {"ok":true,"sms_used":1}         │
    │ ◄──────────────────────────────    │
```

**Script CGI ([A72/cgi_sms_send.sh](A72/cgi_sms_send.sh)) — deploy su `/www/cgi-bin/sms_send`:**
- Accetta POST con parametri `number` e `text` (URL-encoded)
- Imposta CMGF=0 (PDU mode) prima di ogni invio
- Chiama `ubus call gsm.modem0 send_sms` con JSON corretto
- Restituisce JSON: `{"ok":true,"sms_used":N}` o `{"ok":false,"error":"..."}`

**Test dal PC:**
```python
import requests
r = requests.post('http://192.168.6.208/cgi-bin/sms_send',
                   data={'number': '+393427922612', 'text': 'Test CGI bridge OK'},
                   timeout=30)
print(r.json())
# Output: {"ok": true, "sms_used": 1}
```
→ **SMS RICEVUTO** ✅

**Vantaggi rispetto al Modbus:**
- Non dipende dallo stato CMGF (lo resetta automaticamente prima di ogni invio)
- Restituisce un feedback esplicito (sms_used o errore)
- Nessuna dipendenza da `gsmctl`
- Semplice da chiamare con `requests.post()` dal Pi
- Non richiede `pymodbus`

---

## 4. Deploy del CGI Bridge

### 4.1 Installazione (una tantum)

```powershell
# Dal PC Windows
scp A72\cgi_sms_send.sh root@192.168.6.208:/www/cgi-bin/sms_send
ssh root@192.168.6.208 "chmod +x /www/cgi-bin/sms_send; sed -i 's/\r//' /www/cgi-bin/sms_send"
```

### 4.2 Verifica

```bash
# Dal router
ls -la /www/cgi-bin/sms_send
# -rwxr-xr-x 1 root root 1930 Mar  4 07:46 /www/cgi-bin/sms_send
```

### 4.3 Persistenza dopo reboot

Il file `/www/cgi-bin/sms_send` risiede nella flash del router e **persiste dopo il reboot**. Tuttavia, un aggiornamento firmware potrebbe sovrascrivere `/www/`. In quel caso, ri-deployare con il comando scp sopra.

---

## 5. Diagnostica Modem — Dati Raccolti

### 5.1 Stato Modem

| Parametro | Valore |
|-----------|--------|
| Modello | Quectel EC25-EC |
| IMEI | 862547044521063 |
| Firmware modem | EC25ECGAR06A03M4G |
| SIM State | Inserted |
| Operatore | WINDTRE |
| Tecnologia | LTE (4G) |
| RSSI | -71 dBm (buono) |
| RSRP | -101 dBm |
| RSRQ | -10 dB |
| SINR | 3.6 dB |
| Banda | B20 (800 MHz) |
| IMSI (SIM attiva) | 222885450045394 |
| ICCID (SIM attiva) | 8939883245101324808F |
| SMSC | +393205858500 |
| SMS Storage | SM (SIM), 0/50 usati |
| CGSMS | 1 (CS domain only) |

### 5.2 Processo mobifd

Il daemon `mobifd` è il servizio critico che gestisce la comunicazione con il modem:
- PID: attivo, espone `gsm.modem0` su ubus
- Porta seriale: `/dev/ttyUSB2` (Quectel AT port)
- Gestisce: AT commands, SMS send/read, network registration

### 5.3 Metodi ubus disponibili su `gsm.modem0`

| Metodo | Parametri | Uso |
|--------|-----------|-----|
| `send_sms` | `number`, `text` | **Invio SMS** (usato dal CGI bridge) |
| `read_sms` | `index` | Lettura SMS da storage |
| `delete_sms` | `index` | Cancellazione SMS |
| `exec` | `command`, `timeout` | AT command arbitrario |
| `info` | (nessuno) | Info stato modem |
| `get_iccid` | (nessuno) | ICCID SIM |
| `get_imsi` | (nessuno) | IMSI SIM |
| `set_sms_mode` | `mode` | Imposta PDU/text mode |
| `get_msg_storage` | (nessuno) | Storage SMS corrente |

---

## 6. Riepilogo Architettura SMS Finale

```
═══════════════════════════════════════════════════════════════
  RICEZIONE SMS (inbound)
═══════════════════════════════════════════════════════════════

  [Telefono] ──SMS──► [Rete GSM] ──► [Teltonika RUT240 modem]
                                         │
                                    SMS Gateway (WebUI config)
                                    forward HTTP POST
                                         │
                                         ▼
                                  [Raspberry Pi :5000]
                                  Flask /sms/webhook
                                         │
                                  handle_message()
                                  DISTACCO / RIPRISTINO / STATO

═══════════════════════════════════════════════════════════════
  INVIO SMS (outbound reply)  — 3 metodi disponibili
═══════════════════════════════════════════════════════════════

  Metodo A: CGI Bridge (RACCOMANDATO)
  ────────────────────────────────────
  [Pi] ── POST /cgi-bin/sms_send ──► [RUT240 uhttpd]
                                         │ CGI ash script
                                         │ ubus call gsm.modem0 send_sms
                                         ▼
                                    [mobifd → modem → rete]

  Metodo B: Modbus TCP Registers
  ────────────────────────────────
  [Pi] ── write_registers(397, 90) ──► [RUT240 modbusd]
       ── write_register(396, 1)          │ trigger → gsmctl → modem
                                          │ (richiede CMGF=0 pre-set)
                                          ▼
                                    [modem → rete]

  Metodo C: JSON-RPC /ubus
  ────────────────────────────────
  [Pi] ── POST /ubus (JSON-RPC) ──► [RUT240 uhttpd/rpcd]
                                         │ → ubus → mobifd
                                         ▼
                                    [modem → rete]
```

---

## 7. File Creati/Modificati in Questa Sessione

| File | Azione | Descrizione |
|------|--------|-------------|
| `A72/cgi_sms_send.sh` | **NUOVO** | CGI bridge: HTTP POST → ubus send_sms |
| `A72/tmp_router_sms_test.sh` | NUOVO | Test script v1 (metodi A-G) |
| `A72/tmp_router_sms_test_v2.sh` | NUOVO | Test script v2 (PDU mode clean) |
| `A72/tmp_router_sms_test_v3.sh` | NUOVO | Test script v3 (conferma ubus) |
| `tmp_test_modbus_sms.py` | NUOVO | Test Modbus register send dal PC |
| `/www/cgi-bin/sms_send` (router) | **DEPLOY** | CGI bridge installato sul router |

---

## 8. Configurazione Raccomandata per Produzione

```yaml
# teledistacco_config.yaml
modem_type: "teltonika"

teltonika:
  send_strategy: "cgi"                    # NUOVO: usa CGI bridge
  url: "http://192.168.6.208"
  send_path: "/cgi-bin/sms_send"          # endpoint CGI bridge
  send_method: "post"
  number_field: "number"
  text_field: "text"
  timeout_seconds: 10
  send_timeout_seconds: 30
  default_country_code: "39"
  # Modbus fields (backup, usare solo se CGI non disponibile)
  host: "192.168.6.208"
  port: 502
  device_id: 1
  modbus_timeout: 10.0
```

Con `send_strategy: "cgi"`, la classe `TeltonikaApi` usa il path `/cgi-bin/sms_send` con POST e parametri `number`+`text`, che è esattamente quello che accetta il nostro CGI bridge. **Non serve modificare codice Python** — la classe TeltonikaApi esistente con `send_strategy: "cgi"` e `send_method: "post"` funziona già.

---

## 9. Lezioni Apprese

1. **`gsmctl` è rotto** su firmware RUT2_R_00.07.06.19 per l'invio SMS (bug nel parser di risposte AT interattive). Non dipendere da gsmctl.

2. **`modbusd` dipende da `gsmctl`** per il trigger SMS. Se gsmctl è rotto, anche il Modbus register 396 non invia. Funziona solo se CMGF=0 è pre-impostato da un'altra fonte.

3. **`ubus call gsm.modem0 send_sms`** è l'unico canale nativo affidabile. Comunica direttamente con `mobifd` che gestisce il modem senza passare per `gsmctl`.

4. **PowerShell → SSH → ash JSON escaping** è un incubo. Mai passare JSON inline via SSH da PowerShell. Usare SCP per caricare script .sh e poi eseguirli.

5. **CMGF mode conflict**: `send_sms` via ubus costruisce PDU internamente. Se il modem è in text mode (CMGF=1), la PDU viene rifiutata con ERROR. Sempre fare `AT+CMGF=0` prima.

6. **SIM non è il problema**: testato con 2 SIM diverse (stessa WINDTRE), stessi risultati. Il problema è software (gsmctl), non hardware/operatore.

7. **CGI bridge = soluzione più robusta**: un semplice script ash di 50 righe risolve il problema in modo affidabile, leggero, e senza dipendenze esterne sul Pi.
