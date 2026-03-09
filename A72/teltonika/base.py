"""
teltonika/base.py — Abstract base class e strutture dati comuni

Definisce:
- SMSMessage: dataclass standardizzata per messaggi SMS
- LinkBudget: conversione CSQ → dBm e qualità testuale (da tabella tecnica documento)
- TeltonikaRouter: ABC con interfaccia standard send_sms / read_sms / get_signal_quality
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional


# ============================================================================
# STRUTTURE DATI
# ============================================================================

@dataclass
class SMSMessage:
    """Rappresentazione standardizzata di un messaggio SMS.

    Usata da tutte le implementazioni (Legacy, Modern, LowLevel, Webhook)
    per garantire un'interfaccia uniforme al chiamante.
    """
    index: int          # Indice / ID nel buffer del modem
    sender: str         # Numero mittente (formato E.164 o raw)
    text: str           # Corpo del messaggio (decodificato)
    timestamp: str      # Data/ora ricezione (stringa ISO o raw)
    status: str = "REC UNREAD"  # Stato: REC UNREAD | REC READ | STO UNSENT | STO SENT

    def __str__(self) -> str:
        short = self.text[:60].replace("\n", " ")
        return f"[{self.index}] {self.sender} @ {self.timestamp}: {short}"


# ============================================================================
# LINK BUDGET — CSQ → dBm e qualità
# ============================================================================

class LinkBudget:
    """Conversione CSQ (AT+CSQ) in dBm e qualità testuale.

    Fonte: tabella tecnica documento INFO_MODEM_TELTONIKA_230_240_241.
    Formula: dBm = -113 + (CSQ * 2)

    Scala qualità:
        CSQ  0      → -113 dBm  → Marginale / Nessuna connessione
        CSQ  1      → -111 dBm  → Scarsa
        CSQ  2-9    → -109..-95  → Scarsa
        CSQ 10-15   → -93..-83  → Sufficiente per SMS e dati lenti
        CSQ 16-19   → -81..-75  → Buona
        CSQ 20-30   → -73..-53  → Ottima
        CSQ 31      → -51 dBm   → Eccellente
        CSQ 99      → N/D       → Segnale non rilevabile
    """

    @staticmethod
    def csq_to_dbm(csq: int) -> Optional[int]:
        """Converte valore CSQ (0-31, 99) in dBm.

        Restituisce None se il segnale non è rilevabile (CSQ=99).
        """
        if csq == 99:
            return None
        if csq < 0 or csq > 31:
            raise ValueError(f"CSQ fuori range: {csq}. Valori validi: 0-31, 99")
        return -113 + (csq * 2)

    @staticmethod
    def csq_to_quality(csq: int) -> str:
        """Restituisce la descrizione testuale della qualità del segnale."""
        if csq == 99:
            return "Nessun segnale"
        if csq == 0:
            return "Marginale / Nessuna connessione"
        if csq <= 1:
            return "Scarsa"
        if csq <= 9:
            return "Scarsa"
        if csq <= 15:
            return "Sufficiente"
        if csq <= 19:
            return "Buona"
        if csq <= 30:
            return "Ottima"
        return "Eccellente"

    @classmethod
    def analyze(cls, csq: int) -> dict:
        """Analisi completa: CSQ + dBm + qualità testuale.

        Esempio:
            >>> LinkBudget.analyze(20)
            {'csq': 20, 'dbm': -73, 'quality': 'Ottima', 'signal_ok': True}
        """
        dbm = cls.csq_to_dbm(csq)
        quality = cls.csq_to_quality(csq)
        signal_ok = csq not in (0, 1, 99)
        return {
            "csq": csq,
            "dbm": dbm,
            "quality": quality,
            "signal_ok": signal_ok,
        }

    @classmethod
    def from_dbm(cls, dbm: int) -> dict:
        """Analisi inversa: dBm → CSQ approssimativo + qualità.

        Utile per valori RSRP/RSRQ da comandi estesi (AT+QCSQ).
        """
        if dbm <= -113:
            csq = 0
        elif dbm >= -51:
            csq = 31
        else:
            csq = (dbm + 113) // 2
        return cls.analyze(csq)


# ============================================================================
# ABSTRACT BASE CLASS
# ============================================================================

class TeltonikaRouter(ABC):
    """Interfaccia astratta per tutti i router Teltonika (RUT230, RUT240, RUT241).

    Le sottoclassi implementano i tre metodi obbligatori in base al
    metodo di comunicazione disponibile:

        TeltonikaLegacy   — RUT230/RUT240 fw<7.0, HTTP CGI GET/POST
        TeltonikaModern   — RUT241/RUT240 fw≥7.0, Web API REST + JWT/Basic
        TeltonikaLowLevel — Universale via SSH + gsmctl (tutti i modelli)

    Uso consigliato via context manager:

        with RouterFactory.create("legacy", host="192.168.1.1", ...) as router:
            router.send_sms("+393471234567", "Allerta sensore")
            for msg in router.read_sms():
                print(msg)
    """

    # ---- Metodi obbligatori ------------------------------------------------

    @abstractmethod
    def send_sms(self, phone: str, text: str) -> None:
        """Invia un SMS al numero indicato.

        Args:
            phone: Numero destinatario in formato E.164 (es. +393471234567)
                   o formato locale. La normalizzazione è responsabilità
                   dell'implementazione.
            text:  Testo del messaggio (max 160 caratteri GSM-7).

        Raises:
            RuntimeError: Se l'invio fallisce.
        """

    @abstractmethod
    def read_sms(self) -> List[SMSMessage]:
        """Legge tutti gli SMS in memoria (inbox).

        Returns:
            Lista di SMSMessage ordinati per indice crescente.
        """

    @abstractmethod
    def get_signal_quality(self) -> dict:
        """Legge la qualità del segnale cellulare.

        Returns:
            Dict con almeno le chiavi: csq, dbm, quality, signal_ok
            (come prodotto da LinkBudget.analyze).
        """

    # ---- Metodi opzionali --------------------------------------------------

    def delete_sms(self, index: int) -> None:
        """Cancella un SMS dal buffer del modem.

        Non tutte le implementazioni supportano questa operazione.
        Raises:
            NotImplementedError se non supportato.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} non supporta delete_sms"
        )

    def get_sms_memory_status(self) -> dict:
        """Legge lo stato della memoria SMS (usata/massima).

        Returns:
            Dict con chiavi: used, total (o None se non disponibile)
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} non supporta get_sms_memory_status"
        )

    def close(self) -> None:
        """Chiudi connessioni aperte. Sovrascrivere se necessario."""

    # ---- Context manager ---------------------------------------------------

    def __enter__(self) -> "TeltonikaRouter":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    # ---- Utility -----------------------------------------------------------

    @staticmethod
    def _normalize_phone_e164(phone: str, default_country: str = "39") -> str:
        """Normalizza numero in formato E.164 con prefisso + .

        Gestisce formati:
            +393471234567   → +393471234567   (già corretto)
            0039347123456   → +393471234567
            3471234567      → +393471234567   (aggiunge country code)
            3471234567      → +393471234567
        """
        import re
        raw = str(phone or "").strip()
        digits = re.sub(r"\D", "", raw)
        if not digits:
            return ""
        if raw.startswith("+"):
            return f"+{digits}"
        if digits.startswith("00"):
            return f"+{digits[2:]}"
        # Numero senza prefisso internazionale
        cc = re.sub(r"\D", "", str(default_country))
        if digits.startswith(cc) and len(digits) > len(cc) + 6:
            return f"+{digits}"
        return f"+{cc}{digits}"

    @staticmethod
    def _normalize_phone_double_zero(phone: str, default_country: str = "39") -> str:
        """Normalizza numero in formato 00-prefixed (richiesto da CGI legacy).

        Teltonika legacy richiede 0039... anziché +39...
        """
        e164 = TeltonikaRouter._normalize_phone_e164(phone, default_country)
        if not e164:
            return ""
        # +393471234567 → 00393471234567
        return "00" + e164.lstrip("+")
