# Configurazione Modem Teltonika RUT240 — Guida Operativa

**Versione:** 1.0 — 4 Marzo 2026  
**Modello:** Teltonika RUT240 (testato anche su RUT241, RUT950, RUTX11)  
**Firmware testato:** RUT2_R_00.07.06.19 (RutOS 7.x)  
**Modem interno:** Quectel EC25-EC

---

## Indice

1. [Prerequisiti hardware](#1-prerequisiti-hardware)
2. [Accesso al router](#2-accesso-al-router)
3. [Configurazione iniziale](#3-configurazione-iniziale)
4. [SMS Gateway — ricezione SMS e inoltro al Pi](#4-sms-gateway)
5. [CGI Bridge — invio SMS dal Pi via router](#5-cgi-bridge)
6. [Modbus TCP — opzionale](#6-modbus-tcp)
7. [Sicurezza e firewall](#7-sicurezza-e-firewall)
8. [Verifica e test](#8-verifica-e-test)
9. [Manutenzione](#9-manutenzione)
10. [Troubleshooting](#10-troubleshooting)
11. [Appendice — Comandi ubus di riferimento](#11-appendice-ubus)
12. [Appendice — Dati router attuale in produzione](#12-appendice-dati-produzione)

---

## 1. Prerequisiti Hardware

| Componente | Dettaglio |
|---|---|
| Router | Teltonika RUT240 (o compatibile RutOS) |
| SIM | SIM dati+voce+SMS con piano SMS attivo |
| Antenne | 2× LTE/3G (fornite col router) |
| Alimentazione | 9–30V DC (connettore industriale a 4 pin) |
| Cavo Ethernet | Per collegamento alla LAN locale |
| Raspberry Pi | Collegato alla stessa LAN del router |

### Schema fisico

```
[Antenna LTE] ──► [RUT240] ◄── [Alimentazione 9-30V]
                      │
                  [Ethernet]
                      │
                  [Switch LAN]
                      │
                  [Raspberry Pi]
```

---

## 2. Accesso al Router

### 2.1 Primo accesso (router nuovo)

| Parametro | Valore default |
|---|---|
| IP LAN | `192.168.1.1` |
| Username WebUI | `admin` |
| Password WebUI | Stampata sull'etichetta del router |
| SSH | Disabilitato di default |

1. Collega il PC al router via Ethernet
2. Apri `http://192.168.1.1` nel browser
3. Accedi con le credenziali dell'etichetta
4. Al primo login ti chiede di cambiare password → **cambiala e annotala**

### 2.2 Accesso dopo configurazione

| Metodo | Comando/URL |
|---|---|
| WebUI | `http://192.168.6.208` (o l'IP che configuri) |
| SSH | `ssh root@192.168.6.208` |

---

## 3. Configurazione Iniziale

### 3.1 Impostare IP statico del router

**WebUI → Network → LAN**

| Campo | Valore |
|---|---|
| Protocol | Static |
| IPv4 address | `192.168.6.208` (o l'IP scelto per il sito) |
| Netmask | `255.255.255.0` |
| Gateway | `192.168.6.1` |

Save & Apply. Dopo il cambio IP, ricollegati al nuovo indirizzo.

**Oppure via SSH:**
```bash
uci set network.lan.ipaddr='192.168.6.208'
uci set network.lan.netmask='255.255.255.0'
uci set network.lan.gateway='192.168.6.1'
uci commit network
/etc/init.d/network restart
```

### 3.2 Abilitare SSH

**WebUI → System → Administration → Access Control**

| Campo | Valore |
|---|---|
| SSH Access | ✅ Enable |
| Port | 22 |
| Interface | LAN |

**Oppure via console (se hai accesso seriale):**
```bash
uci set dropbear.@dropbear[0].enable='1'
uci commit dropbear
/etc/init.d/dropbear restart
```

### 3.3 Verificare la SIM e la connessione

**WebUI → Status → Network → Mobile**

Verificare che appaia:
- **Connection state**: Connected
- **Operator**: il tuo operatore (es. WINDTRE)
- **Signal**: RSSI > -90 dBm

**Via SSH:**
```bash
# Stato SIM
ubus call gsm.modem0 exec '{"command":"AT+CPIN?","timeout":5}'
# Risposta attesa: +CPIN: READY

# Operatore
ubus call gsm.modem0 exec '{"command":"AT+COPS?","timeout":5}'

# Qualità segnale
ubus call gsm.modem0 exec '{"command":"AT+CSQ","timeout":5}'
# +CSQ: XX,YY — XX > 10 è sufficiente

# SMSC (centro servizi SMS)
ubus call gsm.modem0 exec '{"command":"AT+CSCA?","timeout":5}'
# Deve mostrare il numero SMSC dell'operatore
```

---

## 4. SMS Gateway — Ricezione SMS e Inoltro al Pi

Questa configurazione fa sì che ogni SMS ricevuto dal router venga inoltrato via HTTP POST al Raspberry Pi.

### 4.1 Via WebUI

1. **Services → Mobile Utilities → SMS Gateway**
2. Sezione **SMS Forwarding to HTTP**
3. Se non esiste una regola, clicca **Add**
4. Configura:

| Campo | Valore | Note |
|---|---|---|
| Enable | ✅ On | |
| URL | `http://IP_RASPBERRY:5000/sms/webhook` | Es: `http://192.168.6.209:5000/sms/webhook` |
| Method | POST | |
| Content-Type | application/x-www-form-urlencoded | (default) |
| Message field name | `text` | Il nome del campo che conterrà il testo SMS |
| Number field name | `number` | Il nome del campo che conterrà il numero mittente |

5. **Save & Apply**

### 4.2 Via SSH (comandi uci)

```bash
ssh root@192.168.6.208

# Verifica se esiste già una regola di forward
uci show sms_gateway | grep fwd_to_http

# Crea o modifica la regola
uci set sms_gateway.@fwd_to_http[0].enabled='1'
uci set sms_gateway.@fwd_to_http[0].url='http://192.168.6.209:5000/sms/webhook'
uci set sms_gateway.@fwd_to_http[0].method='post'
uci set sms_gateway.@fwd_to_http[0].message_name='text'
uci set sms_gateway.@fwd_to_http[0].number_name='number'
uci commit sms_gateway

# Verifica
uci get sms_gateway.@fwd_to_http[0].url
```

### 4.3 Cosa succede quando arriva un SMS

```
[Telefono] ──SMS via rete GSM──► [Modem Quectel nel RUT240]
                                       │
                                  [sms_gateway daemon]
                                  intercetta l'SMS
                                       │
                                  HTTP POST ──────────────► [Raspberry Pi]
                                  http://IP:5000/sms/webhook
                                  Body: number=%2B393427922612&text=DISTACCO+utenza+IT001Eufficio
```

### 4.4 Cambiare IP del Pi (es. sostituzione hardware)

```bash
ssh root@192.168.6.208
uci set sms_gateway.@fwd_to_http[0].url='http://NUOVO_IP:5000/sms/webhook'
uci commit sms_gateway
```

Non serve riavviare il router.

---

## 5. CGI Bridge — Invio SMS dal Pi via Router

### 5.1 Perché serve

Il comando nativo `gsmctl -s` per inviare SMS è **rotto** sul firmware RutOS 07.x (bug nel parser AT+CMGS). L'unico canale funzionante è `ubus call gsm.modem0 send_sms`, ma è eseguibile solo localmente sul router.

Il CGI bridge è uno script ash che espone `ubus send_sms` come endpoint HTTP, permettendo al Pi di inviare SMS con un semplice POST.

### 5.2 File da caricare

**File sorgente nel repository:** `A72/cgi_sms_send.sh`  
**Destinazione sul router:** `/www/cgi-bin/sms_send`

### 5.3 Installazione

#### Metodo A — Copia da PC via SCP

```powershell
# Da PowerShell sul PC
scp A72\cgi_sms_send.sh root@192.168.6.208:/www/cgi-bin/sms_send
ssh root@192.168.6.208 "chmod 755 /www/cgi-bin/sms_send"
```

#### Metodo B — Creazione diretta via SSH

```bash
ssh root@192.168.6.208

cat > /www/cgi-bin/sms_send << 'CGISCRIPT'
#!/bin/ash
# /www/cgi-bin/sms_send - CGI bridge to ubus send_sms
# Accepts POST with number= and text= parameters
# Deploy on Teltonika RUT240 to bypass broken gsmctl

echo "Content-Type: application/json"
echo ""

# Only allow POST
if [ "$REQUEST_METHOD" != "POST" ]; then
    echo '{"ok":false,"error":"method not allowed"}'
    exit 0
fi

# Read POST body
read -r POST_DATA

# URL-decode function (compatible with busybox ash)
urldecode() {
    printf '%b' "$(echo "$1" | sed 's/+/ /g; s/%\([0-9A-Fa-f][0-9A-Fa-f]\)/\\x\1/g')"
}

# Parameter extraction
IFS='&'
for PARAM in $POST_DATA; do
    KEY="${PARAM%%=*}"
    VAL="${PARAM#*=}"
    VAL=$(urldecode "$VAL")
    case "$KEY" in
        number) NUMBER="$VAL" ;;
        text)   TEXT="$VAL" ;;
    esac
done
unset IFS

# Validate
if [ -z "$NUMBER" ] || [ -z "$TEXT" ]; then
    echo '{"ok":false,"error":"missing number or text"}'
    exit 0
fi

# Normalize number: 0039... -> +39..., 39... -> +39...
case "$NUMBER" in
    +*) ;; # already E.164
    00*) NUMBER="+${NUMBER#00}" ;;
    39*) NUMBER="+$NUMBER" ;;
    *) NUMBER="+39$NUMBER" ;;
esac

# Sanitize for JSON (escape quotes and backslashes)
NUMBER=$(echo "$NUMBER" | sed 's/\\/\\\\/g; s/"/\\"/g')
TEXT=$(echo "$TEXT" | sed 's/\\/\\\\/g; s/"/\\"/g')

# Ensure PDU mode before every send
ubus call gsm.modem0 exec '{"command":"AT+CMGF=0","timeout":5}' >/dev/null 2>&1
sleep 0.5

# Send SMS via ubus (bypasses gsmctl, goes directly to mobifd)
RESULT=$(ubus call gsm.modem0 send_sms "{\"number\":\"$NUMBER\",\"text\":\"$TEXT\"}" 2>&1)
RET=$?

if echo "$RESULT" | grep -q "sms_used"; then
    USED=$(echo "$RESULT" | grep "sms_used" | tr -dc '0-9')
    echo "{\"ok\":true,\"sms_used\":$USED}"
elif echo "$RESULT" | grep -q "error"; then
    ERR_MSG=$(echo "$RESULT" | grep "error" | head -1 | sed 's/.*"error": *"\([^"]*\)".*/\1/')
    echo "{\"ok\":false,\"error\":\"$ERR_MSG\",\"raw\":\"$(echo $RESULT | tr '"' "'" | tr '\n' ' ')\"}"
else
    echo "{\"ok\":false,\"error\":\"unexpected\",\"raw\":\"$(echo $RESULT | tr '"' "'" | tr '\n' ' ')\"}"
fi
CGISCRIPT

chmod 755 /www/cgi-bin/sms_send
```

### 5.4 Verifica installazione

```bash
# Sul router
ls -la /www/cgi-bin/sms_send
# Output: -rwxr-xr-x 1 root root ... /www/cgi-bin/sms_send

# Test locale
curl -X POST http://localhost/cgi-bin/sms_send \
  -d "number=+393427922612&text=Test installazione CGI"
# Risposta: {"ok":true,"sms_used":1}
```

### 5.5 Come funziona

```
HTTP POST dal Pi                uhttpd (web server)         script ash           ubus/mobifd
─────────────────              ────────────────────         ──────────           ───────────
POST /cgi-bin/sms_send    ──►  riconosce /cgi-bin/    ──►  esegue lo      ──►  AT+CMGF=0
number=+39...                  come CGI, fork+exec         script                 │
text=Messaggio...                                           │                ubus send_sms
                                                            │                     │
                                                            │               modem Quectel
                                                            │               invia SMS via rete
                                                            │                     │
                          ◄── 200 OK ◄────────────────── {"ok":true} ◄── {"sms_used":1}
```

### 5.6 Note importanti

| Aspetto | Dettaglio |
|---|---|
| **Autenticazione** | Nessuna — uhttpd serve i CGI senza login |
| **Persistenza** | ✅ Sopravvive ai reboot (file su flash interna) |
| **Firmware update** | ❌ **NON sopravvive** — va reinstallato dopo ogni aggiornamento firmware |
| **Protocollo** | HTTP (non HTTPS) — comunicazione solo sulla LAN locale |
| **Latenza** | ~1-2 secondi per SMS (PDU encode + invio fisico) |
| **Risposta JSON** | `{"ok":true,"sms_used":N}` oppure `{"ok":false,"error":"..."}` |
| **PDU mode** | Impostato automaticamente (`AT+CMGF=0`) prima di ogni invio |

---

## 6. Modbus TCP — Opzionale

Il Modbus TCP è utile per monitoraggio remoto ma **non è usato per l'invio SMS** (dipende da gsmctl, che è rotto). Abilitarlo è opzionale.

### 6.1 Abilitazione via WebUI

**Services → Modbus → Modbus TCP Server**

| Campo | Valore |
|---|---|
| Enable | ✅ On |
| Port | 502 |
| Allow remote access | ✅ On |

### 6.2 Abilitazione via SSH

```bash
uci set modbus.modbus_tcp.enabled='1'
uci set modbus.modbus_tcp.port='502'
uci set modbus.modbus_tcp.allow_remote='1'
uci commit modbus
/etc/init.d/modbusd restart
```

### 6.3 Registri SMS (per riferimento futuro)

Se un futuro firmware corregge `gsmctl`, questi registri tornano utili:

| Registro | Tipo | Descrizione |
|---|---|---|
| 396 | Write U16 | Trigger invio (1 = invia) |
| 397–406 | Write 10 word | Numero destinatario (ASCII BE, 20 byte) |
| 407–486 | Write 80 word | Testo SMS (ASCII BE, 160 byte) |

---

## 7. Sicurezza e Firewall

### 7.1 Limitare accesso al CGI bridge (raccomandato)

Di default il CGI bridge è accessibile da qualsiasi IP nella LAN. Per limitare l'accesso solo al Pi:

```bash
ssh root@192.168.6.208

# Permetti solo il Pi di accedere al CGI
iptables -I INPUT -p tcp --dport 80 -s 192.168.6.209 -j ACCEPT
iptables -I INPUT -p tcp --dport 80 -s 192.168.6.207 -j ACCEPT
# Blocca tutti gli altri dall'accesso HTTP (attenzione: blocca anche la WebUI!)
# NON fare questo a meno che non hai un accesso alternativo (SSH)

# Per rendere permanente:
# Salva in /etc/firewall.user
echo "iptables -I INPUT -p tcp --dport 80 -s 192.168.6.209 -j ACCEPT" >> /etc/firewall.user
```

> **Attenzione**: le regole iptables bloccano anche la WebUI. Meglio non bloccare la porta 80 a meno che tu non abbia SSH sempre disponibile.

### 7.2 Password sicura

Cambia la password di default del router:
```bash
passwd
# Inserisci nuova password (minimo 8 caratteri, alfanumerica)
```

---

## 8. Verifica e Test

### 8.1 Checklist post-configurazione

```bash
ssh root@192.168.6.208

# 1. SIM attiva e registrata
ubus call gsm.modem0 exec '{"command":"AT+CPIN?","timeout":5}'
# → +CPIN: READY

# 2. SMS Gateway forward configurato
uci get sms_gateway.@fwd_to_http[0].url
# → http://192.168.6.209:5000/sms/webhook

uci get sms_gateway.@fwd_to_http[0].enabled
# → 1

# 3. CGI bridge presente e funzionante
ls -la /www/cgi-bin/sms_send
# → -rwxr-xr-x ... /www/cgi-bin/sms_send

curl -s -X POST http://localhost/cgi-bin/sms_send -d "number=test&text=test"
# → {"ok":... (anche se fallisce l'SMS, deve rispondere JSON)

# 4. Pi raggiungibile
ping -c 3 192.168.6.209
# → 3 packets transmitted, 3 received

# 5. Modem funzionante
ubus call gsm.modem0 info
# → deve mostrare stato del modem
```

### 8.2 Test invio SMS

```bash
# Dal router
curl -X POST http://localhost/cgi-bin/sms_send \
  -d "number=+393427922612&text=Test dal router $(date)"
# → {"ok":true,"sms_used":1}
# Verificare che l'SMS arrivi al telefono
```

### 8.3 Test ricezione → forward

1. Invia un SMS dal telefono al numero della SIM del router
2. Verifica che il Pi riceva il POST (guardando i log Flask)
3. Se non arriva, controlla il log di sistema del router:
   ```bash
   logread | grep -i sms | tail -20
   ```

---

## 9. Manutenzione

### 9.1 Dopo aggiornamento firmware

Il CGI bridge viene cancellato. Reinstallalo:

```bash
ssh root@192.168.6.208
# Reinstalla lo script CGI (sezione 5.3)
# Verifica che la configurazione SMS Gateway sia ancora presente
uci get sms_gateway.@fwd_to_http[0].url
```

### 9.2 Cambio SIM

Dopo il cambio SIM:
```bash
# Verifica registrazione
ubus call gsm.modem0 exec '{"command":"AT+CPIN?","timeout":5}'
ubus call gsm.modem0 exec '{"command":"AT+COPS?","timeout":5}'

# Verifica SMSC (potrebbe cambiare con operatore diverso)
ubus call gsm.modem0 exec '{"command":"AT+CSCA?","timeout":5}'

# Test invio
curl -X POST http://localhost/cgi-bin/sms_send \
  -d "number=+39XXXXXXXXXX&text=Test nuova SIM"
```

### 9.3 Reboot del router

Il CGI bridge e la configurazione persistono attraverso i reboot. Non serve fare nulla.

```bash
# Riavvio manuale
reboot
# oppure
ssh root@192.168.6.208 "reboot"
```

---

## 10. Troubleshooting

### SMS non inviati (CGI risponde errore)

| Errore | Causa | Soluzione |
|---|---|---|
| `{"ok":false,"error":"missing number or text"}` | Parametri POST mancanti | Verifica formato: `-d "number=+39...&text=..."` |
| `Command failed` o errore ubus | Modem occupato o PDU mode errato | Attendi 30s, poi: `ubus call gsm.modem0 exec '{"command":"AT+CMGF=0","timeout":5}'` |
| `Connection refused` su porta 80 | uhttpd non attivo | `/etc/init.d/uhttpd restart` |
| 404 Not Found | CGI bridge mancante | Reinstalla (sezione 5.3) |
| Timeout | Modem bloccato | `/etc/init.d/gsmd restart` e attendi 30s |

### SMS ricevuti ma non inoltrati

| Sintomo | Causa | Soluzione |
|---|---|---|
| POST non arriva al Pi | URL errata | `uci get sms_gateway.@fwd_to_http[0].url` |
| POST non arriva al Pi | Pi non raggiungibile | `ping IP_PI` dal router |
| POST non arriva al Pi | Flask non in ascolto | Verifica: `curl http://IP_PI:5000/sms/webhook -X POST -d "number=test&text=test"` |
| POST non arriva al Pi | Forward disabilitato | `uci get sms_gateway.@fwd_to_http[0].enabled` deve essere `1` |

### Modem non risponde

```bash
# Stato del daemon mobifd
ps | grep mobifd

# Se non c'è:
/etc/init.d/gsmd restart
sleep 10

# Verifica
ubus list | grep gsm
# Deve mostrare: gsm.modem0
```

---

## 11. Appendice — Comandi ubus di Riferimento

```bash
# === INVIO SMS ===
ubus call gsm.modem0 send_sms '{"number":"+393427922612","text":"Messaggio"}'
# → { "sms_used": 1 }

# === LETTURA SMS ===
ubus call gsm.modem0 read_sms '{"index":1}'

# === AT COMMANDS ===
ubus call gsm.modem0 exec '{"command":"AT+CMGF=0","timeout":5}'     # PDU mode
ubus call gsm.modem0 exec '{"command":"AT+CSCA?","timeout":5}'      # SMSC center
ubus call gsm.modem0 exec '{"command":"AT+CSQ","timeout":5}'        # signal quality
ubus call gsm.modem0 exec '{"command":"AT+CPIN?","timeout":5}'      # SIM status
ubus call gsm.modem0 exec '{"command":"AT+CREG?","timeout":5}'      # network registration
ubus call gsm.modem0 exec '{"command":"AT+COPS?","timeout":5}'      # operator

# === INFO ===
ubus call gsm.modem0 info            # stato completo modem
ubus call gsm.modem0 get_iccid       # ICCID SIM
ubus call gsm.modem0 get_imsi        # IMSI SIM

# === LISTA METODI ===
ubus -v list gsm.modem0
```

---

## 12. Appendice — Dati Router in Produzione

### Router Corna (192.168.6.208)

```
Modello:         Teltonika RUT240
Firmware:        RUT2_R_00.07.06.19
Modem:           Quectel EC25-EC (rev 25.0)
Operatore:       WINDTRE (PLMN 22288)
Banda:           B20 (800 MHz LTE)
SMSC:            +393205858500
Porta seriale:   /dev/ttyUSB2
IP LAN:          192.168.6.208
Porta Modbus:    502
SMS Forward URL: http://192.168.6.209:5000/sms/webhook
```

### File custom sul router

| Path | Tipo | Descrizione |
|---|---|---|
| `/www/cgi-bin/sms_send` | Script ash | CGI bridge per invio SMS (ubus → mobifd → modem) |

### Configurazione UCI salvata

```
sms_gateway.@fwd_to_http[0].enabled='1'
sms_gateway.@fwd_to_http[0].url='http://192.168.6.209:5000/sms/webhook'
sms_gateway.@fwd_to_http[0].method='post'
sms_gateway.@fwd_to_http[0].message_name='text'
sms_gateway.@fwd_to_http[0].number_name='number'
```

---

## Checklist Rapida — Nuovo Router

- [ ] Accedi alla WebUI e cambia password admin
- [ ] Imposta IP statico LAN
- [ ] Abilita SSH
- [ ] Inserisci SIM e verifica connessione mobile
- [ ] Configura SMS Gateway forward (sezione 4)
- [ ] Installa CGI bridge (sezione 5)
- [ ] Testa invio SMS: `curl -X POST http://IP_ROUTER/cgi-bin/sms_send -d "number=+39.../&text=test"`
- [ ] Testa ricezione: invia SMS dal telefono e verifica che arrivi al Pi
