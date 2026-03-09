"""
teltonika/modern.py — Implementazione Modern per RUT241 / RUT240 (firmware >= 7.0)

Usa la Web API RESTful con autenticazione JWT (Bearer Token) o HTTP Basic (RutOS 7.19+).

HARDWARE:
  - RUT241: MediaTek MIPS 24KEc 580 MHz, 128 MB RAM, 4G LTE Cat 4 (Attivo)
  - RUT240: Qualcomm Atheros 400 MHz, 64 MB RAM (supporto al 2028, fw ≥ 7.0)

FIRMWARE:
  - RutOS 7.0+:  Web API REST introdotta
  - RutOS 7.14:  Rimozione definitiva endpoint CGI legacy su RUT240/RUT241
  - RutOS 7.15:  HTTPS forzato di default
  - RutOS 7.19+: Supporto HTTP Basic (alternativa a JWT per script leggeri)

AUTENTICAZIONE:
  Modalità "jwt"   (default): POST /api/login → Bearer token in ogni richiesta
  Modalità "basic" (RutOS 7.19+): HTTP Basic Auth in ogni richiesta (più semplice)

PAYLOAD SMS (standard REST):
  POST /api/sms/send
  {
    "data": {
      "number":  "00393471234567",
      "message": "Testo",
      "modem":   "1-1"       ← identificatore modem (recuperabile da /api/modems)
    }
  }
"""

from __future__ import annotations

import time
from typing import List, Optional

try:
    import requests
    from requests.auth import HTTPBasicAuth
except ImportError:
    requests = None  # type: ignore
    HTTPBasicAuth = None  # type: ignore

from .base import LinkBudget, SMSMessage, TeltonikaRouter


