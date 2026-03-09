# Differenze Teltonika RUT230 vs RUT240 — Progetto Teledistacco A72

**Data:** 6 Marzo 2026
**Autore:** CORNASRL — analisi comparativa da test su campo

---

## 1. Tabella comparativa hardware e firmware

| Parametro | RUT230 (Config 2) | RUT240 (Config 1) |
|---|---|---|
| **Modello** | Teltonika RUT230 | Teltonika RUT240 |
| **Firmware** | RUT2XX_R_00.01.10 | RUT2_R_00.07.06.19 (RutOS 7.x) |
| **Modem** | Quectel UC20 | Quectel EC25-EC |
| **Tecnologia** | 3G HSPA+ | 4G LTE |
| **Porte seriali** | /dev/ttyUSB0-3, /dev/modem_cmd | /dev/ttyUSB0-3 |
| **Daemon modem** | `gsmd` (legacy) | `mobifd` (moderno) |
| **IP in produzione** | 192.168.6.208 | 192.168.6.208 |

---

## 2. Differenze critiche per il teledistacco

### 2.1 Invio SMS (`gsmctl -S -s`)

| Aspetto | RUT230 | RUT240 |
|---|---|---|
| `gsmctl -S -s` | **FUNZIONA** | **ROTTO** (bug parser AT+CMGS) |
| Risposta tipica | `OK` | `Failed to parse response` |
| Causa | Parser gestisce correttamente la sequenza AT interattiva | Bug nel parser delle risposte AT interattive nel firmware 07.x |

### 2.2 Interfaccia ubus

| Aspetto | RUT230 | RUT240 |
|---|---|---|
| `ubus list` | dhcp, network, system, session, uci... | + `gsm.modem0`, molti altri |
| `gsm.modem0` | **NON ESISTE** | Disponibile (send_sms, read_sms, exec, info...) |
| `ubus call gsm.modem0 send_sms` | N/A | Funziona (bypassa gsmctl) |
| `ubus call gsm.modem0 exec` | N/A | Funziona (AT commands via mobifd) |

### 2.3 Modbus TCP

| Aspetto | RUT230 | RUT240 |
|---|---|---|
| Servizio modbusd | Non verificato | Disponibile, porta 502 |
| Registri SMS (396-486) | Non testati | Funzionano solo con CMGF=0 pre-impostato |
| Trigger reg 396 backend | Usa gsmctl | Usa gsmctl (rotto) |
| Custom register block | Non disponibile | Configurabile (1025+) |

### 2.4 CGI e Web API

| Aspetto | RUT230 | RUT240 |
|---|---|---|
| `/www/cgi-bin/sms_send` (fabbrica) | Binario ELF (50KB), errore CMS 500 | Non presente di default |
| Web API `/api/*` | Non disponibili | Parzialmente disponibili (login OK, send SMS no) |
| JSON-RPC `/ubus` | Non disponibile | Disponibile (login + send_sms con timeout) |
| uhttpd CGI support | Si | Si |

---

## 3. Soluzione adottata per ogni modello

### RUT230: CGI bridge `/cgi-bin/sms_api`

```
[Pi] --POST--> http://192.168.6.208/cgi-bin/sms_api
                       |
                  script ash custom
                  gsmctl -S -s "+39... testo"
                       |
                  modem Quectel UC20 --> rete GSM
```

Script installato su `/www/cgi-bin/sms_api` (NON sovrascrive il binario di fabbrica su `/www/cgi-bin/sms_send`).
Usa `gsmctl` che funziona correttamente su questo firmware.

### RUT240: CGI bridge `/cgi-bin/sms_send`

```
[Pi] --POST--> http://192.168.6.208/cgi-bin/sms_send
                       |
                  script ash custom
                  ubus call gsm.modem0 exec AT+CMGF=0
                  ubus call gsm.modem0 send_sms
                       |
                  mobifd --> modem Quectel EC25 --> rete GSM
```

