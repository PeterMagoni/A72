"""
teltonika/factory.py — RouterFactory con logica di auto-detection

Istanzia la classe corretta in base al modello rilevato o alla versione firmware.

GERARCHIA DI DETECTION:
  1. Se router_type specificato → istanzia direttamente
  2. Auto-detection via SSH:
     a. Connette SSH al router
     b. Legge versione firmware (cat /etc/version o uci get system.@system[0].firmware)
     c. Firmware >= 7.0 → TeltonikaModern
     d. Firmware < 7.0  → TeltonikaLegacy
     e. Fallback se SSH non disponibile → TeltonikaLegacy

UTILIZZO:

    # Tipo esplicito:
    router = RouterFactory.create("legacy", host="192.168.1.1",
                                   username="user", password="pass")

    # Auto-detection (richiede credenziali SSH):
    router = RouterFactory.create(
        "auto",
        host="192.168.1.1",
        username="admin",
        password="Admin123!",
        ssh_username="root",
        ssh_password="Admin123!",
    )

    # Factory da configurazione YAML:
    import yaml
    with open("teledistacco_config.yaml") as f:
        cfg = yaml.safe_load(f)
    router = RouterFactory.from_config(cfg)
"""

from __future__ import annotations

import logging
import re
from typing import Optional

from .base import TeltonikaRouter
from .legacy import TeltonikaLegacy
from .lowlevel import TeltonikaLowLevel
from .modern import TeltonikaModern

logger = logging.getLogger(__name__)

# Versione minima firmware per usare Web API Modern
_MIN_MODERN_FIRMWARE = (7, 0)
# Versione minima per HTTP Basic Auth
_MIN_BASIC_AUTH_FIRMWARE = (7, 19)


