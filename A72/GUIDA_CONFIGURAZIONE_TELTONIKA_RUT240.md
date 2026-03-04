# Guida Completa: Configurazione Teltonika RUT240 per Sistema Teledistacco

**Data:** 4 Marzo 2026  
**Firmware testato:** RUT2_R_00.07.06.19 (RutOS 7.x)  
**Modello:** Teltonika RUT240 con modem Quectel EC25-EC  
**Operatore testato:** WINDTRE Italia

---

## Indice

1. [Panoramica del problema e della soluzione](#1-panoramica)
2. [Accesso al router](#2-accesso-al-router)
3. [Configurazione SMS Gateway (ricezione SMS → Pi)](#3-sms-gateway)
4. [Installazione CGI Bridge (invio SMS dal Pi)](#4-cgi-bridge)
5. [Configurazione Modbus TCP (opzionale)](#5-modbus-tcp)
6. [Verifica e test](#6-verifica-e-test)
7. [Perché questa architettura e non altre](#7-perche-cgi)
8. [Riferimento comandi ubus](#8-riferimento-ubus)
9. [Troubleshooting](#9-troubleshooting)
10. [Checklist nuovo router](#10-checklist-nuovo-router)

---

## 1. Panoramica

### Il problema

Il Teltonika RUT240 con firmware 07.x ha un **bug critico in `gsmctl`** (il comando CLI per inviare SMS). Il parser delle risposte AT interattive (`AT+CMGS`) non funziona:

```
# Questo FALLISCE sempre con "Failed to parse response"
gsmctl -s -n +393427922612 -m "Testo qualsiasi"
```

Questo bug rende inutilizzabili anche:
- I **registri Modbus** per SMS (il trigger reg 396 chiama `gsmctl` come backend)
- Le **API JSON-RPC** standard per SMS

### La soluzione: architettura a due gambe

```
╔═══════════════════════════════════════════════════════════════════╗
║                    RICEZIONE SMS (inbound)                       ║
║                                                                   ║
║  [Telefono] ──SMS──► [RUT240 modem] ──HTTP POST──► [Pi :5000]   ║
║                       SMS Gateway                   Flask webhook ║
║                       (configurato                                ║
║                        dalla WebUI)                               ║
╚═══════════════════════════════════════════════════════════════════╝

╔═══════════════════════════════════════════════════════════════════╗
║                    INVIO SMS (outbound)                           ║
║                                                                   ║
║  [Pi] ──HTTP POST──► [RUT240 /cgi-bin/sms_send] ──ubus──► modem ║
║        CGI bridge      script ash custom                          ║
║        (bypassa         chiama ubus → mobifd                      ║
║         gsmctl)         (l'unico path funzionante)                ║
╚═══════════════════════════════════════════════════════════════════╝
```

**Ricezione**: usa la funzione SMS Gateway nativa del router (funziona perfettamente).  
**Invio**: usa un CGI bridge custom che chiama `ubus call gsm.modem0 send_sms` (bypassa `gsmctl`).

---

## 2. Accesso al Router

### Via Web (WebUI)

```
URL:  http://192.168.6.208
User: admin
Pass: (la password che hai impostato)
```

### Via SSH

```bash
ssh root@192.168.6.208
# password: (la password root del router)
```

> **Nota**: SSH deve essere abilitato. WebUI → System → Administration → Access Control → SSH Access → Enable.

### Dati rete del nostro impianto

| Parametro | Valore |
|---|---|
| IP Router | 192.168.6.208 |
| IP Raspberry Pi | 192.168.6.207 |
| Porta Modbus | 502 |
| Porta Flask (Pi) | 5000 |
| Operatore SIM | WINDTRE |
| SMSC | +393205858500 |
| Porta seriale modem | /dev/ttyUSB2 |

---

## 3. Configurazione SMS Gateway (Ricezione SMS → Pi)

Questo è il meccanismo nativo del router per inoltrare gli SMS ricevuti via HTTP POST.

### 3.1 Via WebUI

1. Vai su **Services → Mobile Utilities → SMS Gateway**
2. Sezione **SMS Forwarding to HTTP**
3. Configura:

| Campo | Valore |
|---|---|
| Enable | ✅ On |
| URL | `http://192.168.6.207:5000/sms/webhook` |
| Method | POST |
| Message field name | `text` |
| Number field name | `number` |

4. Clicca **Save & Apply**

### 3.2 Via SSH (uci commands)

```bash
ssh root@192.168.6.208

# Verifica configurazione attuale
uci show sms_gateway | grep fwd_to_http

# Imposta/modifica l'URL di forward
uci set sms_gateway.@fwd_to_http[0].enabled='1'
uci set sms_gateway.@fwd_to_http[0].url='http://192.168.6.207:5000/sms/webhook'
uci set sms_gateway.@fwd_to_http[0].method='post'
uci set sms_gateway.@fwd_to_http[0].message_name='text'
uci set sms_gateway.@fwd_to_http[0].number_name='number'
uci commit sms_gateway

# Verifica
uci get sms_gateway.@fwd_to_http[0].url
# Output atteso: http://192.168.6.207:5000/sms/webhook
```

### 3.3 Cosa succede quando arriva un SMS

1. Il modem Quectel riceve l'SMS via rete GSM
2. Il daemon `sms_gateway` lo intercetta
3. Esegue HTTP POST all'URL configurato con:
   ```
   POST http://192.168.6.207:5000/sms/webhook
   Content-Type: application/x-www-form-urlencoded

   number=%2B393427922612&text=DISTACCO+utenza+IT001Eufficio
   ```
4. Il Flask webhook sul Pi riceve e processa il comando

### 3.4 Per cambiare IP del Pi (es. nuovo Pi)

```bash
ssh root@192.168.6.208
uci set sms_gateway.@fwd_to_http[0].url='http://NUOVO_IP:5000/sms/webhook'
uci commit sms_gateway
```

---

## 4. Installazione CGI Bridge (Invio SMS dal Pi)

Questo è lo script custom che permette al Pi di inviare SMS tramite il router.

### 4.1 Perché serve

Il comando standard `gsmctl -s` è rotto sul firmware 07.x. L'unico modo affidabile per inviare SMS è:

```bash
ubus call gsm.modem0 send_sms '{"number":"+393427922612","text":"Messaggio"}'
```

Ma `ubus` è eseguibile solo **localmente sul router**, non da remoto. Il CGI bridge espone questa funzionalità via HTTP.

### 4.2 Installazione (SSH sul router)

```bash
ssh root@192.168.6.208

# Crea lo script CGI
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

# Ensure PDU mode (CMGF=0) prima di ogni invio
ubus call gsm.modem0 exec '{"command":"AT+CMGF=0","timeout":5}' >/dev/null 2>&1
sleep 0.5

# Send SMS via ubus (bypassa gsmctl, va direttamente a mobifd)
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

# Rendi eseguibile
chmod 755 /www/cgi-bin/sms_send

# Verifica che esista e sia eseguibile
ls -la /www/cgi-bin/sms_send
```

### 4.3 Test del CGI bridge (dal router stesso)

```bash
# Test locale (dal router via SSH)
curl -X POST http://localhost/cgi-bin/sms_send \
  -d "number=+393427922612&text=Test CGI bridge dal router"
# Risposta attesa: {"ok":true,"sms_used":1}
```

### 4.4 Test del CGI bridge (dal Pi o dal PC)

```bash
# Dal Pi o da qualsiasi macchina nella stessa rete
curl -X POST http://192.168.6.208/cgi-bin/sms_send \
  -d "number=+393427922612&text=Test CGI bridge da remoto"
# Risposta attesa: {"ok":true,"sms_used":1}
```

### 4.5 Come funziona internamente

```
    HTTP POST                    uhttpd                 ash script               ubus/mobifd
   (dal Pi)                   (web server)            (CGI bridge)              (daemon modem)
      │                           │                        │                         │
      │  POST /cgi-bin/sms_send   │                        │                         │
      │  number=...&text=...      │                        │                         │
      │──────────────────────────►│                        │                         │
      │                           │  fork + exec           │                         │
      │                           │───────────────────────►│                         │
      │                           │                        │  AT+CMGF=0             │
      │                           │                        │────────────────────────►│
      │                           │                        │                         │
      │                           │                        │  ubus send_sms          │
      │                           │                        │  {number, text}         │
      │                           │                        │────────────────────────►│
      │                           │                        │                         │ AT+CMGS
      │                           │                        │                         │ (interno)
      │                           │                        │  {"sms_used": 1}        │
      │                           │                        │◄────────────────────────│
      │                           │  {"ok":true,...}       │                         │
      │                           │◄───────────────────────│                         │
      │  200 OK                   │                        │                         │
      │  {"ok":true,"sms_used":1} │                        │                         │
      │◄──────────────────────────│                        │                         │
```

### 4.6 Note importanti

- Lo script è `/www/cgi-bin/sms_send` — il web server `uhttpd` (già attivo) serve automaticamente tutto ciò che è in `/www/cgi-bin/` come CGI
- **Non serve riavviare nessun servizio** dopo aver creato il file
- Il file **sopravvive ai reboot** del router (è sulla flash interna)
- Il file **NON sopravvive agli aggiornamenti firmware** — dopo un firmware update va reinstallato
- La URL-decode gestisce tutti i caratteri speciali (`=`, `+`, spazi, ecc.)
- `AT+CMGF=0` viene impostato prima di ogni invio per garantire compatibilità PDU

---

## 5. Configurazione Modbus TCP (opzionale)

Il Modbus TCP è abilitato ma **non usato per l'invio SMS** (dipende da gsmctl rotto). È utile per leggere dati di stato del router.

### 5.1 Abilitazione via WebUI

1. **Services → Modbus → Modbus TCP Server**
2. Enable: ✅ On
3. Port: 502
4. Allow remote access: ✅ On

### 5.2 Abilitazione via SSH

```bash
uci set modbus.modbus_tcp.enabled='1'
uci set modbus.modbus_tcp.port='502'
uci set modbus.modbus_tcp.allow_remote='1'
uci commit modbus
/etc/init.d/modbusd restart
```

### 5.3 Registri SMS Modbus (per riferimento futuro)

Se un futuro firmware fix `gsmctl`, questi registri torneranno utili:

| Registro | Tipo | Descrizione |
|---|---|---|
| 396 | Write (1=trigger) | Trigger invio SMS (scrive 1 per inviare) |
| 397–406 | Write (10 word) | Numero destinatario (ASCII, 20 byte) |
| 407–486 | Write (80 word) | Testo SMS (ASCII, 160 byte) |

Sequenza:
1. Scrivi 90 registri in blocco da 397 (numero + testo)
2. Scrivi 1 nel registro 396 (trigger)
3. Il modem invia l'SMS

### 5.4 Custom Register Block (per ricezione SMS via Modbus)

Se in futuro vuoi ricevere SMS via Modbus (senza webhook):

1. WebUI → Services → Modbus → Modbus TCP Server → Custom Register Block
2. Enable: On
3. First register: 1025
4. Register count: 128

Registri custom nella nostra config:

| Registro | Uso |
|---|---|
| 1025 | Flag: 1=nuovo SMS, 0=letto |
| 1026–1035 | Numero mittente (10 word, 20 byte) |
| 1036–1115 | Testo SMS (80 word, 160 byte) |

---

## 6. Verifica e Test

### 6.1 Verifica SMS Gateway (ricezione)

```bash
# Dal router: controlla la configurazione
ssh root@192.168.6.208 "uci show sms_gateway | grep fwd_to_http"

# Output atteso (tutte queste righe):
# sms_gateway.@fwd_to_http[0]=fwd_to_http
# sms_gateway.@fwd_to_http[0].enabled='1'
# sms_gateway.@fwd_to_http[0].url='http://192.168.6.207:5000/sms/webhook'
# sms_gateway.@fwd_to_http[0].method='post'
# sms_gateway.@fwd_to_http[0].message_name='text'
# sms_gateway.@fwd_to_http[0].number_name='number'
```

### 6.2 Verifica CGI Bridge (invio)

```bash
# Test dal Pi (o da qualsiasi macchina nella rete)
curl -s -X POST http://192.168.6.208/cgi-bin/sms_send \
  -d "number=+393427922612&text=Test verifica CGI"

# Risposta OK:
# {"ok":true,"sms_used":1}

# Risposta errore (esempio):
# {"ok":false,"error":"missing number or text"}
```

### 6.3 Verifica servizio modem (dal router)

```bash
ssh root@192.168.6.208

# Il daemon mobifd deve essere attivo
ps | grep mobifd

# ubus deve esporre gsm.modem0
ubus list | grep gsm

# Info modem
ubus call gsm.modem0 info

# Test invio diretto (ultimo resort di debug)
ubus call gsm.modem0 send_sms '{"number":"+393427922612","text":"Test ubus diretto"}'
# Risposta: { "sms_used": 1 }
```

### 6.4 Test end-to-end completo

1. **Sul Pi**: verifica che il servizio sia attivo
   ```bash
   sudo systemctl status teledistacco.service
   ss -tlnp | grep 5000
   ```

2. **Dal telefono**: invia SMS al numero del Teltonika
   ```
   utenza IT001Eufficio stato Input - Output
   ```

3. **Sul Pi**: monitora i log
   ```bash
   sudo journalctl -u teledistacco.service -f
   ```

4. **Sul telefono**: attendi la risposta SMS (~15-20 secondi)
   ```
   Utenza IT001Eufficio stato - Input=0 - Output=0
   ```

---

## 7. Perché CGI Bridge e Non Altre Soluzioni

### Metodi testati e risultati

| # | Metodo | Funziona? | Motivo |
|---|---|---|---|
| 1 | `gsmctl -s` (CLI) | ❌ No | Bug parser risposte AT nel firmware 07.x |
| 2 | Modbus TCP reg 396 trigger | ❌ No | Usa `gsmctl` come backend → stesso bug |
| 3 | JSON-RPC `/ubus` | ⚠️ Parziale | Richiede autenticazione complessa, token refresh |
| 4 | AT commands `/dev/ttyUSB2` | ⚠️ Pericoloso | Conflitto con mobifd, può bloccare il modem |
| 5 | **CGI bridge → ubus** | ✅ **Sì** | Bypassa gsmctl, va diretto a mobifd |

### Vantaggi del CGI bridge

1. **Nessuna autenticazione necessaria** — uhttpd serve i CGI senza login
2. **Nessun token/sessione da gestire** — stateless, ogni POST è indipendente
3. **~50 righe di ash** — minima complessità, facile da debuggare
4. **Nessuna dipendenza lato Pi** — basta `requests.post()` (o `curl`)
5. **Persiste dopo i reboot** — file sulla flash
6. **Latenza minima** — risposta in <2 secondi
7. **Risposta JSON strutturata** — facile da parsare in Python

### Svantaggi (mitigabili)

1. **Nessuna autenticazione** — chiunque nella LAN può inviare SMS. Mitigazione: firewall iptables sul router per limitare IP sorgente
2. **Non sopravvive a firmware update** — va reinstallato. Mitigazione: tenere `cgi_sms_send.sh` nel repo
3. **Specifico per RutOS/OpenWrt** — non portabile ad altri router. Mitigazione: il concetto (CGI → comando locale) è universale

---

## 8. Riferimento Comandi ubus

Comandi disponibili su `gsm.modem0`:

```bash
# Invia SMS
ubus call gsm.modem0 send_sms '{"number":"+393427922612","text":"Messaggio"}'
# → { "sms_used": 1 }

# Leggi un SMS dallo storage SIM
ubus call gsm.modem0 read_sms '{"index":1}'

# Cancella un SMS
ubus call gsm.modem0 delete_sms '{"index":1}'

# Esegui comando AT arbitrario
ubus call gsm.modem0 exec '{"command":"AT+CMGF=0","timeout":5}'
ubus call gsm.modem0 exec '{"command":"AT+CSCA?","timeout":5}'    # SMSC center
ubus call gsm.modem0 exec '{"command":"AT+CSQ","timeout":5}'      # signal quality

# Info stato modem
ubus call gsm.modem0 info

# ICCID della SIM
ubus call gsm.modem0 get_iccid

# IMSI della SIM
ubus call gsm.modem0 get_imsi

# Lista tutti i metodi disponibili
ubus -v list gsm.modem0
```

---

## 9. Troubleshooting

### SMS non inviati (CGI bridge risponde errore)

```bash
# 1. Verifica che il modem funzioni
ssh root@192.168.6.208
ubus call gsm.modem0 info
# Deve mostrare operator, signal, ecc.

# 2. Verifica PDU mode
ubus call gsm.modem0 exec '{"command":"AT+CMGF?","timeout":5}'
# Se risponde +CMGF: 1 (text mode), forza PDU:
ubus call gsm.modem0 exec '{"command":"AT+CMGF=0","timeout":5}'

# 3. Test invio diretto
ubus call gsm.modem0 send_sms '{"number":"+393427922612","text":"test"}'

# 4. Se "Command failed" → il modem potrebbe essere occupato
# Attendi 30 secondi e riprova. Se persiste, riavvia mobifd:
/etc/init.d/gsmd restart
```

### SMS inviati ma con caratteri strani

Il CGI bridge decodifica l'URL encoding. Se il testo arriva con `%3D` invece di `=`:
- Verifica che la funzione `urldecode()` nello script sia quella corretta (con `printf '%b'`)
- Ri-installa lo script dal repository

### SMS ricevuti dal router ma non inoltrati al Pi

```bash
# 1. Verifica URL di forward
uci get sms_gateway.@fwd_to_http[0].url
uci get sms_gateway.@fwd_to_http[0].enabled

# 2. Verifica raggiungibilità Pi dal router
ping -c 3 192.168.6.207

# 3. Verifica che Flask sia in ascolto
# (dal router o da qualsiasi macchina)
curl -s http://192.168.6.207:5000/sms/webhook -X POST -d "number=test&text=test"
```

### CGI bridge non trovato (404)

```bash
# Verifica che il file esista ed sia eseguibile
ls -la /www/cgi-bin/sms_send
# Se manca, reinstallalo (sezione 4.2)

# Verifica che uhttpd sia attivo
ps | grep uhttpd

# Verifica configurazione uhttpd per CGI
uci show uhttpd | grep cgi
# Deve contenere: uhttpd.main.cgi_prefix='/cgi-bin'
```

### Modem non risponde

```bash
# Verifica stato SIM
ubus call gsm.modem0 exec '{"command":"AT+CPIN?","timeout":5}'
# Deve rispondere: +CPIN: READY

# Verifica registrazione rete
ubus call gsm.modem0 exec '{"command":"AT+CREG?","timeout":5}'
# 0,1 = registrato home | 0,5 = roaming

# Verifica segnale
ubus call gsm.modem0 exec '{"command":"AT+CSQ","timeout":5}'
# +CSQ: XX,YY — XX > 10 è sufficiente

# Riavvio completo modem
/etc/init.d/gsmd restart
sleep 10
ubus call gsm.modem0 info
```

---

## 10. Checklist Nuovo Router Teltonika

Per configurare un **nuovo** RUT240 da zero:

### Configurazione base
- [ ] Accedi alla WebUI (`192.168.1.1` default) e imposta password admin
- [ ] Configura IP statico LAN (es. `192.168.6.208`)
- [ ] Abilita SSH: System → Administration → Access Control → SSH
- [ ] Inserisci SIM e verifica connessione mobile

### SMS Gateway (ricezione)
- [ ] Services → Mobile Utilities → SMS Gateway
- [ ] Abilita "SMS Forwarding to HTTP"
- [ ] URL: `http://IP_DEL_PI:5000/sms/webhook`
- [ ] Method: POST
- [ ] Message field: `text`
- [ ] Number field: `number`
- [ ] Save & Apply

### CGI Bridge (invio)
- [ ] SSH al router: `ssh root@IP_ROUTER`
- [ ] Copia-incolla lo script della sezione 4.2
- [ ] `chmod 755 /www/cgi-bin/sms_send`
- [ ] Testa: `curl -X POST http://localhost/cgi-bin/sms_send -d "number=+39XXXXXXXXXX&text=test"`

### Modbus TCP (opzionale)
- [ ] Services → Modbus → Modbus TCP Server → Enable
- [ ] Port: 502
- [ ] Allow remote: On

### Verifica finale
- [ ] Invia SMS di test dal telefono al numero della SIM del router
- [ ] Verifica che il Pi riceva il webhook
- [ ] Verifica che la risposta SMS arrivi al telefono

---

## Appendice: Dati del Router Attuale

```
Modello:        Teltonika RUT240
Firmware:       RUT2_R_00.07.06.19
Modem:          Quectel EC25-EC (rev 25.0)
Operatore:      WINDTRE (PLMN 22288)
Banda:          B20 (800 MHz LTE)
SMSC:           +393205858500
Porta seriale:  /dev/ttyUSB2 (AT commands via mobifd)
IP LAN:         192.168.6.208
MAC:            (sulla etichetta del router)
SIM ICCID:      8939883245101324808F
```

### File sul router (custom)

| Path | Descrizione |
|---|---|
| `/www/cgi-bin/sms_send` | CGI bridge per invio SMS (script ash) |

### Configurazione UCI rilevante

```
sms_gateway.@fwd_to_http[0].enabled='1'
sms_gateway.@fwd_to_http[0].url='http://192.168.6.207:5000/sms/webhook'
sms_gateway.@fwd_to_http[0].method='post'
sms_gateway.@fwd_to_http[0].message_name='text'
sms_gateway.@fwd_to_http[0].number_name='number'
```
