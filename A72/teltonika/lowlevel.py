"""
teltonika/lowlevel.py — Implementazione LowLevel universale via SSH + gsmctl

Compatibile con RUT230, RUT240, RUT241 (tutti i modelli e firmware).
Usa SSH per eseguire l'utility gsmctl direttamente sul router.

Questa implementazione è la più robusta perché:
  - Non dipende dalla versione firmware (nessuna deprecazione API)
  - Bypassa completamente l'interfaccia web
  - Supporta comandi AT diretti tramite gsmctl -A

Comandi gsmctl principali:
  gsmctl -S -l all         → lista tutti gli SMS (include indice, data, numero, testo)
  gsmctl -S -r <IDX>       → leggi SMS singolo all'indice IDX
  gsmctl -S -s "<NUM> <MSG>" → invia SMS (virgolette per testi con spazi)
  gsmctl -S -d <IDX>       → cancella SMS all'indice IDX
  gsmctl -S -t             → statistiche memoria SMS (usata/massima)
  gsmctl -q                → RSSI in dBm (versione formattata)
  gsmctl -A 'AT+CSQ'       → esegui comando AT diretto → valori grezzi RSSI,BER

NOTE:
  - Il router gestisce il modem in background: non inviare comandi AT che
    modificano configurazione persistente (es. AT+CPMS, AT+CNMI)
  - Usare gsmctl per la gestione normale, AT diretto solo per diagnostica
  - RUT240: modem Quectel EC25; RUT241: modem MeiG SLM750
  - Driver modem differente tra Atheros (RUT230/240) e MediaTek (RUT241)

DIPENDENZE:
  pip3 install paramiko
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

try:
    import paramiko
except ImportError:
    paramiko = None  # type: ignore

from .base import LinkBudget, SMSMessage, TeltonikaRouter


class TeltonikaLowLevel(TeltonikaRouter):
    """Accesso universale via SSH + gsmctl per RUT230, RUT240, RUT241.

    Esempio:
        router = TeltonikaLowLevel(
            host="192.168.6.208",
            username="root",
            password="Admin123!",
        )
        with router:
            quality = router.get_signal_quality()
            print(f"Segnale: {quality['quality']} ({quality['dbm']} dBm)")

            for msg in router.read_sms():
                print(msg)
                router.delete_sms(msg.index)

            router.send_sms("+393471234567", "Alert sensore")
    """

    def __init__(
        self,
        host: str,
        username: str = "root",
        password: str = "",
        port: int = 22,
        timeout: float = 10.0,
        default_country: str = "39",
        key_filename: Optional[str] = None,
    ):
        """
        Args:
            host:           IP o hostname del router
            username:       Username SSH (default: "root")
            password:       Password SSH
            port:           Porta SSH (default: 22)
            timeout:        Timeout connessione e comandi SSH
            default_country: Prefisso paese default (default "39" = Italia)
            key_filename:   Path a chiave privata SSH (alternativa a password)
        """
        if paramiko is None:
            raise ImportError(
                "paramiko non installato. Installa: pip3 install paramiko"
            )

        self.host = host
        self.username = username
        self.password = password
        self.port = port
        self.timeout = timeout
        self.default_country = default_country
        self.key_filename = key_filename
        self._client: Optional["paramiko.SSHClient"] = None

    # ---- Connessione SSH --------------------------------------------------

    def connect(self) -> None:
        """Apri connessione SSH al router."""
        if self._client:
            return
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        connect_kw = dict(
            hostname=self.host,
            port=self.port,
            username=self.username,
            timeout=self.timeout,
            look_for_keys=False,
            allow_agent=False,
        )
        if self.key_filename:
            connect_kw["key_filename"] = self.key_filename
        else:
            connect_kw["password"] = self.password

        client.connect(**connect_kw)
        self._client = client

    def close(self) -> None:
        """Chiudi connessione SSH."""
        if self._client:
            try:
                self._client.close()
            except Exception:
                pass
            self._client = None

    def __enter__(self) -> "TeltonikaLowLevel":
        self.connect()
        return self

    # ---- Esecuzione comandi -----------------------------------------------

    def _exec(self, cmd: str) -> Tuple[str, str]:
        """Esegui comando SSH e restituisci (stdout, stderr).

        Si riconnette automaticamente se la connessione è caduta.
        """
        if not self._client:
            self.connect()

        try:
            stdin, stdout, stderr = self._client.exec_command(  # type: ignore
                cmd, timeout=self.timeout
            )
            out = stdout.read().decode("utf-8", errors="replace").strip()
            err = stderr.read().decode("utf-8", errors="replace").strip()
            return out, err
        except (paramiko.SSHException, EOFError, OSError):
            # Connessione persa, riprova una volta
            self.close()
            self.connect()
            stdin, stdout, stderr = self._client.exec_command(  # type: ignore
                cmd, timeout=self.timeout
            )
            out = stdout.read().decode("utf-8", errors="replace").strip()
            err = stderr.read().decode("utf-8", errors="replace").strip()
            return out, err

    def exec_command(self, cmd: str) -> str:
        """API pubblica: esegui comando SSH e restituisci stdout."""
        out, _ = self._exec(cmd)
        return out

    # ---- send_sms ----------------------------------------------------------

    def send_sms(self, phone: str, text: str) -> None:
        """Invia SMS tramite gsmctl -S -s "<NUMERO> <TESTO>".

        Il numero viene normalizzato in formato E.164 (+39...).
        gsmctl richiede numero e testo come argomento unico tra virgolette.

        Args:
            phone: Numero destinatario
            text:  Testo del messaggio

        Raises:
            ValueError:   Numero non valido
            RuntimeError: Errore gsmctl
        """
        e164 = self._normalize_phone_e164(phone, self.default_country)
        if not e164:
            raise ValueError(f"Numero telefono non valido: {phone!r}")

        # Escape delle virgolette nel testo per sicurezza shell
        safe_text = text.replace("'", "\\'").replace('"', '\\"')
        cmd = f'gsmctl -S -s "{e164} {safe_text}"'
        out, err = self._exec(cmd)

        if err and ("error" in err.lower() or "fail" in err.lower()):
            raise RuntimeError(f"gsmctl invio SMS fallito: {err}")

    # ---- read_sms ----------------------------------------------------------

    def read_sms(self) -> List[SMSMessage]:
        """Legge tutti gli SMS tramite gsmctl -S -l all.

        Formato output gsmctl (firmware RUT2XX_R_00.01.x):
            IDX|STATUS|PHONE|DATE|TEXT

        Returns:
            Lista SMSMessage
        """
        out, _ = self._exec("gsmctl -S -l all")
        return self._parse_gsmctl_list(out)

    def read_sms_single(self, index: int) -> Optional[SMSMessage]:
        """Legge SMS singolo tramite gsmctl -S -r <IDX>."""
        out, _ = self._exec(f"gsmctl -S -r {index}")
        if not out:
            return None
        return SMSMessage(index=index, sender="", text=out,
                          timestamp="", status="REC READ")

    # ---- delete_sms --------------------------------------------------------

    def delete_sms(self, index: int) -> None:
        """Cancella SMS tramite gsmctl -S -d <IDX>.

        Raccomandato: eseguire subito dopo aver processato il messaggio
        per prevenire il riempimento del buffer modem.
        """
        self._exec(f"gsmctl -S -d {index}")

    # ---- get_sms_memory_status --------------------------------------------

    def get_sms_memory_status(self) -> dict:
        """Legge stato memoria SMS tramite gsmctl -S -t.

        Returns:
            Dict: {'used': int, 'total': int}
        """
        out, _ = self._exec("gsmctl -S -t")
        return self._parse_memory_status(out)

    # ---- get_signal_quality -----------------------------------------------

    def get_signal_quality(self) -> dict:
        """Legge qualità segnale tramite gsmctl -q e AT+CSQ.

        Strategia:
          1. gsmctl -q → RSSI in dBm (versione human-readable)
          2. gsmctl -A 'AT+CSQ' → valori grezzi CSQ,BER per analisi Link Budget
          3. Combina i risultati

        Returns:
            Dict: {'csq': int, 'dbm': int|None, 'quality': str, 'signal_ok': bool,
                   'rssi_dbm': str, 'ber': int|None}
        """
        # Step 1: RSSI formattato
        rssi_raw, _ = self._exec("gsmctl -q")

        # Step 2: CSQ grezzo da AT
        at_out, _ = self._exec("gsmctl -A 'AT+CSQ'")
        csq, ber = self._parse_at_csq(at_out)

        # Se AT+CSQ non disponibile, stima CSQ da RSSI
        if csq is None:
            csq = self._estimate_csq_from_rssi(rssi_raw)

        result = LinkBudget.analyze(csq)
        result["rssi_raw"] = rssi_raw
        result["ber"] = ber
        return result

    def exec_at(self, at_command: str) -> str:
        """Esegui comando AT diretto tramite gsmctl -A '<COMANDO>'.

        ATTENZIONE: Usare solo per diagnostica. Comandi che modificano
        la configurazione persistente del modem possono interferire
        con la gestione automatica di RutOS.

        Esempio:
            router.exec_at("AT+CSQ")    → "AT+CSQ\\r\\n+CSQ: 18,0\\r\\nOK"
            router.exec_at("AT+QCSQ")   → parametri RSRP/RSRQ (Quectel EC25)
        """
        out, _ = self._exec(f"gsmctl -A '{at_command}'")
        return out

    # ---- Parser privati ---------------------------------------------------

    def _parse_gsmctl_list(self, raw: str) -> List[SMSMessage]:
        """Parsa output di gsmctl -S -l all.

        Il formato dipende dal firmware. Gestisce:
        - IDX|STATUS|PHONE|DATE|TEXT (pipe-delimited)
        - IDX STATUS PHONE DATE TEXT (space-separated)
        - Output vuoto → lista vuota
        """
        messages: List[SMSMessage] = []
        if not raw or raw.strip() in ("", "0", "none"):
            return messages

        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue

            # Prova formato pipe-delimited
            if "|" in line:
                parts = [p.strip() for p in line.split("|")]
            else:
                # Formato a spazi: IDX STATUS PHONE DATE REST...
                parts = line.split(None, 4)

            if len(parts) < 3:
                continue

            try:
                index = int(parts[0])
                status = parts[1] if len(parts) > 1 else "REC READ"
                sender = parts[2] if len(parts) > 2 else ""
                timestamp = parts[3] if len(parts) > 3 else ""
                text = parts[4] if len(parts) > 4 else ""

                messages.append(SMSMessage(
                    index=index,
                    sender=sender,
                    text=text,
                    timestamp=timestamp,
                    status=status,
                ))
            except (ValueError, IndexError):
                continue

        return messages

    @staticmethod
    def _parse_at_csq(raw: str) -> Tuple[Optional[int], Optional[int]]:
        """Parsa risposta AT+CSQ: '+CSQ: <rssi>,<ber>'.

        Returns:
            (csq, ber) — entrambi None se non parsabili
        """
        m = re.search(r"\+CSQ:\s*(\d+),(\d+)", raw, re.IGNORECASE)
        if m:
            csq = int(m.group(1))
            ber = int(m.group(2))
            return csq, ber
        # Prova formato senza +CSQ:
        m2 = re.search(r"\b(\d{1,2}),(\d{1,2})\b", raw)
        if m2:
            csq = int(m2.group(1))
            ber = int(m2.group(2))
            if 0 <= csq <= 31 or csq == 99:
                return csq, ber
        return None, None

    @staticmethod
    def _estimate_csq_from_rssi(rssi_raw: str) -> int:
        """Stima CSQ da stringa RSSI dBm (es. '-73 dBm')."""
        m = re.search(r"-?(\d+)", rssi_raw)
        if m:
            dbm = -int(m.group(1)) if not rssi_raw.startswith("-") else int(m.group(0))
            if dbm >= 0:
                dbm = -dbm
            return max(0, min(31, (dbm + 113) // 2))
        return 99

    @staticmethod
    def _parse_memory_status(raw: str) -> dict:
        """Parsa risposta gsmctl -S -t."""
        m = re.search(r"(\d+)\s*[/,]\s*(\d+)", raw)
        if m:
            return {"used": int(m.group(1)), "total": int(m.group(2))}
        return {"used": None, "total": None, "raw": raw}
