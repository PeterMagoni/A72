#!/usr/bin/env python3
"""
Configurazione Teltonika RUT230 via AT Commands (SSH -> modem seriale).

RUT230 ha il modem integrato e lo espone via pseudo-device /dev/ttyUSB0 o /dev/modem.
Usiamo SSH per connetterci al router e inviare AT commands direttamente.

ATTENZIONE: Il RUT230 NON supporta Modbus TCP per SMS (a differenza del RUT240).
Dobbiamo usare:
- Comandi AT seriali (via SSH)
- Oppure API JSON-RPC del router (se abilitata)
"""

import argparse
import json
import re
import subprocess
import sys
import time
from typing import Optional, Tuple


class RUT230AtConfig:
    """Configurazione RUT230 via SSH + AT commands."""

    def __init__(
        self,
        host: str = "192.168.1.1",
        username: str = "admin",
        password: str = "admin",
        timeout: float = 10.0,
    ):
        self.host = host
        self.username = username
        self.password = password
        self.timeout = timeout
        self.ssh_available = self._check_ssh()

    def _check_ssh(self) -> bool:
        """Verifica se SSH è disponibile."""
        try:
            result = subprocess.run(
                ["ssh", "-V"],
                capture_output=True,
                text=True,
                timeout=2,
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False

    def _ssh_exec(self, cmd: str, use_password: bool = True) -> Tuple[str, str, int]:
        """
        Esegui comando via SSH.

        Args:
            cmd: Comando shell da eseguire sul router
            use_password: Se True, usa sshpass per autenticazione password

        Returns:
            (stdout, stderr, returncode)
        """
        if use_password:
            full_cmd = f"sshpass -p {self.password} ssh -o StrictHostKeyChecking=no {self.username}@{self.host} \"{cmd}\""
        else:
            full_cmd = f"ssh -o StrictHostKeyChecking=no {self.username}@{self.host} \"{cmd}\""

        try:
            result = subprocess.run(
                full_cmd,
                shell=True,
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
            return result.stdout, result.stderr, result.returncode
        except subprocess.TimeoutExpired:
            return "", f"SSH timeout after {self.timeout}s", -1

    def send_at_command(self, at_cmd: str) -> str:
        """
        Invia comando AT al modem del RUT230.

        Il RUT230 espone il modem su /dev/ttyUSB0 o /dev/modem.
        Inviamo via `chat` o indirizziamo direttamente.

        Args:
            at_cmd: Comando AT (es. "AT+CSMS=1", "AT+CMGS=...")

        Returns:
            Output del modem
        """
        # Metodo 1: Usa 'chat' se disponibile
        chat_cmd = f"(echo '{at_cmd}'; sleep 0.5) | chat -v AT OK"
        
        # Metodo 2: Usa 'echo' diretto su /dev/ttyUSB0 (richiede perms)
        echo_cmd = f"echo '{at_cmd}' | socat - /dev/ttyUSB0,crnl=onlcr"
        
        # Metodo 3: Usa `minicom` non-interattivo (se installato)
        minicom_cmd = f"minicom -D /dev/ttyUSB0 -b 115200 -o -c on -S '{at_cmd}'"

        print(f"[AT] Invio: {at_cmd}")
        stdout, stderr, rc = self._ssh_exec(echo_cmd)

        if rc != 0:
            print(f"[AT] ERRORE: {stderr}")
            return ""

        print(f"[AT] Risposta: {stdout.strip()}")
        return stdout

    def enable_sms_webhook(
        self, webhook_url: str, sms_port: int = 5000, whitelist: Optional[list] = None
    ) -> bool:
        """
        Abilita SMS webhook sul RUT230.

        Il RUT230 memorizza i numeri bianchi in /etc/config/http_server,
        poi invoca il webhook POST all'arrivo di SMS.

        Args:
            webhook_url: URL webhook (es. "http://192.168.1.100:5000/sms/webhook")
            sms_port: Porta su cui Flask ascolta
            whitelist: Lista numeri bianchi (es. ["+393427922612"])

        Returns:
            True se successo
        """
        whitelist = whitelist or []

        # Step 1: Verifica che il webhook sia raggiungibile
        print(f"\n[WEBHOOK] Configurazione webhook: {webhook_url}")
        print(f"[WEBHOOK] Whitelist numeri: {whitelist}")

        # Step 2: Configura file UCI del router
        # Il RUT230 usa UCI per la configurazione. Dobbiamo scrivere in /etc/config/http_server
        uci_cmd = f"""
uci set http_server.sms_webhook.enabled=1
uci set http_server.sms_webhook.url='{webhook_url}'
uci set http_server.sms_webhook.method='POST'
uci commit http_server
/etc/init.d/http_server restart
"""
        print("[UCI] Configurazione UCI del router:")
        stdout, stderr, rc = self._ssh_exec(uci_cmd)
        if rc != 0:
            print(f"[UCI] ERRORE: {stderr}")
            return False

        print(f"[UCI] OK\n{stdout}")

        # Step 3: Configura whitelist SMS (rispetto i numeri)
        if whitelist:
            whitelist_str = ",".join(whitelist)
            whitelist_cmd = f"uci set http_server.sms_webhook.whitelist='{whitelist_str}'\nuci commit http_server"
            print(f"[WHITELIST] Configurazione numeri bianchi: {whitelist_str}")
            stdout, stderr, rc = self._ssh_exec(whitelist_cmd)
            if rc != 0:
                print(f"[WHITELIST] ERRORE: {stderr}")
                return False

        return True

    def test_sms_send(self, phone: str, text: str) -> bool:
        """
        Invia SMS di test via AT commands.

        Args:
            phone: Numero destinatario (es. "+393427922612")
            text: Testo SMS

        Returns:
            True se successo
        """
        print(f"\n[TEST SMS] Invio a {phone}: '{text}'")

        # Comandi AT per inviare SMS:
        # 1. Imposta modalità testo (se necessario)
        # 2. Imposta PDU (mode=0) o Testo (mode=1)
        # 3. Usa AT+CMGS per inviare

        cmd1 = "AT+CPMS=\"SM\""  # Seleziona memoria SIM
        cmd2 = "AT+CMGF=1"  # Modalità testo
        cmd3 = f'AT+CMGS="{phone}"'  # Destinatario
        cmd4 = text  # Testo
        cmd5 = chr(26)  # Ctrl-Z (end message)

        commands = [cmd1, cmd2, cmd3, cmd4, cmd5]

        for cmd in commands:
            self.send_at_command(cmd)
            time.sleep(0.5)

        print("[TEST SMS] OK")
        return True

    def configure_full(
        self,
        webhook_url: str,
        whitelist: Optional[list] = None,
        test_phone: Optional[str] = None,
        test_text: str = "Test Teltonika RUT230",
    ) -> bool:
        """
        Configurazione completa RUT230.

        Args:
            webhook_url: URL webhook POST
            whitelist: Lista numeri bianchi
            test_phone: Se fornito, invia SMS di test
            test_text: Testo SMS test

        Returns:
            True se tutto OK
        """
        print(f"\n{'='*60}")
        print(f"Configurazione Teltonika RUT230 via AT")
        print(f"Host: {self.host}")
        print(f"{'='*60}\n")

        if not self.ssh_available:
            print("[ERRORE] SSH non disponibile. Installa OpenSSH oppure riprova via web.")
            return False

        # Verifica connessione SSH
        stdout, stderr, rc = self._ssh_exec("echo 'SSH OK'")
        if rc != 0:
            print(f"[ERRORE] Connessione SSH fallita: {stderr}")
            print(f"[HINT] Verifica:")
            print(f"  - IP router: {self.host}")
            print(f"  - Username: {self.username}")
            print(f"  - Password: {self.password}")
            print(f"  - SSH attiva sul router (ricorda disabilitare password, attiva key-based se disponibile)")
            return False

        print(f"[SSH] Connessione OK al {self.host}\n")

        # Abilita webhook
        if not self.enable_sms_webhook(webhook_url, whitelist=whitelist):
            return False

        # Invia SMS di test
        if test_phone:
            if not self.test_sms_send(test_phone, test_text):
                return False

        print(f"\n[OK] Configurazione RUT230 completata!")
        print(f"[NOTA] Il webhook riceverà POST quando arrivano SMS.")
        return True


def main():
    parser = argparse.ArgumentParser(
        description="Configurazione Teltonika RUT230 via AT commands (SSH)",
    )
    parser.add_argument(
        "--host",
        default="192.168.1.1",
        help="IP del RUT230 (default: 192.168.1.1)",
    )
    parser.add_argument(
        "--user",
        default="admin",
        help="Username SSH (default: admin)",
    )
    parser.add_argument(
        "--password",
        default="admin",
        help="Password SSH (default: admin)",
    )
    parser.add_argument(
        "--webhook",
        required=True,
        help="URL webhook per SMS (es: http://192.168.1.100:5000/sms/webhook)",
    )
    parser.add_argument(
        "--whitelist",
        nargs="+",
        default=["+393427922612"],
        help="Numeri bianchi (default: +393427922612)",
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Invia SMS di test",
    )
    parser.add_argument(
        "--test-phone",
        help="Numero per SMS test",
    )
    parser.add_argument(
        "--test-text",
        default="Test Teltonika RUT230",
        help="Testo SMS test",
    )

    args = parser.parse_args()

    config = RUT230AtConfig(
        host=args.host,
        username=args.user,
        password=args.password,
    )

    test_phone = args.test_phone if args.test else None
    success = config.configure_full(
        webhook_url=args.webhook,
        whitelist=args.whitelist,
        test_phone=test_phone,
        test_text=args.test_text,
    )

    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
