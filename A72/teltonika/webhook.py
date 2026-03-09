"""
teltonika/webhook.py — Ricevitore SMS Webhook (Push Mode)

Invece del polling ciclico, il router Teltonika può essere configurato
per "spingere" (push) gli SMS in arrivo verso un server HTTP sul Raspberry Pi.

CONFIGURAZIONE ROUTER (WebUI):
  Services → Mobile Utilities → SMS Gateway → SMS Forwarding
    Enabled: ON
    Destination URL: http://192.168.X.X:5000/sms/receive
    Method: POST
    Encode message text to Base64: ON  (per UTF-8/emoji)
    Variable mapping:
      sender  → sender
      message → text
      (opzionale) date → date

VANTAGGI vs polling:
  - Zero carico di polling sul Raspberry Pi
  - Latenza quasi nulla (il router notifica subito)
  - Risparmio energetico (processo in attesa evento rete)

DIPENDENZE:
  pip3 install flask

UTILIZZO:

    from teltonika.webhook import TeltonikaWebhookReceiver, SMSMessage

    def handle_sms(msg: SMSMessage) -> None:
        print(f"SMS da {msg.sender}: {msg.text}")

    receiver = TeltonikaWebhookReceiver(
        host="0.0.0.0",
        port=5000,
        path="/sms/receive",
        on_sms=handle_sms,
    )
    receiver.start()   # bloccante — usa start(threaded=True) per non bloccare
"""

from __future__ import annotations

import base64
import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, List, Optional

try:
    from flask import Flask, Response, request as flask_request, jsonify
    _FLASK_AVAILABLE = True
except ImportError:
    _FLASK_AVAILABLE = False

from .base import SMSMessage

logger = logging.getLogger(__name__)


# ============================================================================
# RECEIVER
# ============================================================================