class TeltonikaModern(TeltonikaRouter):
    """Web API RESTful per RUT241 / RUT240 con firmware >= 7.0.

    Esempio con JWT (default):
        router = TeltonikaModern(
            host="192.168.1.1",
            username="admin",
            password="Admin123!",
        )
        router.send_sms("+393471234567", "Test")

    Esempio con HTTP Basic (RutOS 7.19+, più semplice):
        router = TeltonikaModern(
            host="192.168.1.1",
            username="admin",
            password="Admin123!",
            auth_mode="basic",
        )
    """

    # Endpoint Web API RutOS 7.x
    _EP_LOGIN    = "/api/login"
    _EP_SMS_SEND = "/api/sms/send"
    _EP_SMS_LIST = "/api/sms"
    _EP_MODEMS   = "/api/modems"
    _EP_SIGNAL   = "/api/signal"

    # Token JWT scade dopo ~3600s; richiede rinnovo
    _TOKEN_TTL = 3500  # secondi prima della scadenza per richiedere nuovo token

    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        auth_mode: str = "jwt",
        modem_id: str = "1-1",
        timeout: float = 15.0,
        send_timeout: float = 30.0,
        scheme: str = "https",
        verify_ssl: bool = False,
        default_country: str = "39",
    ):
        """
        Args:
            host:          IP o hostname del router
            username:      Username (solitamente "admin")
            password:      Password di login
            auth_mode:     "jwt" (default) | "basic" (RutOS 7.19+)
            modem_id:      Identificatore modem (default "1-1" per singola SIM)
                           Recuperabile da GET /api/modems
            timeout:       Timeout HTTP generico
            send_timeout:  Timeout invio SMS (operazione bloccante)
            scheme:        "https" (default, RutOS 7.15+) | "http"
            verify_ssl:    Verifica certificato SSL (False per self-signed)
            default_country: Prefisso paese default (default "39" = Italia)
        """
        if requests is None:
            raise ImportError("requests non installato. Installa: pip3 install requests")

        auth_mode = str(auth_mode or "jwt").lower().strip()
        if auth_mode not in ("jwt", "basic"):
            raise ValueError(f"auth_mode deve essere 'jwt' o 'basic', ricevuto: {auth_mode!r}")

        self.host = host.rstrip("/")
        self.username = username
        self.password = password
        self.auth_mode = auth_mode
        self.modem_id = modem_id
        self.timeout = timeout
        self.send_timeout = send_timeout
        self.verify_ssl = verify_ssl
        self.default_country = default_country
        self.base_url = f"{scheme}://{self.host}"

        self._session = requests.Session()
        self._token: Optional[str] = None
        self._token_ts: float = 0.0

    def close(self) -> None:
        self._session.close()
        self._token = None

    # ---- Autenticazione JWT -----------------------------------------------

    def _get_token(self) -> str:
        """Ottiene o rinnova il token JWT.

        Restituisce il token esistente se ancora valido, altrimenti
        esegue una nuova autenticazione via POST /api/login.
        """
        now = time.time()
        if self._token and (now - self._token_ts) < self._TOKEN_TTL:
            return self._token

        resp = self._session.post(
            f"{self.base_url}{self._EP_LOGIN}",
            json={"username": self.username, "password": self.password},
            timeout=self.timeout,
            verify=self.verify_ssl,
        )
        resp.raise_for_status()
        data = resp.json()

        # Struttura risposta: {"data": {"token": "..."}}
        token = None
        if isinstance(data, dict):
            nested = data.get("data") or {}
            token = nested.get("token") or data.get("token")

        if not token:
            raise RuntimeError(f"Token JWT non trovato nella risposta login: {data}")

        self._token = str(token)
        self._token_ts = now
        return self._token

    def _request_headers(self) -> dict:
        """Header HTTP con autenticazione JWT Bearer."""
        token = self._get_token()
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    def _request_auth(self) -> Optional[HTTPBasicAuth]:
        """Oggetto HTTPBasicAuth per modalità 'basic'."""
        return HTTPBasicAuth(self.username, self.password)

    def _post(self, path: str, payload: dict, timeout: Optional[float] = None) -> dict:
        """Esegui POST autenticato su endpoint API."""
        url = f"{self.base_url}{path}"
        kw = dict(
            json=payload,
            timeout=timeout or self.timeout,
            verify=self.verify_ssl,
        )
        if self.auth_mode == "basic":
            kw["auth"] = self._request_auth()
        else:
            kw["headers"] = self._request_headers()

        resp = self._session.post(url, **kw)
        resp.raise_for_status()
        return resp.json() if resp.content else {}

    def _get_api(self, path: str) -> dict:
        """Esegui GET autenticato su endpoint API."""
        url = f"{self.base_url}{path}"
        kw = dict(
            timeout=self.timeout,
            verify=self.verify_ssl,
        )
        if self.auth_mode == "basic":
            kw["auth"] = self._request_auth()
        else:
            kw["headers"] = self._request_headers()

        resp = self._session.get(url, **kw)
        resp.raise_for_status()
        return resp.json() if resp.content else {}

    # ---- Normalizzazione numero -------------------------------------------

    def _to_api_number(self, phone: str) -> str:
        """Normalizza numero per Web API (formato 0039...).

        La Web API RutOS 7.x accetta sia +39... sia 0039..., ma
        il documento indica che il formato preferito è 0039...
        """
        return self._normalize_phone_double_zero(phone, self.default_country)

    # ---- detect_modem_id --------------------------------------------------

    def detect_modem_id(self) -> str:
        """Recupera l'identificatore modem dinamicamente da /api/modems.

        Utile per router con configurazione SIM non standard.

        Returns:
            ID modem (es. "1-1" o "2-1")
        """
        try:
            data = self._get_api(self._EP_MODEMS)
            modems = data.get("data") or []
            if modems and isinstance(modems, list):
                first = modems[0]
                modem_id = first.get("id") or first.get("modem") or "1-1"
                return str(modem_id)
        except Exception:
            pass
        return self.modem_id

    # ---- send_sms ----------------------------------------------------------

    def send_sms(self, phone: str, text: str) -> None:
        """Invia SMS tramite POST /api/sms/send.

        Payload:
            {"data": {"number": "0039...", "message": "...", "modem": "1-1"}}

        Args:
            phone: Numero destinatario
            text:  Testo del messaggio

        Raises:
            ValueError:   Numero non valido
            RuntimeError: Errore API dal router
        """
        api_number = self._to_api_number(phone)
        if not api_number:
            raise ValueError(f"Numero telefono non valido: {phone!r}")

        payload = {
            "data": {
                "number": api_number,
                "message": text,
                "modem": self.modem_id,
            }
        }

        result = self._post(self._EP_SMS_SEND, payload, timeout=self.send_timeout)

        # Verifica risposta: {"data": {"success": true}} o {"error": ...}
        if isinstance(result, dict):
            error = result.get("error") or (result.get("data") or {}).get("error")
            if error:
                raise RuntimeError(f"Errore API invio SMS: {error}")

    # ---- read_sms ----------------------------------------------------------

    def read_sms(self) -> List[SMSMessage]:
        """Legge SMS in inbox tramite GET /api/sms.

        Returns:
            Lista SMSMessage
        """
        data = self._get_api(self._EP_SMS_LIST)
        return self._parse_sms_response(data)

    # ---- get_signal_quality ------------------------------------------------

    def get_signal_quality(self) -> dict:
        """Legge qualità segnale tramite GET /api/signal.

        Returns:
            Dict: {'csq': int, 'dbm': int|None, 'quality': str, 'signal_ok': bool,
                   'rsrp': float|None, 'rsrq': float|None}
        """
        try:
            data = self._get_api(self._EP_SIGNAL)
            return self._parse_signal(data)
        except Exception as e:
            return {"csq": 99, "dbm": None, "quality": "Non disponibile",
                    "signal_ok": False, "error": str(e)}

    # ---- Parser privati ---------------------------------------------------

    def _parse_sms_response(self, data: dict) -> List[SMSMessage]:
        """Parsa risposta GET /api/sms."""
        messages: List[SMSMessage] = []
        items = data.get("data") or []
        if not isinstance(items, list):
            return messages

        for item in items:
            if not isinstance(item, dict):
                continue
            try:
                msg = SMSMessage(
                    index=int(item.get("id") or item.get("index") or 0),
                    sender=str(item.get("sender") or item.get("from") or ""),
                    text=str(item.get("text") or item.get("message") or ""),
                    timestamp=str(item.get("date") or item.get("timestamp") or ""),
                    status=str(item.get("status") or "REC READ"),
                )
                messages.append(msg)
            except (TypeError, ValueError):
                continue

        return messages

    def _parse_signal(self, data: dict) -> dict:
        """Parsa risposta GET /api/signal."""
        signal_data = data.get("data") or data
        if not isinstance(signal_data, dict):
            return LinkBudget.analyze(99)

        # Prova a estrarre CSQ direttamente
        csq_raw = signal_data.get("rssi") or signal_data.get("csq") or signal_data.get("signal")
        csq = 99
        if csq_raw is not None:
            try:
                val = int(str(csq_raw).strip())
                if 0 <= val <= 31 or val == 99:
                    csq = val
                elif val < 0:
                    # Potrebbe essere direttamente in dBm
                    return {**LinkBudget.from_dbm(val),
                            "rsrp": signal_data.get("rsrp"),
                            "rsrq": signal_data.get("rsrq")}
            except (ValueError, TypeError):
                pass

        result = LinkBudget.analyze(csq)
        result["rsrp"] = signal_data.get("rsrp")
        result["rsrq"] = signal_data.get("rsrq")
        return result
