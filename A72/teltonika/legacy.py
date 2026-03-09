"""
teltonika/legacy.py — Implementazione Legacy per RUT230 / RUT240 (firmware < 7.0)

Usa il gateway SMS HTTP tramite endpoint /cgi-bin/sms_* con autenticazione
semplice (username/password in query string).

HARDWARE:
  - RUT230: Qualcomm Atheros Hornet 400 MHz, 64 MB RAM, 3G HSPA+
  - RUT240: Qualcomm Atheros Hornet 400 MHz, 64 MB RAM, 4G LTE Cat 4 (EOL 2028)

FIRMWARE: RutOS < 7.0 (inclusa versione finale RUT230: RUT2_R_00.07.03.4)

NOTE:
  - Numero destinatario in formato 0039... (doppio zero, NON +39...)
  - Timeout aumentati per compensare CPU Atheros 400 MHz
  - In RutOS 7.14 questi endpoint sono stati rimossi su RUT240/RUT241

Endpoints:
  GET /cgi-bin/sms_list    → lista SMS (username, password)
  GET /cgi-bin/sms_read    → leggi singolo (username, password, number=indice)
  GET /cgi-bin/sms_send    → invia SMS (username, password, number, text)
  GET /cgi-bin/sms_total   → statistiche memoria (username, password)
  GET /cgi-bin/sms_delete  → cancella (username, password, number=indice)
"""

from __future__ import annotations

import re
import time
from typing import List, Optional
from urllib.parse import quote

try:
    import requests
except ImportError:
    requests = None  # type: ignore

from .base import LinkBudget, SMSMessage, TeltonikaRouter


