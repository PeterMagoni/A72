# Progetto Integrazione Teltonika RUT241 — Configurazione 3

**Versione:** 1.0 — 6 Marzo 2026
**Progetto:** A72 — Sistema Teledistacco RIGEDI
**Autore:** CORNASRL

---

## 1. Executive Summary

Il Teltonika RUT241 e il successore diretto del RUT240 (config 1), con firmware RutOS 7.x (serie RUT2M_R_00.07.xx). Condivide la stessa architettura software del RUT240 (`mobifd`, `gsm.modem0` via ubus, Modbus TCP) ma introduce miglioramenti significativi: supporto eSIM, REST API ufficiale per SMS, e hardware aggiornato. Il RUT241 rappresenta la scelta ideale per i nuovi deploy del sistema teledistacco.

**Punti chiave:**
- La REST API ufficiale (`/api/messages/actions/send`) e il canale raccomandato per l'invio SMS — piu affidabile del CGI bridge e dei workaround usati finora
- L'SMS Forwarding to HTTP (ricezione) funziona identicamente al RUT240
- Il codice del responder non richiede modifiche strutturali: basta aggiungere una nuova `send_strategy: "api"` nella classe TeltonikaApi
- Il CGI bridge via ubus resta disponibile come fallback

---

## 2. Matrice Comparativa — Tre Configurazioni

| Parametro | Config 1: RUT240 | Config 2: RUT230 | Config 3: RUT241 |
|---|---|---|---|
| **Modello** | Teltonika RUT240 | Teltonika RUT230 | Teltonika RUT241 |
| **Firmware** | RUT2_R_00.07.06.19 | RUT2XX_R_00.01.10 | RUT2M_R_00.07.21 |
| **Famiglia firmware** | RutOS 7.x | Legacy 1.x | RutOS 7.x |
| **Modem** | Quectel EC25-EC | Quectel UC20 | Quectel EG06-E (o sim.) |
| **Tecnologia** | 4G LTE | 3G HSPA+ | 4G LTE Cat 4 |
| **eSIM** | No | No | Si (fino a 7 profili) |
| **Daemon modem** | mobifd | gsmd (legacy) | mobifd |
| **ubus gsm.modem0** | Si | No | Si |
| **gsmctl -S -s** | ROTTO (bug parser) | Funziona | Funziona (ma instabile) |
| **REST API** | No | No | Si (`/api/`) |
| **POST/GET SMS Gateway** | Si (fw < 7.14) | Si | Rimosso da fw 7.14 |
| **Modbus TCP reg 396-486** | Si (dipende da gsmctl) | Non testato | Si |
| **I/O Digitali** | No (solo via GPIO esterno) | No | Si (4PIN: 1 DI + 1 DO) |
| **Stato progetto** | In produzione (Pi 207) | In produzione (Pi 209) | Da integrare |

---

## 3. Architettura SMS del RUT241

### 3.1 Ricezione SMS (inbound) — Identica al RUT240

Il meccanismo e lo stesso: SMS Gateway con forwarding HTTP POST.

```
[Telefono] --SMS--> [Rete GSM] --> [RUT241 modem]
                                        |
                                   SMS Gateway (WebUI config)
                                   Services > Mobile Utilities > SMS Gateway
                                        |
                                   HTTP POST ---------> [Raspberry Pi :5000]
                                   number=+39...        Flask /sms/webhook
                                   text=DISTACCO...
```

Configurazione via SSH (uci):
```bash
uci set sms_gateway.@fwd_to_http[0].enabled='1'
uci set sms_gateway.@fwd_to_http[0].url='http://IP_PI:5000/sms/webhook'
uci set sms_gateway.@fwd_to_http[0].method='post'
uci set sms_gateway.@fwd_to_http[0].message_name='text'
uci set sms_gateway.@fwd_to_http[0].number_name='number'
uci commit sms_gateway
```

### 3.2 Invio SMS (outbound reply) — NOVITA: REST API ufficiale

Il RUT241 con firmware 7.x supporta una REST API completa con autenticazione Bearer token. Questa e la soluzione raccomandata per i nuovi deploy.

**Flusso API:**

```
STEP 1: Login
  POST https://IP_ROUTER/api/login
  Body: {"username": "admin", "password": "PASSWORD"}
  Response: {"success": true, "data": {"token": "abc123...", "expires": 299}}

STEP 2: Ottenere modem ID (una tantum)
  SSH: cat /etc/board.json | jsonfilter -e '@.modems[0].id'
  Tipicamente: "1-1" (modem primario)

STEP 3: Invio SMS
  POST https://IP_ROUTER/api/messages/actions/send
  Headers:
    Content-Type: application/json
    Authorization: Bearer abc123...
  Body: {"data": {"number": "+393427922612", "message": "testo SMS", "modem": "1-1"}}
  Response: {"success": true, "data": {"sms_used": 1}}
```