class RouterFactory:
    """Factory per istanziare la classe TeltonikaRouter corretta."""

    # ---- API pubblica ----------------------------------------------------

    @classmethod
    def create(
        cls,
        router_type: str = "auto",
        host: str = "192.168.1.1",
        username: str = "",
        password: str = "",
        **kwargs,
    ) -> TeltonikaRouter:
        """Crea l'istanza router corretta.

        Args:
            router_type: "legacy" | "modern" | "lowlevel" | "auto"
            host:        IP o hostname del router
            username:    Username (per API legacy/modern)
            password:    Password
            **kwargs:    Parametri aggiuntivi passati al costruttore:
                         - Per "auto": ssh_username, ssh_password, ssh_port
                         - Per "modern": auth_mode, modem_id, scheme, verify_ssl
                         - Per "lowlevel": ssh_port, key_filename
                         - Per qualsiasi: timeout, send_timeout, default_country

        Returns:
            Istanza di TeltonikaLegacy, TeltonikaModern, o TeltonikaLowLevel

        Raises:
            ValueError: router_type non riconosciuto
        """
        router_type = str(router_type or "auto").lower().strip()

        if router_type == "legacy":
            return cls._create_legacy(host, username, password, **kwargs)

        if router_type == "modern":
            return cls._create_modern(host, username, password, **kwargs)

        if router_type == "lowlevel":
            return cls._create_lowlevel(host, **kwargs)

        if router_type == "auto":
            return cls._auto_detect(host, username, password, **kwargs)

        raise ValueError(
            f"router_type non riconosciuto: {router_type!r}. "
            f"Valori validi: 'legacy', 'modern', 'lowlevel', 'auto'"
        )

    @classmethod
    def from_config(cls, cfg: dict) -> TeltonikaRouter:
        """Crea un router da un dizionario di configurazione YAML.

        Legge la struttura del file teledistacco_config.yaml:

            teltonika:
              url: http://192.168.6.208
              username: admin
              password: Admin123!
              send_strategy: cgi   # "cgi" → legacy, "jsonrpc"/"rest" → modern
              ...

        Args:
            cfg: Dizionario YAML già caricato

        Returns:
            Istanza TeltonikaRouter appropriata
        """
        # Leggi sezione teltonika (root-level ha precedenza su modem.teltonika)
        tlt = cfg.get("teltonika") or (cfg.get("modem") or {}).get("teltonika") or {}

        url = tlt.get("url") or cfg.get("modem", {}).get("url") or "http://192.168.1.1"
        host = re.sub(r"^https?://", "", url).rstrip("/")

        username = tlt.get("username") or ""
        password = tlt.get("password") or ""
        timeout = float(tlt.get("timeout_seconds") or 10)
        send_timeout = float(tlt.get("send_timeout_seconds") or 30)
        default_country = str(tlt.get("default_country_code") or "39")
        strategy = str(tlt.get("send_strategy") or "cgi").lower()

        # SSH per lowlevel (opzionale)
        ssh_cfg = cfg.get("ssh") or {}
        ssh_username = ssh_cfg.get("username") or "root"
        ssh_password = ssh_cfg.get("password") or password

        # Determine router type from strategy
        if strategy in ("jsonrpc", "rest", "jwt", "bearer"):
            # Modern REST API
            modem_id = tlt.get("modem_id") or "1-1"
            scheme = "https" if url.startswith("https") else "http"
            return TeltonikaModern(
                host=host,
                username=username,
                password=password,
                auth_mode="jwt",
                modem_id=modem_id,
                timeout=timeout,
                send_timeout=send_timeout,
                default_country=default_country,
                scheme=scheme,
            )

        if strategy == "ssh":
            return TeltonikaLowLevel(
                host=host,
                username=ssh_username,
                password=ssh_password,
                timeout=timeout,
                default_country=default_country,
            )

        # Default: CGI legacy
        return TeltonikaLegacy(
            host=host,
            username=username,
            password=password,
            timeout=timeout,
            send_timeout=send_timeout,
            default_country=default_country,
        )

    # ---- Auto-detection --------------------------------------------------

    @classmethod
    def _auto_detect(
        cls,
        host: str,
        username: str,
        password: str,
        **kwargs,
    ) -> TeltonikaRouter:
        """Auto-rileva il tipo di router tramite SSH.

        Strategia:
          1. Connette SSH (usa ssh_username/ssh_password se diversi da username/password)
          2. Legge versione firmware
          3. Parsare major/minor e decide il tipo
          4. Fallback a Legacy se SSH non disponibile

        Args:
            host:     IP router
            username: Username API (CGI/REST)
            password: Password
            **kwargs: ssh_username, ssh_password, ssh_port, e altri parametri costruttore
        """
        ssh_username = kwargs.pop("ssh_username", "root")
        ssh_password = kwargs.pop("ssh_password", password)
        ssh_port = kwargs.pop("ssh_port", 22)

        firmware_version = cls._detect_firmware_via_ssh(
            host, ssh_username, ssh_password, ssh_port
        )

        if firmware_version is None:
            logger.warning(
                "Auto-detection: SSH non disponibile o firmware non rilevato. "
                "Fallback a TeltonikaLegacy."
            )
            return cls._create_legacy(host, username, password, **kwargs)

        major, minor = firmware_version
        logger.info(f"Auto-detection: firmware rilevato {major}.{minor}")

        if (major, minor) >= _MIN_MODERN_FIRMWARE:
            auth_mode = "basic" if (major, minor) >= _MIN_BASIC_AUTH_FIRMWARE else "jwt"
            logger.info(f"Auto-detection → TeltonikaModern (auth_mode={auth_mode})")
            return cls._create_modern(host, username, password,
                                      auth_mode=auth_mode, **kwargs)

        logger.info("Auto-detection → TeltonikaLegacy")
        return cls._create_legacy(host, username, password, **kwargs)

    @classmethod
    def _detect_firmware_via_ssh(
        cls,
        host: str,
        username: str,
        password: str,
        port: int = 22,
    ) -> Optional[tuple]:
        """Legge versione firmware via SSH.

        Returns:
            (major, minor) tuple oppure None se non rilevabile
        """
        try:
            # Usa LowLevel temporaneamente solo per la detection
            probe = TeltonikaLowLevel(
                host=host,
                username=username,
                password=password,
                port=port,
                timeout=5.0,
            )
            probe.connect()
            try:
                # Prova diversi metodi per leggere il firmware
                for cmd in (
                    "cat /etc/version",
                    "uci get system.@system[0].firmware",
                    "cat /etc/openwrt_release | grep DISTRIB_RELEASE",
                ):
                    out, _ = probe._exec(cmd)
                    version = cls._parse_firmware_version(out)
                    if version:
                        return version
            finally:
                probe.close()
        except Exception as e:
            logger.debug(f"SSH detection fallita: {e}")

        return None

    @staticmethod
    def _parse_firmware_version(raw: str) -> Optional[tuple]:
        """Estrae (major, minor) dalla stringa versione firmware.

        Gestisce formati:
          RUT2_R_00.07.03.4  → (7, 3)
          RutOS 7.14.3       → (7, 14)
          7.19               → (7, 19)
          01.10              → (1, 10)  ← vecchio firmware RUT230
        """
        # Cerca pattern X.Y[.Z...]
        m = re.search(r"\b(\d{1,2})\.(\d{1,3})", raw)
        if m:
            major = int(m.group(1))
            minor = int(m.group(2))
            # Formato 00.07 → major=0, minor=7; normalizza a (7, 0)
            if major == 0 and minor > 0:
                major, minor = minor, 0
            return (major, minor)
        return None

    # ---- Costruttori specifici -------------------------------------------

    @staticmethod
    def _create_legacy(host: str, username: str, password: str, **kwargs) -> TeltonikaLegacy:
        return TeltonikaLegacy(
            host=host,
            username=username,
            password=password,
            timeout=float(kwargs.get("timeout", 15.0)),
            send_timeout=float(kwargs.get("send_timeout", 30.0)),
            default_country=str(kwargs.get("default_country", "39")),
            scheme=str(kwargs.get("scheme", "http")),
        )

    @staticmethod
    def _create_modern(host: str, username: str, password: str, **kwargs) -> TeltonikaModern:
        return TeltonikaModern(
            host=host,
            username=username,
            password=password,
            auth_mode=str(kwargs.get("auth_mode", "jwt")),
            modem_id=str(kwargs.get("modem_id", "1-1")),
            timeout=float(kwargs.get("timeout", 15.0)),
            send_timeout=float(kwargs.get("send_timeout", 30.0)),
            scheme=str(kwargs.get("scheme", "https")),
            verify_ssl=bool(kwargs.get("verify_ssl", False)),
            default_country=str(kwargs.get("default_country", "39")),
        )

    @staticmethod
    def _create_lowlevel(host: str, **kwargs) -> TeltonikaLowLevel:
        return TeltonikaLowLevel(
            host=host,
            username=str(kwargs.get("username", "root")),
            password=str(kwargs.get("password", "")),
            port=int(kwargs.get("port", 22)),
            timeout=float(kwargs.get("timeout", 10.0)),
            default_country=str(kwargs.get("default_country", "39")),
            key_filename=kwargs.get("key_filename"),
        )