Script installato su `/www/cgi-bin/sms_send` (file custom, non di fabbrica).
Usa `ubus` perche `gsmctl` e rotto su firmware 07.x.

---

## 4. Configurazione YAML per ogni modello

### Per RUT230

```yaml
teltonika:
  send_strategy: "cgi"
  send_path: "/cgi-bin/sms_api"      # <-- path specifico RUT230
  url: "http://192.168.6.208"
  send_method: "post"
  number_field: "number"
  text_field: "text"
```

### Per RUT240

```yaml
teltonika:
  send_strategy: "cgi"
  send_path: "/cgi-bin/sms_send"     # <-- path specifico RUT240
  url: "http://192.168.6.208"
  send_method: "post"
  number_field: "number"
  text_field: "text"
```

L'unica differenza nella config YAML e il `send_path`.

---

## 5. Configurazione SMS Gateway (ricezione) — identica

Entrambi i modelli supportano SMS Gateway forward via HTTP POST.

```
# Verifica (SSH sul router)
cat /etc/config/sms_gateway | grep url

# RUT230: sezione post_get
config post_get 'post_get'
    option url 'http://192.168.6.209:5000/sms/webhook'
    option method 'POST'

# RUT240: sezione fwd_to_http (uci)
sms_gateway.@fwd_to_http[0].url='http://192.168.6.209:5000/sms/webhook'
```

Il formato del POST in arrivo e identico: `number=+39...&text=...`

---

## 6. Comandi diagnostici per modello

### RUT230 (firmware 01.x)

```bash
# Stato generale
cat /etc/version                           # firmware
gsmctl -m                                  # modello modem (UC20)
gsmctl -q                                  # segnale dBm
gsmctl -z                                  # stato SIM

# SMS
gsmctl -S -t                               # memoria SMS (used/total)
gsmctl -S -l all                           # lista tutti SMS
gsmctl -S -s "+393427922612 testo"         # INVIA SMS (funziona!)
gsmctl -S -d 1                             # cancella SMS indice 1

# Gateway config
cat /etc/config/sms_gateway

# Test CGI bridge
curl -s -X POST http://localhost/cgi-bin/sms_api \
  -d "number=%2B393427922612&text=Test"
```

### RUT240 (firmware 07.x)

```bash
# Stato generale
cat /etc/version                           # firmware
ubus call gsm.modem0 info                 # info completa modem
ubus call gsm.modem0 exec '{"command":"AT+CSQ","timeout":5}'  # segnale
gsmctl -z                                  # stato SIM

# SMS
gsmctl -S -t                               # memoria SMS
ubus call gsm.modem0 read_sms '{"index":1}'  # leggi SMS
gsmctl -S -s "+39... testo"                # NON USARE (rotto)

# Metodo corretto per inviare SMS:
ubus call gsm.modem0 exec '{"command":"AT+CMGF=0","timeout":5}'
ubus call gsm.modem0 send_sms '{"number":"+393427922612","text":"Test"}'

# Gateway config
uci show sms_gateway | grep fwd_to_http

# Test CGI bridge
curl -s -X POST http://localhost/cgi-bin/sms_send \
  -d "number=%2B393427922612&text=Test"
```

---

## 7. Deploy CGI bridge — checklist per modello

### Su RUT230 nuovo