**Vantaggi rispetto al CGI bridge:**
- Autenticazione nativa (nessun accesso anonimo alla LAN)
- Risposta JSON strutturata con conferma invio
- API documentata ufficialmente da Teltonika
- Nessuno script custom da installare sul router
- Sopravvive agli aggiornamenti firmware

### 3.3 Metodi di invio SMS — Ordine di priorita

| Priorita | Metodo | Path | Note |
|---|---|---|---|
| 1 (raccomandato) | REST API | POST /api/messages/actions/send | Token auth, nativo, documentato |
| 2 (fallback) | CGI bridge + ubus | POST /cgi-bin/sms_send | Come RUT240, richiede deploy script |
| 3 (backup) | ubus diretto (SSH) | ubus call gsm.modem0 send_sms | Solo da SSH locale |
| 4 (sconsigliato) | gsmctl | gsmctl -S -s "num testo" | Instabile, puo entrare in timeout loop |
| 5 (limitato) | Modbus TCP | write_registers 396-486 | Dipende da gsmctl come backend |

### 3.4 Funzionalita I/O digitali integrati

Il RUT241 ha I/O digitali nativi (connettore 4-pin) controllabili via ubus e REST API:

```bash
# Stato input digitale
ubus call ioman.gpio.din1 status
# {"value": "0", "direction": "in", "bi_dir": false}

# Stato output digitale
ubus call ioman.gpio.dout1 status
# {"value": "0", "direction": "out"}

# Impostare output
ubus call ioman.gpio.dout1 update '{"value": "1"}'
```

---

## 4. Modifiche Software — Nuova classe TeltonikaRestApi

Aggiungere al file `teledistacco_sms_responder.py`:

```python
class TeltonikaRestApi:
    """
    Invio SMS tramite REST API ufficiale Teltonika (fw 7.x).
    Endpoint: POST /api/messages/actions/send
    Auth: Bearer token da POST /api/login
    """

    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        modem_id: str = "1-1",
        timeout: float = 10.0,
        send_timeout: float = 30.0,
        default_country_code: str = "39",
    ):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.modem_id = modem_id
        self.timeout = timeout
        self.send_timeout = send_timeout
        self.default_country_code = default_country_code
        self.session = requests.Session()
        self.session.verify = False  # certificato self-signed
        self._token = None
        self._token_expires = 0.0

    def _login(self) -> str:
        now = time.time()
        if self._token and now < self._token_expires:
            return self._token
        url = f"{self.base_url}/api/login"
        response = self.session.post(
            url,
            json={"username": self.username, "password": self.password},
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json()
        if not data.get("success"):
            raise RuntimeError(f"Login REST API fallito: {data}")
        token = data["data"]["token"]
        expires = int(data["data"].get("expires", 290))
        self._token = token
        self._token_expires = now + expires - 30
        return token

    @staticmethod
    def _normalize_e164(phone: str, default_country: str = "39") -> str:
        raw = str(phone or "").strip()
        digits = re.sub(r"\D", "", raw)
        if not digits:
            return ""
        if raw.startswith("+"):
            return f"+{digits}"
        if digits.startswith("00"):
            return f"+{digits[2:]}"
        if digits.startswith(default_country) and len(digits) > len(default_country) + 6:
            return f"+{digits}"
        return f"+{default_country}{digits}"

    def send_sms(self, phone: str, text: str) -> None:
        normalized = self._normalize_e164(phone, self.default_country_code)
        if not normalized:
            raise ValueError(f"Numero non valido: {phone!r}")
        token = self._login()
        url = f"{self.base_url}/api/messages/actions/send"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        }
        payload = {
            "data": {
                "number": normalized,
                "message": text,
                "modem": self.modem_id,
            }
        }
        response = self.session.post(url, json=payload, headers=headers, timeout=self.send_timeout)
        response.raise_for_status()
        data = response.json()
        if not data.get("success"):
            errors = data.get("errors", [])
            raise RuntimeError(f"REST API SMS fallito: {errors}")
        sms_used = data.get("data", {}).get("sms_used", "?")
        print(f"REST API SMS inviato: {normalized} (sms_used={sms_used})")
```

### Configurazione YAML per RUT241 (Config 3)

