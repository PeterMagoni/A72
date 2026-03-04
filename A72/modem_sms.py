import re
import time
from dataclasses import dataclass
from typing import List

import serial


class ModemError(Exception):
    pass


@dataclass
class SMSMessage:
    index: int
    status: str
    sender: str
    timestamp: str
    text: str


class GSMModemAT:
    def __init__(self, port: str, baudrate: int = 115200, timeout: float = 2.0):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.ser: serial.Serial | None = None

    def open(self) -> None:
        if self.ser and self.ser.is_open:
            return
        self.ser = serial.Serial(self.port, self.baudrate, timeout=self.timeout)
        time.sleep(0.4)
        self._drain()

    def close(self) -> None:
        if self.ser and self.ser.is_open:
            self.ser.close()

    def _require_open(self) -> serial.Serial:
        if not self.ser or not self.ser.is_open:
            raise ModemError("Porta seriale non aperta")
        return self.ser

    def _drain(self) -> None:
        ser = self._require_open()
        ser.reset_input_buffer()
        ser.reset_output_buffer()

    def at(self, command: str, expected: str = "OK", timeout: float = 5.0) -> List[str]:
        ser = self._require_open()
        ser.write((command + "\r").encode("utf-8"))
        ser.flush()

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
            if line == expected:
                return lines
            if line == "ERROR" or line.startswith("+CME ERROR"):
                raise ModemError(f"Comando {command} fallito: {' | '.join(lines)}")

        raise ModemError(f"Timeout su comando {command}: {' | '.join(lines)}")

    def initialize_sms_mode(self) -> None:
        self.at("AT")
        self.at("ATE0")
        self.at("AT+CMEE=2")
        self.at("AT+CPIN?")
        self.at("AT+CSCS=\"GSM\"")
        self.at("AT+CMGF=1")
        self.at("AT+CNMI=2,1,0,0,0")

    def send_sms(self, number: str, text: str, timeout: float = 30.0) -> str:
        ser = self._require_open()
        self.at(f'AT+CMGS="{number}"', expected=">", timeout=8.0)
        ser.write(text.encode("utf-8") + b"\x1A")
        ser.flush()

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
            if line == "OK":
                for entry in lines:
                    if entry.startswith("+CMGS:"):
                        return entry
                return "OK"
            if line == "ERROR" or line.startswith("+CMS ERROR"):
                raise ModemError(f"Invio SMS fallito: {' | '.join(lines)}")

        raise ModemError(f"Timeout invio SMS: {' | '.join(lines)}")

    def list_sms(self, status: str = "ALL") -> List[SMSMessage]:
        lines = self.at(f'AT+CMGL="{status}"', timeout=12.0)
        return self._parse_cmgl(lines)

    def read_sms(self, index: int) -> SMSMessage | None:
        lines = self.at(f"AT+CMGR={index}", timeout=8.0)
        parsed = self._parse_cmgr(index, lines)
        return parsed

    def delete_sms(self, index: int) -> None:
        self.at(f"AT+CMGD={index}")

    def _parse_cmgl(self, lines: List[str]) -> List[SMSMessage]:
        messages: List[SMSMessage] = []
        i = 0

        while i < len(lines):
            line = lines[i]
            if line.startswith("+CMGL:"):
                header = line
                text = ""
                if i + 1 < len(lines):
                    next_line = lines[i + 1]
                    if next_line not in ("OK", "ERROR") and not next_line.startswith("+CMGL:"):
                        text = next_line
                        i += 1
                msg = self._parse_cmgl_header(header, text)
                if msg:
                    messages.append(msg)
            i += 1

        return messages

    def _parse_cmgr(self, index: int, lines: List[str]) -> SMSMessage | None:
        header_line = next((ln for ln in lines if ln.startswith("+CMGR:")), None)
        if not header_line:
            return None

        header_idx = lines.index(header_line)
        text = ""
        if header_idx + 1 < len(lines):
            candidate = lines[header_idx + 1]
            if candidate not in ("OK", "ERROR"):
                text = candidate

        parts = self._extract_quoted(header_line)
        status = parts[0] if len(parts) > 0 else ""
        sender = parts[1] if len(parts) > 1 else ""
        timestamp = parts[3] if len(parts) > 3 else ""

        return SMSMessage(index=index, status=status, sender=sender, timestamp=timestamp, text=text)

    def _parse_cmgl_header(self, header: str, text: str) -> SMSMessage | None:
        m = re.match(r"\+CMGL:\s*(\d+),", header)
        if not m:
            return None
        index = int(m.group(1))
        parts = self._extract_quoted(header)
        status = parts[0] if len(parts) > 0 else ""
        sender = parts[1] if len(parts) > 1 else ""
        timestamp = parts[3] if len(parts) > 3 else ""
        return SMSMessage(index=index, status=status, sender=sender, timestamp=timestamp, text=text)

    @staticmethod
    def _extract_quoted(line: str) -> List[str]:
        return re.findall(r'"([^"]*)"', line)