class TeltonikaLegacy(TeltonikaRouter):
    """Gateway SMS HTTP Legacy per RUT230 / RUT240 con firmware < 7.0.

    Esempio:
        router = TeltonikaLegacy(
            host="192.168.1.1",
            username="user",        # credenziali SMS Gateway (non admin!)
            password="pass",
        )
        router.send_sms("+393471234567", "Test dal Raspberry Pi")
        for msg in router.read_sms():
            print(msg)
            router.delete_sms(msg.index)
    """

    # Timeout aumentati per processore Atheros 400 MHz
    DEFAULT_TIMEOUT = 15.0      # Lettura lista SMS (operazione lenta)
    SEND_TIMEOUT = 30.0         # Invio SMS (può richiedere fino a 30s)
    SIGNAL_TIMEOUT = 8.0        # Lettura segnale (operazione veloce)

    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        timeout: float = DEFAULT_TIMEOUT,
        send_timeout: Optional[float] = None,
        default_country: str = "39",
        scheme: str = "http",
    ):
        """
        Args:
            host:            IP o hostname del router (es. "192.168.1.1")
            username:        Username SMS Gateway (configurato in Services → SMS Gateway)
            password:        Password SMS Gateway
            timeout:         Timeout generico per richieste HTTP (default: 15s per Atheros)
            send_timeout:    Timeout specifico per invio SMS (default: 30s)
            default_country: Prefisso paese di default per normalizzazione (default: "39" = Italia)
            scheme:          "http" o "https" (default: "http" — legacy non usa TLS)
        """
        if requests is None:
            raise ImportError("requests non installato. Installa: pip3 install requests")

        self.host = host.rstrip("/")
        self.username = username
        self.password = password
        self.timeout = timeout
        self.send_timeout = send_timeout if send_timeout is not None else self.SEND_TIMEOUT
        self.default_country = default_country
        self.base_url = f"{scheme}://{self.host}"
        self._session = requests.Session()

    def close(self) -> None:
        self._session.close()

    # ---- Autenticazione ---------------------------------------------------

    def _auth_params(self) -> dict:
        """Parametri autenticazione CGI (username/password in query string)."""
        return {"username": self.username, "password": self.password}

    def _get(self, path: str, extra_params: Optional[dict] = None, timeout: Optional[float] = None) -> str:
        """Esegui GET su endpoint CGI e restituisci il corpo come stringa."""
        params = self._auth_params()
        if extra_params:
            params.update(extra_params)
        url = f"{self.base_url}{path}"
        resp = self._session.get(
            url,
            params=params,
            timeout=timeout or self.timeout,
        )
        resp.raise_for_status()
        return resp.text.strip()

    # ---- Normalizzazione numero -------------------------------------------

    def _to_cgi_number(self, phone: str) -> str:
        """Converte in formato 0039... richiesto dall'API CGI Teltonika legacy."""
        return self._normalize_phone_double_zero(phone, self.default_country)

    # ---- send_sms ----------------------------------------------------------

    def send_sms(self, phone: str, text: str) -> None:
        """Invia SMS tramite GET /cgi-bin/sms_send.

        Il numero viene convertito nel formato 0039... (requisito CGI Teltonika).
        Il testo viene URL-encoded automaticamente da requests.

        Args:
            phone: Numero destinatario (qualsiasi formato, viene normalizzato)
            text:  Testo del messaggio

        Raises:
            ValueError:   Numero telefono non valido
            RuntimeError: Errore di invio dal router
            requests.HTTPError: Errore HTTP
        """
        cgi_number = self._to_cgi_number(phone)
        if not cgi_number:
            raise ValueError(f"Numero telefono non valido: {phone!r}")

        raw = self._get(
            "/cgi-bin/sms_send",
            extra_params={"number": cgi_number, "text": text},
            timeout=self.send_timeout,
        )

        # Il router risponde con "OK" o un messaggio di errore
        if raw.upper() not in ("OK", "1", "TRUE"):
            if raw:
                raise RuntimeError(f"Invio SMS fallito. Risposta router: {raw!r}")

    # ---- read_sms ----------------------------------------------------------

    def read_sms(self) -> List[SMSMessage]:
        """Legge lista SMS tramite GET /cgi-bin/sms_list.

        Il router restituisce una risposta testuale nel formato:
            Index,Status,Sender,Timestamp,Text
        oppure una struttura delimitata da virgole/tabulazioni.

        Returns:
            Lista SMSMessage
        """
        raw = self._get("/cgi-bin/sms_list")
        return self._parse_sms_list(raw)

    def read_sms_single(self, index: int) -> Optional[SMSMessage]:
        """Legge un singolo SMS tramite GET /cgi-bin/sms_read?number=<index>.

        Args:
            index: Indice SMS nel buffer del modem

        Returns:
            SMSMessage oppure None se non trovato
        """
        raw = self._get("/cgi-bin/sms_read", extra_params={"number": str(index)})
        return self._parse_single_sms(index, raw)

    # ---- delete_sms --------------------------------------------------------

    def delete_sms(self, index: int) -> None:
        """Cancella SMS tramite GET /cgi-bin/sms_delete?number=<index>.

        Raccomandato: cancellare il messaggio subito dopo averlo processato
        per prevenire il riempimento della memoria del modem.
        """
        self._get("/cgi-bin/sms_delete", extra_params={"number": str(index)})

    # ---- get_signal_quality ------------------------------------------------

    def get_signal_quality(self) -> dict:
        """Legge la qualità del segnale.

        Tenta di leggere da /cgi-bin/gsm_signal. Se non disponibile,
        restituisce un dict con csq=99 (non disponibile).

        Returns:
            Dict: {'csq': int, 'dbm': int|None, 'quality': str, 'signal_ok': bool}
        """
        try:
            raw = self._get("/cgi-bin/gsm_signal", timeout=self.SIGNAL_TIMEOUT)
            csq = self._parse_csq(raw)
            return LinkBudget.analyze(csq)
        except Exception:
            # Endpoint non disponibile su alcuni firmware legacy
            return {"csq": 99, "dbm": None, "quality": "Non disponibile", "signal_ok": False}

    # ---- get_sms_memory_status --------------------------------------------

    def get_sms_memory_status(self) -> dict:
        """Legge statistiche memoria SMS tramite GET /cgi-bin/sms_total.

        Returns:
            Dict: {'used': int, 'total': int}
        """
        raw = self._get("/cgi-bin/sms_total")
        return self._parse_memory_status(raw)

    # ---- Parser privati ---------------------------------------------------

    def _parse_sms_list(self, raw: str) -> List[SMSMessage]:
        """Parsa la risposta di /cgi-bin/sms_list.

        Il formato esatto varia tra firmware. Gestisce:
        - Linee CSV: index,status,sender,timestamp,text
        - Risposta vuota → lista vuota
        """
        messages: List[SMSMessage] = []
        if not raw or raw.upper() in ("OK", "EMPTY", "0"):
            return messages

        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            msg = self._parse_csv_line(line)
            if msg:
                messages.append(msg)

        return messages

    def _parse_csv_line(self, line: str) -> Optional[SMSMessage]:
        """Parsa una linea CSV dal response del CGI."""
        try:
            parts = [p.strip() for p in line.split(",", 4)]
            if len(parts) < 5:
                return None
            index = int(parts[0])
            status = parts[1]
            sender = parts[2]
            timestamp = parts[3]
            text = parts[4]
            return SMSMessage(index=index, sender=sender, text=text,
                              timestamp=timestamp, status=status)
        except (ValueError, IndexError):
            return None

    def _parse_single_sms(self, index: int, raw: str) -> Optional[SMSMessage]:
        """Parsa la risposta di /cgi-bin/sms_read."""
        if not raw or raw.upper() == "ERROR":
            return None
        # Formato atteso: "Status,Sender,Timestamp,Text"
        parts = [p.strip() for p in raw.split(",", 3)]
        if len(parts) < 4:
            return SMSMessage(index=index, sender="", text=raw,
                              timestamp="", status="REC READ")
        return SMSMessage(
            index=index,
            status=parts[0],
            sender=parts[1],
            timestamp=parts[2],
            text=parts[3],
        )

    @staticmethod
    def _parse_csq(raw: str) -> int:
        """Estrae valore CSQ dalla risposta del router."""
        m = re.search(r"\b(\d{1,2})\b", raw)
        if m:
            csq = int(m.group(1))
            if 0 <= csq <= 31 or csq == 99:
                return csq
        return 99

    @staticmethod
    def _parse_memory_status(raw: str) -> dict:
        """Parsa risposta /cgi-bin/sms_total. Formato: 'used/total'."""
        m = re.search(r"(\d+)\s*/\s*(\d+)", raw)
        if m:
            return {"used": int(m.group(1)), "total": int(m.group(2))}
        # Risposta non parsabile
        return {"used": None, "total": None, "raw": raw}