```bash
ssh root@IP_ROUTER

cat > /www/cgi-bin/sms_api << 'CGISCRIPT'
#!/bin/ash
echo "Content-Type: application/json"
echo ""
if [ "$REQUEST_METHOD" != "POST" ]; then
    echo '{"ok":false,"error":"method not allowed"}'
    exit 0
fi
read -r POST_DATA
urldecode() {
    printf '%b' "$(echo "$1" | sed 's/+/ /g; s/%\([0-9A-Fa-f][0-9A-Fa-f]\)/\\x\1/g')"
}
NUMBER="" TEXT=""
IFS='&'
for PARAM in $POST_DATA; do
    KEY="${PARAM%%=*}"; VAL="${PARAM#*=}"; VAL=$(urldecode "$VAL")
    case "$KEY" in number) NUMBER="$VAL" ;; text) TEXT="$VAL" ;; esac
done
unset IFS
if [ -z "$NUMBER" ] || [ -z "$TEXT" ]; then
    echo '{"ok":false,"error":"missing number or text"}'
    exit 0
fi
case "$NUMBER" in +*) ;; 00*) NUMBER="+${NUMBER#00}" ;; 39*) NUMBER="+$NUMBER" ;; *) NUMBER="+39$NUMBER" ;; esac
NUMBER=$(echo "$NUMBER" | sed 's/\\/\\\\/g; s/"/\\"/g')
TEXT=$(echo "$TEXT" | sed 's/\\/\\\\/g; s/"/\\"/g')
RESULT=$(gsmctl -S -s "$NUMBER $TEXT" 2>&1)
if [ "$RESULT" = "OK" ] || echo "$RESULT" | grep -qi "ok"; then
    echo '{"ok":true,"sms_used":1}'
else
    ERR=$(echo "$RESULT" | tr '"' "'" | tr '\n' ' ')
    echo "{\"ok\":false,\"error\":\"$ERR\"}"
fi
CGISCRIPT

chmod 755 /www/cgi-bin/sms_api
curl -s -X POST http://localhost/cgi-bin/sms_api \
  -d "number=%2B393427922612&text=Deploy+test"
```

### Su RUT240 nuovo

Vedere il file `GUIDA_CONFIGURAZIONE_TELTONIKA_RUT240.md` sezione 5 per lo script completo che usa `ubus` su path `/cgi-bin/sms_send`.

---

## 8. Problemi noti per modello

### RUT230

| Problema | Descrizione | Workaround |
|---|---|---|
| Memoria SMS limitata | 50 slot, si riempie con SMS non cancellati | Cron pulizia o `delete_sms '1'` nel gateway |
| No ubus modem | gsm.modem0 non disponibile | Usare gsmctl per tutto |
| 3G only | Quectel UC20 non supporta LTE | Nessuno (hardware limit) |
| CGI fabbrica inutile | `/www/cgi-bin/sms_send` e un binario che da CMS ERROR 500 | Usare path alternativo `/cgi-bin/sms_api` |

### RUT240

| Problema | Descrizione | Workaround |
|---|---|---|
| gsmctl rotto | Bug parser AT+CMGS su firmware 07.x | Usare ubus o CGI bridge |
| Modbus dipende da gsmctl | Trigger reg 396 chiama gsmctl internamente | Usare CGI bridge |
| API JSON-RPC instabile | Token refresh, timeout su send_sms | Usare CGI bridge (stateless) |
| Firmware update cancella CGI | `/www/cgi-bin/sms_send` va reinstallato | Tenere script nel repo |

---

## 9. Matrice di compatibilita del responder

Il file `teledistacco_sms_responder.py` supporta entrambi i router senza modifiche al codice.
L'unica differenza e nel file `teledistacco_config.yaml`:

| Parametro config | RUT230 | RUT240 |
|---|---|---|
| `modem_type` | `"teltonika"` | `"teltonika"` |
| `teltonika.send_strategy` | `"cgi"` | `"cgi"` |
| `teltonika.send_path` | `"/cgi-bin/sms_api"` | `"/cgi-bin/sms_send"` |
| Tutto il resto | Identico | Identico |

---

## 10. Come identificare il modello router

```bash
ssh root@192.168.6.208

# Metodo 1: versione firmware
cat /etc/version
# RUT230: RUT2XX_R_00.01.xx
# RUT240: RUT2_R_00.07.xx

# Metodo 2: modello modem
gsmctl -m
# RUT230: UC20
# RUT240: EC25

# Metodo 3: presenza ubus gsm
ubus list | grep gsm
# RUT230: (vuoto)
# RUT240: gsm.modem0

# Metodo 4: daemon attivo
ps | grep -E "gsmd|mobifd"
# RUT230: gsmd
# RUT240: mobifd
```