```yaml
site:
  pod_code: "IT001EXXXXX"              # CAMBIARE: codice POD utenza
  plant_name: "Nome Cliente"           # CAMBIARE: nome cliente

modem_type: "teltonika"

system:
  modem_type: "teltonika"
  whitelist:
    - "+393427922612"                  # CAMBIARE: numeri autorizzati

security:
  allowed_numbers:
    - "+393427922612"

teltonika:
  send_strategy: "api"                 # REST API ufficiale (RACCOMANDATO per RUT241)
  url: "https://192.168.6.XXX"        # CAMBIARE: IP router (HTTPS per REST API)
  username: "admin"
  password: "PASSWORD"                 # CAMBIARE: password WebUI
  modem_id: "1-1"                      # ottenuto da: cat /etc/board.json | jsonfilter -e '@.modems[0].id'
  timeout_seconds: 10
  send_timeout_seconds: 30
  default_country_code: "39"
  # Fallback CGI
  send_path: "/cgi-bin/sms_send"
  send_method: "post"
  number_field: "number"
  text_field: "text"
  host: "192.168.6.XXX"
  port: 502
  device_id: 1

hardware:
  backend: "ionopi_gpio"
  ionopi_gpio:
    output_pin: 17
    input_pin: 16
    relay_active_high: true
    input_pull: "down"

sms:
  commands:
    distacco_pattern: "DISTACCO utenza {pod}"
    ripristino_pattern: "RIPRISTINO utenza {pod}"
    stato_pattern: "utenza {pod} stato Input - Output"
    reset_pattern: "RESET utenza {pod}"
  responses:
    distacco: "Utenza {pod} distaccata - Input={input} - Output={output}"
    ripristino: "Utenza {pod} ripristinata - Input={input} - Output={output}"
    stato: "Utenza {pod} stato - Input={input} - Output={output}"
    reset: "Utenza {pod} RESET OK - Input={input} - Output={output}"

runtime:
  webhook_host: "0.0.0.0"
  webhook_port: 5000
  webhook_path: "/sms/webhook"
  reply_delay_seconds: 10
  duplicate_window_seconds: 30
  state_read_delay_seconds: 2
  audit_jsonl: "teledistacco_audit.jsonl"
  audit_csv: "teledistacco_audit.csv"
```

---

## 5. Problemi Noti e Workaround

### gsmctl instabile su RUT241

Da report community Teltonika (fw 07.19.4), `gsmctl` puo entrare in loop di timeout dopo alcuni invii e restare bloccato fino a reboot del router. Non usare per invio SMS in produzione.

### POST/GET SMS Gateway rimosso da fw 7.14

Il vecchio endpoint POST/GET e stato rimosso. La REST API `/api/messages/actions/send` e il sostituto ufficiale.

### Token REST API scade dopo 5 minuti

Il token ha `expires: 299` secondi. Implementare refresh automatico prima della scadenza. Se un invio fallisce con 401, rinnovare il token e riprovare.

### HTTPS con certificato self-signed

La REST API usa HTTPS con certificato self-signed. Disabilitare verifica SSL in Python (`session.verify = False`).

---

## 6. Comandi Diagnostici Rapidi RUT241

```bash
ssh root@192.168.6.XXX

# Sistema
cat /etc/version                    # firmware (atteso: RUT2M_R_00.07.xx)
gsmctl -m                           # modello modem
gsmctl -q                           # segnale dBm
gsmctl -z                           # stato SIM

# ubus
ubus list | grep gsm                # deve mostrare gsm.modem0
ubus call gsm.modem0 info           # info modem
cat /etc/board.json | jsonfilter -e '@.modems[0].id'  # modem ID

# SMS
gsmctl -S -t                        # memoria SMS
gsmctl -S -l all                    # lista SMS

# REST API test
curl -sk -X POST https://localhost/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"PASSWORD"}'

# I/O digitali
ubus call ioman.gpio.din1 status    # input digitale
ubus call ioman.gpio.dout1 status   # output digitale
```

---

## 7. Timeline Implementazione

| Giorno | Attivita | Durata |
|---|---|---|
| Lunedi (arrivo) | Unboxing, SIM, config IP/SSH, verifica connessione | 30 min |
| Lunedi | Test REST API (login + invio SMS da PC) | 15 min |
| Lunedi | Config SMS Gateway forward verso Pi | 10 min |
| Lunedi | Aggiornare responder con TeltonikaRestApi | 45 min |
| Lunedi | Deploy e test end-to-end | 20 min |
| Martedi | CGI bridge fallback, aggiornamento MCP SSH, docs | 60 min |

**Tempo totale stimato: 3-4 ore**

---

## 8. Architettura Config 3

```
  [Telefono] --SMS--> [RUT241 modem] --HTTP POST--> [Pi Flask :5000]
                          |                              |
                          |                        handle_message()
                          |                        GPIO 17/16 (Iono Pi)
                          |                              |
                          | <--REST API POST--------  TeltonikaRestApi
                          |   /api/messages/            Bearer token
                          |   actions/send              {"data":{...}}
                          |                              |
                      [Modem -> GSM]              [Audit CSV+JSONL]
                          |
                    SMS di risposta
                          |
                    [Telefono operatore]
```