class TeltonikaWebhookReceiver:
    """Server Flask che riceve SMS inoltrati dal router Teltonika.

    Il router invia una POST HTTP ogni volta che arriva un SMS.
    Supporta decodifica Base64 per messaggi con caratteri non ASCII.

    Esempio standalone:
        receiver = TeltonikaWebhookReceiver(
            port=5000,
            on_sms=lambda msg: print(f"Ricevuto: {msg}"),
        )
        receiver.start()

    Esempio non bloccante (in background):
        receiver.start(threaded=True)
        # Il tuo codice principale continua...
        receiver.stop()
    """

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 5000,
        path: str = "/sms/receive",
        on_sms: Optional[Callable[[SMSMessage], None]] = None,
        sender_field: str = "sender",
        text_field: str = "text",
        date_field: str = "date",
        base64_decode: bool = True,
        token: str = "",
        token_header: str = "X-Webhook-Token",
    ):
        """
        Args:
            host:          IP di ascolto (default "0.0.0.0" = tutte le interfacce)
            port:          Porta HTTP (default 5000)
            path:          URL path dell'endpoint (default "/sms/receive")
            on_sms:        Callback chiamato per ogni SMS ricevuto
            sender_field:  Nome del campo nel payload per il mittente
            text_field:    Nome del campo nel payload per il testo
            date_field:    Nome del campo nel payload per la data
            base64_decode: Se True, tenta la decodifica Base64 del testo
            token:         Token opzionale per autenticazione webhook
            token_header:  Header HTTP in cui verificare il token
        """
        if not _FLASK_AVAILABLE:
            raise ImportError(
                "flask non installato. Installa: pip3 install flask"
            )

        self.host = host
        self.port = port
        self.path = path
        self.on_sms = on_sms
        self.sender_field = sender_field
        self.text_field = text_field
        self.date_field = date_field
        self.base64_decode = base64_decode
        self.token = token
        self.token_header = token_header

        self._received: List[SMSMessage] = []
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._flask_server = None

        self._app = self._build_app()

    # ---- Costruzione Flask app --------------------------------------------

    def _build_app(self) -> "Flask":
        app = Flask(__name__)
        app.logger.setLevel(logging.WARNING)  # Silenzia log Flask interni

        path = self.path  # Cattura per closure

        @app.route(path, methods=["POST"])
        def sms_receive():
            # Verifica token opzionale
            if self.token:
                provided = flask_request.headers.get(self.token_header, "")
                if provided != self.token:
                    logger.warning("Webhook: token non valido")
                    return jsonify({"error": "unauthorized"}), 401

            # Leggi payload (form o JSON)
            if flask_request.is_json:
                payload = flask_request.get_json(silent=True) or {}
            else:
                payload = flask_request.form.to_dict()

            msg = self._parse_payload(payload)
            if msg:
                with self._lock:
                    self._received.append(msg)
                logger.info(f"SMS ricevuto da {msg.sender}: {msg.text[:50]}")
                if self.on_sms:
                    try:
                        self.on_sms(msg)
                    except Exception as e:
                        logger.error(f"Errore callback on_sms: {e}")

            return jsonify({"ok": True}), 200

        @app.route("/health", methods=["GET"])
        def health():
            return jsonify({"status": "ok", "received": len(self._received)}), 200

        return app

    # ---- Parsing payload --------------------------------------------------

    def _parse_payload(self, payload: dict) -> Optional[SMSMessage]:
        """Parsa il payload webhook in SMSMessage.

        Gestisce:
        - Testo normale
        - Testo Base64-encoded (per UTF-8/emoji)
        - Campi personalizzati configurati nel costruttore
        """
        sender = str(payload.get(self.sender_field) or "")
        raw_text = str(payload.get(self.text_field) or "")
        date = str(payload.get(self.date_field) or datetime.now().isoformat())

        if not sender and not raw_text:
            logger.debug("Payload vuoto o campi mancanti: %s", payload)
            return None

        text = self._decode_text(raw_text)

        return SMSMessage(
            index=0,  # I webhook non hanno indice buffer
            sender=sender,
            text=text,
            timestamp=date,
            status="REC UNREAD",
        )

    def _decode_text(self, raw: str) -> str:
        """Decodifica testo, gestendo opzionalmente Base64."""
        if not self.base64_decode:
            return raw

        # Prova decodifica Base64 (abilitata nel router: "Encode message text to Base64")
        try:
            # Base64 valido ha lunghezza multipla di 4 e caratteri specifici
            stripped = raw.strip()
            if len(stripped) % 4 == 0 and all(
                c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/="
                for c in stripped
            ):
                decoded = base64.b64decode(stripped).decode("utf-8", errors="replace")
                # Verifica che il risultato sia testo leggibile
                if decoded and decoded.isprintable() or "\n" in decoded:
                    return decoded
        except Exception:
            pass

        return raw

    # ---- Avvio e stop ----------------------------------------------------

    def start(self, threaded: bool = False, debug: bool = False) -> None:
        """Avvia il server Flask.

        Args:
            threaded: Se True, avvia in un thread separato (non bloccante)
            debug:    Abilita debug Flask (non usare in produzione)
        """
        if threaded:
            self._thread = threading.Thread(
                target=self._run_flask,
                kwargs={"debug": debug},
                daemon=True,
                name="TeltonikaWebhook",
            )
            self._thread.start()
            logger.info(f"Webhook avviato su {self.host}:{self.port}{self.path} (background)")
        else:
            logger.info(f"Webhook avviato su {self.host}:{self.port}{self.path}")
            self._run_flask(debug=debug)

    def _run_flask(self, debug: bool = False) -> None:
        """Esegui Flask (blocca il thread corrente)."""
        # Disabilita log werkzeug interni (troppo verboso)
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        self._app.run(
            host=self.host,
            port=self.port,
            debug=debug,
            use_reloader=False,
        )

    def stop(self) -> None:
        """Ferma il server Flask (solo in modalità threaded via OS signal)."""
        # Flask non ha un'API clean di shutdown; il thread daemon si chiude
        # automaticamente con il processo principale.
        logger.info("Webhook: richiesta di stop (il thread si chiuderà con il processo)")

    # ---- Accesso ai messaggi ricevuti ------------------------------------

    def get_received(self, clear: bool = True) -> List[SMSMessage]:
        """Restituisce i messaggi ricevuti (e opzionalmente li svuota).

        Args:
            clear: Se True, svuota la coda interna dopo la lettura

        Returns:
            Lista SMSMessage ricevuti dall'ultimo clear
        """
        with self._lock:
            msgs = list(self._received)
            if clear:
                self._received.clear()
        return msgs

    @property
    def message_count(self) -> int:
        """Numero di messaggi in attesa nella coda interna."""
        with self._lock:
            return len(self._received)
