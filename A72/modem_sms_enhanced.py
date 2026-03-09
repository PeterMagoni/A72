#!/usr/bin/env python3
"""
modem_sms_enhanced.py — Enhanced GSM Modem AT Commands Interface (OPTIONAL DEBUG TOOL)

ATTENZIONE: Questo file è uno strumento opzionale di DEBUG.
Il polling SMS automatico usa teledistacco_sms_responder.py che è già configurato.

Supporta:
  1. Accesso diretto seriale (/dev/ttyS0, /dev/ttyUSB0)
  2. Accesso via SSH per debug remoto (modem del router)
  3. Logging strutturato
  4. Error recovery

Uso:
  # Locale (Raspberry con modem seriale)
  python3 modem_sms_enhanced.py --port /dev/ttyUSB0 --init --list-sms

  # SSH tunneling verso router (debug remoto)
  python3 modem_sms_enhanced.py --ssh-host 192.168.6.208 --ssh-user root --ssh-pass "Corna2025" --list-sms
"""

import logging
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

try:
    import serial
except ImportError:
    serial = None

try:
    import paramiko
except ImportError:
    paramiko = None


# ============================================================================
# LOGGING SETUP
# ============================================================================

def setup_logging(name: str = "modem_sms", log_file: Optional[str] = None) -> logging.Logger:
    """Configura logging strutturato con file e console."""
    logger = logging.getLogger(name)
    if logger.hasHandlers():
        return logger
    
    logger.setLevel(logging.DEBUG)

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_formatter = logging.Formatter(
        "[%(asctime)s] %(levelname)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    console_handler.setFormatter(console_formatter)
    logger.addHandler(console_handler)

    # File handler (opzionale)
    if log_file:
        try:
            file_handler = logging.FileHandler(log_file, mode='a')
            file_handler.setLevel(logging.DEBUG)
            file_formatter = logging.Formatter(
                "[%(asctime)s] %(levelname)s [%(funcName)s:%(lineno)d]: %(message)s"
            )
            file_handler.setFormatter(file_formatter)
            logger.addHandler(file_handler)
        except Exception as e:
            logger.warning(f"Impossibile aprire log file {log_file}: {e}")

    return logger


logger = setup_logging("modem_sms")


# ============================================================================
# DATA CLASSES
# ============================================================================

@dataclass
class SMSMessage:
    """Struttura SMS."""
    index: int
    status: str
    sender: str
    timestamp: str
    text: str


class ModemError(Exception):
    """Base exception per modem errors."""
    pass


class SerialError(ModemError):
    """Errore comunicazione seriale."""
    pass


class SSHError(ModemError):
    """Errore SSH tunneling."""
    pass


# ============================================================================
# SERIAL HELPERS
# ============================================================================

def check_serial_permissions(port: str) -> Tuple[bool, str]:
    """Verifica permessi su porta seriale."""
    try:
        port_path = Path(port)
        if not port_path.exists():
            return False, f"Port {port} non esiste"
        
        # Controlla read/write permissions
        if not os.access(port, os.R_OK | os.W_OK):
            return False, f"Nessun permesso R/W su {port}"
        
        return True, f"Accesso OK al {port}"
    
    except Exception as e:
        return False, f"Errore check permessi: {e}"


# ============================================================================
# SERIAL TRANSPORT
# ============================================================================

class SerialTransport:
    """Accesso diretto a porta seriale."""

    def __init__(self, port: str = "/dev/ttyS0", baudrate: int = 115200, timeout: float = 2.0):
        if not serial:
            raise ModemError("pyserial non installato. Installa: pip3 install pyserial")
        
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.ser: Optional[serial.Serial] = None
        
        logger.info(f"SerialTransport: port={port}, baudrate={baudrate}")

    def open(self) -> None:
        """Apri porta seriale."""
        has_access, msg = check_serial_permissions(self.port)
        if not has_access:
            raise SerialError(f"Permessi seriale: {msg}\n\nSOLUZIONE:\n  sudo usermod -aG dialout $USER\n  exit (logout e riaccedi)")
        
        try:
            self.ser = serial.Serial(self.port, self.baudrate, timeout=self.timeout)
            time.sleep(0.4)
            self._drain()
            logger.info(f"Porta seriale aperta: {self.port}")
        except serial.SerialException as e:
            raise SerialError(f"Errore apertura {self.port}: {e}")

    def close(self) -> None:
        """Chiudi porta seriale."""
        if self.ser and self.ser.is_open:
            self.ser.close()
            logger.info(f"Porta seriale chiusa: {self.port}")

    def _require_open(self) -> serial.Serial:
        if not self.ser or not self.ser.is_open:
            raise SerialError(f"Porta seriale {self.port} non aperta")
        return self.ser

    def _drain(self) -> None:
        """Svuota buffer I/O."""
        ser = self._require_open()
        ser.reset_input_buffer()
        ser.reset_output_buffer()

    def write_command(self, data: str) -> None:
        """Scrivi comando sulla seriale."""
        ser = self._require_open()
        ser.write((data + "\r").encode("utf-8"))
        ser.flush()

    def read_response(self, timeout: float = 5.0) -> List[str]:
        """Leggi risposta sulla seriale."""
        ser = self._require_open()
        deadline = time.time() + timeout
        lines: List[str] = []

        while time.time() < deadline:
            raw = ser.readline()
            if not raw:
                continue
            line = raw.decode(errors="ignore").strip()
            if not line:
                continue
            lines.append(line)

        return lines


# ============================================================================
# SSH TRANSPORT (debug remoto)
# ============================================================================

class SSHTransport:
    """SSH tunneling verso router remoto per debug."""

    def __init__(
        self,
        host: str = "192.168.6.208",
        port: int = 22,
        username: str = "root",
        password: str = "",
        timeout: float = 10.0,
    ):
        if not paramiko:
            raise ModemError("paramiko non installato. Installa: pip3 install paramiko")
        
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.timeout = timeout
        self.client: Optional[paramiko.SSHClient] = None
        
        logger.info(f"SSHTransport: {username}@{host}:{port}")

    def open(self) -> None:
        """Connetti SSH al router."""
        try:
            self.client = paramiko.SSHClient()
            self.client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            self.client.connect(
                self.host,
                port=self.port,
                username=self.username,
                password=self.password,
                timeout=self.timeout,
                look_for_keys=False,
            )
            logger.info(f"SSH connesso: {self.username}@{self.host}")
        except paramiko.ssh_exception.AuthenticationException as e:
            raise SSHError(f"Autenticazione fallita: {e}")
        except Exception as e:
            raise SSHError(f"Errore connessione: {e}")

    def close(self) -> None:
        """Chiudi connessione SSH."""
        if self.client:
            self.client.close()
            logger.info(f"SSH chiuso")

    def exec_command(self, cmd: str) -> str:
        """Esegui comando SSH e restituisci output."""
        if not self.client:
            raise SSHError("SSH non connesso")
        
        try:
            stdin, stdout, stderr = self.client.exec_command(cmd, timeout=self.timeout)
            output = stdout.read().decode("utf-8", errors="ignore").strip()
            error = stderr.read().decode("utf-8", errors="ignore").strip()
            
            if error:
                logger.debug(f"SSH stderr: {error}")
            
            return output
        except Exception as e:
            raise SSHError(f"Errore exec: {e}")


# ============================================================================
# MODEM CLASS
# ============================================================================

class GSMModemAT:
    """Interfaccia modem GSM via AT commands."""

    def __init__(
        self,
        transport: Optional[SerialTransport] = None,
        ssh_transport: Optional[SSHTransport] = None,
    ):
        self.transport = transport
        self.ssh_transport = ssh_transport

    def open(self) -> None:
        """Apri connessione (seriale oppure SSH)."""
        if self.transport:
            self.transport.open()
        elif self.ssh_transport:
            self.ssh_transport.open()
        else:
            raise ModemError("Nessun transport disponibile")

    def close(self) -> None:
        """Chiudi connessione."""
        if self.transport:
            self.transport.close()
        elif self.ssh_transport:
            self.ssh_transport.close()

    def at(self, command: str, expected: str = "OK", timeout: float = 5.0) -> List[str]:
        """Invia comando AT e attendi risposta."""
        if not self.transport and not self.ssh_transport:
            raise ModemError("Nessun transport")
        
        logger.debug(f"AT>>> {command}")
        
        if self.transport:
            # Via seriale locale
            self.transport.write_command(command)
            lines = self.transport.read_response(timeout)
        else:
            # Via SSH: usa gsmctl per inviare AT command
            ssh_cmd = f"gsmctl -e '{command}'" if 'AT' in command else f"gsmctl -S -l all"
            output = self.ssh_transport.exec_command(ssh_cmd)
            lines = [line.strip() for line in output.split('\n') if line.strip()]
        
        logger.debug(f"AT<<< ({len(lines)} lines)")
        
        # Controllo risposta
        for line in lines:
            if line == expected:
                return lines
            if "ERROR" in line or "error" in line.lower():
                raise ModemError(f"AT ERROR: {command} -> {' | '.join(lines[:3])}")
        
        # Se non trovo la risposta attesa, ma ho output, restituisco comunque
        if lines:
            return lines
        
        raise ModemError(f"AT TIMEOUT: {command}")

    def initialize(self) -> None:
        """Inizializza modem (solo per seriale, non necessario per SSH)."""
        if self.transport:
            logger.info("Inizializzazione modem...")
            self.at("AT")
            self.at("ATE0")
            self.at("AT+CMEE=2")
            self.at("AT+CPIN?")
            self.at("AT+CSCS=\"GSM\"")
            self.at("AT+CMGF=1")
            logger.info("Modem inizializzato")
        else:
            logger.info("Inizializzazione via SSH (non necessaria)")

    def list_sms(self, status: str = "ALL") -> List[SMSMessage]:
        """Leggi SMS in memoria."""
        logger.info(f"Lettura SMS (status={status})...")
        
        if self.transport:
            lines = self.at(f'AT+CMGL="{status}"', timeout=12.0)
        else:
            # Via SSH: usa gsmctl
            output = self.ssh_transport.exec_command("gsmctl -S -l all")
            lines = [line.strip() for line in output.split('\n') if line.strip()]
        
        return self._parse_cmgl(lines)

    def delete_sms(self, index: int) -> None:
        """Cancella SMS."""
        logger.info(f"Cancellazione SMS #{index}...")
        if self.transport:
            self.at(f"AT+CMGD={index}")
        else:
            self.ssh_transport.exec_command(f"gsmctl -S -d {index}")

    def _parse_cmgl(self, lines: List[str]) -> List[SMSMessage]:
        """Parse risposta AT+CMGL."""
        messages: List[SMSMessage] = []
        i = 0
        
        while i < len(lines):
            line = lines[i]
            if "+CMGL:" in line or "REC" in line:
                header = line
                text = ""
                if i + 1 < len(lines):
                    next_line = lines[i + 1]
                    if "REC" not in next_line and "CMGL" not in next_line:
                        text = next_line
                        i += 1
                msg = self._parse_cmgl_header(header, text)
                if msg:
                    messages.append(msg)
            i += 1
        
        logger.info(f"Letti {len(messages)} SMS")
        return messages

    def _parse_cmgl_header(self, header: str, text: str) -> Optional[SMSMessage]:
        """Parse linea header SMS."""
        try:
            m = re.match(r".*?(\d+).*?\"([^\"]+)\".*?\"([^\"]+)\"", header)
            if not m:
                return None
            
            index = int(m.group(1))
            status = m.group(2) if len(m.groups()) > 1 else "REC"
            sender = m.group(2) if len(m.groups()) > 1 else ""
            timestamp = m.group(3) if len(m.groups()) > 2 else ""
            
            return SMSMessage(index=index, status=status, sender=sender, timestamp=timestamp, text=text)
        except Exception as e:
            logger.debug(f"Parse error: {e}")
            return None


# ============================================================================
# MAIN / CLI
# ============================================================================

def main():
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Modem AT Commands Debug Tool (OPTIONAL)",
        epilog="NOTA: Il polling automatico usa teledistacco_sms_responder.py"
    )
    
    # Transport group
    transport_group = parser.add_argument_group("Transport")
    transport_group.add_argument("--port", default="/dev/ttyUSB0", help="Porta seriale")
    transport_group.add_argument("--baudrate", type=int, default=115200, help="Baudrate")
    transport_group.add_argument("--ssh-host", help="Host SSH (es. 192.168.6.208)")
    transport_group.add_argument("--ssh-user", default="root", help="Username SSH")
    transport_group.add_argument("--ssh-pass", help="Password SSH")
    
    # Commands group
    cmd_group = parser.add_argument_group("Commands")
    cmd_group.add_argument("--init", action="store_true", help="Inizializza modem")
    cmd_group.add_argument("--list-sms", action="store_true", help="Leggi SMS")
    cmd_group.add_argument("--delete-sms", type=int, help="Cancella SMS per indice")
    cmd_group.add_argument("--at", help="Comando AT generico")
    cmd_group.add_argument("--log-file", help="File log")
    
    args = parser.parse_args()
    
    # Configura logging
    if args.log_file:
        setup_logging("modem_sms", args.log_file)
    
    # Scegli transport
    transport = None
    ssh_transport = None
    
    try:
        if args.ssh_host:
            logger.info(f"Usando SSH tunneling: {args.ssh_host}")
            ssh_transport = SSHTransport(
                host=args.ssh_host,
                username=args.ssh_user,
                password=args.ssh_pass or "",
            )
        else:
            logger.info(f"Usando porta seriale: {args.port}")
            transport = SerialTransport(port=args.port, baudrate=args.baudrate)
        
        # Crea e apri modem
        modem = GSMModemAT(transport=transport, ssh_transport=ssh_transport)
        modem.open()
        
        # Esegui comandi
        if args.init:
            modem.initialize()
        
        if args.list_sms:
            messages = modem.list_sms()
            if messages:
                print(f"\n{'Index':<6} {'Sender':<15} {'Timestamp':<18} {'Text'}")
                print("-" * 70)
                for msg in messages:
                    print(f"{msg.index:<6} {msg.sender:<15} {msg.timestamp:<18} {msg.text[:30]}...")
            else:
                print("Nessun SMS")
        
        if args.delete_sms:
            modem.delete_sms(args.delete_sms)
            print(f"SMS #{args.delete_sms} cancellato")
        
        if args.at:
            lines = modem.at(args.at)
            print(f"\nRisposta AT:")
            for line in lines:
                print(f"  {line}")
        
        modem.close()
        logger.info("Done")
    
    except (ModemError, SSHError, SerialError) as e:
        logger.error(f"Errore: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
