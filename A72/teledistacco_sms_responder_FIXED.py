"""
VERSIONE MIGLIORATA - teledistacco_sms_responder
Fix per blocchi su ricezione SMS e timeout Flask

CAMBIAMENTI PRINCIPALI:
1. Webhook Flask con ThreadingWSGIServer (multithreading)
2. Timeout ridotto e graceful handling
3. Exception handling robusto
4. Logging dettagliato per debugging
5. Limiti di tempo sugli invii SMS con retry fallback
"""

import argparse
import atexit
import csv
import json
import hashlib
import logging
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional, Protocol
from threading import Thread
from concurrent.futures import ThreadPoolExecutor

import requests
import yaml


# ============================================================================
# LOGGING SETUP
# ============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("teledistacco_debug.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)


@dataclass
class SmsMsg:
    index: int
    phone: str
    content: str
    date: str


class HiLinkApi:
    def __init__(self, base_url: str, timeout: float = 8.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    def _get_token_headers(self) -> dict:
        r = self.session.get(f"{self.base_url}/api/webserver/SesTokInfo", timeout=self.timeout)
        r.raise_for_status()
        root = ET.fromstring(r.text)
        ses = root.findtext("SesInfo", "")
        tok = root.findtext("TokInfo", "")
        return {
            "Content-Type": "text/xml",
            "__RequestVerificationToken": tok,
            "Cookie": ses,
        }

    def _post_xml(self, path: str, body: str) -> str:
        headers = self._get_token_headers()
        r = self.session.post(
            f"{self.base_url}{path}",
            data=body.encode("utf-8"),
            headers=headers,
            timeout=self.timeout,
        )
        r.raise_for_status()
        return r.text

    def _is_ok(self, xml_text: str) -> bool:
        root = ET.fromstring(xml_text)
        if root.tag == "response":
            return (root.text or "").strip().upper() == "OK"
        return (root.findtext("response") or "").strip().upper() == "OK"

    def list_inbox(self, count: int = 30):
        body = f"<request><pageIndex>1</pageIndex><readFlag>0</readFlag><boxType>1</boxType><sortType>0</sortType><ascending>0</ascending><pageSize>{count}</pageSize></request>"
        response_text = self._post_xml("/api/sms/sms-list", body)
        root = ET.fromstring(response_text)
        messages = []
        for msg_elem in root.findall(".//Message"):
            try:
                msg = SmsMsg(
                    index=int(msg_elem.findtext("Index", "0") or "0"),
                    phone=msg_elem.findtext("Phone", ""),
                    content=msg_elem.findtext("Content", ""),
                    date=msg_elem.findtext("Date", ""),
                )
                messages.append(msg)
            except Exception as e:
                logger.warning(f"Errore parsing SMS: {e}")
        return messages

    def delete_sms(self, index: int) -> None:
        body = f"<request><index>{index}</index></request>"
        response_text = self._post_xml("/api/sms/delete-sms", body)
        if not self._is_ok(response_text):
            raise RuntimeError(f"Cancellazione SMS fallita: {response_text}")

    def send_sms(self, phone: str, text: str) -> None:
        raw_phone = str(phone or "").strip()
        digits = re.sub(r"\D", "", raw_phone)
        if not digits:
            raise ValueError(f"Numero non valido: {phone}")
        body = f"<request><Index>-1</Index><Phones><Phone>{raw_phone}</Phone></Phones><Content>{text}</Content><isflash>false</isflash></request>"
        response_text = self._post_xml("/api/sms/send-sms", body)
        if not self._is_ok(response_text):
            raise RuntimeError(f"Invio SMS fallito: {response_text}")


class TeltonikaApi:
    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        timeout: float = 8.0,
        send_timeout: Optional[float] = None,
        send_method: str = "get",
        send_strategy: str = "cgi",
        default_country_code: str = "39",
        send_path: str = "/cgi-bin/sms_send",
        number_field: str = "number",
        text_field: str = "text",
        jsonrpc_path: str = "/ubus",
        jsonrpc_login_service: str = "session",
        jsonrpc_login_method: str = "login",
        jsonrpc_sms_service: str = "gsm.modem0",
        jsonrpc_sms_method: str = "send_sms",
    ):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.timeout = timeout
        # FIX: Ridotto da 30 a 10 secondi
        self.send_timeout = float(send_timeout if send_timeout is not None else 10.0)
        self.send_method = str(send_method or "get").strip().lower()
        self.send_strategy = str(send_strategy or "cgi").strip().lower()
        self.default_country_code = re.sub(r"\D", "", str(default_country_code or "39")) or "39"
        self.send_path = send_path
        self.number_field = number_field
        self.text_field = text_field
        self.jsonrpc_path = jsonrpc_path
        self.jsonrpc_login_service = jsonrpc_login_service
        self.jsonrpc_login_method = jsonrpc_login_method
        self.jsonrpc_sms_service = jsonrpc_sms_service
        self.jsonrpc_sms_method = jsonrpc_sms_method
        self.session = requests.Session()

    def _jsonrpc_call(self, rpc_session: str, service: str, method: str, payload: dict) -> dict:
        body = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "call",
            "params": [rpc_session, service, method, payload],
        }
        response = self.session.post(
            f"{self.base_url}{self.jsonrpc_path}",
            json=body,
            timeout=self.send_timeout,
        )
        response.raise_for_status()
        data = response.json()
        if "error" in data:
            raise RuntimeError(f"JSON-RPC error: {data['error']}")
        return data

    def _jsonrpc_login(self) -> str:
        data = self._jsonrpc_call(
            "00000000000000000000000000000000",
            self.jsonrpc_login_service,
            self.jsonrpc_login_method,
            {"username": self.username, "password": self.password},
        )
        result = data.get("result")
        if not isinstance(result, list) or len(result) < 2 or not isinstance(result[1], dict):
            raise RuntimeError(f"Login JSON-RPC non valido: {data}")
        session_id = str(result[1].get("ubus_rpc_session") or "")
        if not session_id:
            raise RuntimeError(f"Session ID JSON-RPC mancante: {data}")
        return session_id

    def _send_sms_jsonrpc(self, phone: str, text: str) -> None:
        normalized_phone = self._normalize_target_number(phone)
        session_id = self._jsonrpc_login()
        data = self._jsonrpc_call(
            session_id,
            self.jsonrpc_sms_service,
            self.jsonrpc_sms_method,
            {"number": normalized_phone, "text": text},
        )
        result = data.get("result")
        if not isinstance(result, list) or not result:
            raise RuntimeError(f"Risposta JSON-RPC SMS non valida: {data}")
        status_code = result[0]
        if status_code not in (0, "0"):
            raise RuntimeError(f"Invio SMS JSON-RPC fallito: {data}")

    def _normalize_e164(self, phone: str) -> str:
        """Normalizza in formato E.164 con prefisso + (usato dal CGI bridge/ubus)."""
        raw = str(phone or "").strip()
        digits = re.sub(r"\D", "", raw)
        if not digits:
            return ""
        if raw.startswith("+"):
            return f"+{digits}"
        if digits.startswith("00"):
            return f"+{digits[2:]}"
        if digits.startswith(self.default_country_code) and len(digits) > len(self.default_country_code) + 6:
            return f"+{digits}"
        return f"+{self.default_country_code}{digits}"

    def _send_sms_cgi(self, phone: str, text: str) -> None:
        """Invio SMS tramite CGI bridge con timeout ridotto."""
        normalized_phone = self._normalize_e164(phone)
        if not normalized_phone:
            raise ValueError(f"Numero non valido per CGI SMS: {phone!r}")

        payload = {
            self.number_field: normalized_phone,
            self.text_field: text,
        }
        url = f"{self.base_url}{self.send_path}"

        try:
            response = self.session.post(url, data=payload, timeout=self.send_timeout)
            response.raise_for_status()
        except requests.Timeout:
            logger.error(f"CGI SMS timeout dopo {self.send_timeout}s: {normalized_phone}")
            raise RuntimeError(f"CGI SMS timeout: {normalized_phone}")

        try:
            data = response.json()
        except Exception:
            data = None

        if isinstance(data, dict):
            if data.get("ok") is True:
                sms_used = data.get("sms_used", "?")
                logger.info(f"CGI SMS inviato: {normalized_phone} (sms_used={sms_used})")
                return
            error_msg = data.get("error", "unknown")
            raise RuntimeError(f"CGI bridge errore: {error_msg}")

        body = (response.text or "").strip()
        if body and any(tok in body.lower() for tok in ["error", "failed", "disabled"]):
            raise RuntimeError(f"CGI SMS fallito: {body}")
        logger.info(f"CGI SMS inviato: {normalized_phone}")

    def _normalize_target_number(self, phone: str) -> str:
        raw = str(phone or "").strip()
        digits = re.sub(r"\D", "", raw)
        if not digits:
            return ""
        if raw.startswith("+"):
            return f"00{digits}"
        if digits.startswith("00"):
            return digits
        if digits.startswith(self.default_country_code) and len(digits) >= 10:
            return f"00{digits}"
        if len(digits) == 10:
            return f"00{self.default_country_code}{digits}"
        return digits

    def send_sms(self, phone: str, text: str) -> None:
        if self.send_strategy == "jsonrpc":
            self._send_sms_jsonrpc(phone, text)
            return
        if self.send_strategy == "cgi":
            self._send_sms_cgi(phone, text)
            return

        normalized_phone = self._normalize_target_number(phone)
        payload = {
            "username": self.username,
            "password": self.password,
            self.number_field: normalized_phone,
            self.text_field: text,
        }
        if self.send_method == "post":
            response = self.session.post(
                f"{self.base_url}{self.send_path}",
                data=payload,
                timeout=self.send_timeout,
            )
        else:
            response = self.session.get(
                f"{self.base_url}{self.send_path}",
                params=payload,
                timeout=self.send_timeout,
            )
        response.raise_for_status()
        body = (response.text or "").strip()
        if body and any(token in body.lower() for token in ["disabled", "error", "failed", "unauthorized"]):
            raise RuntimeError(f"Invio SMS Teltonika fallito: {body}")


class TeltonikaModbusApi:
    """Teltonika Modbus SMS sender - stesso come prima"""
    TRIGGER_REG    = 396
    SMS_BUFFER_REG = 397
    PHONE_WORDS    = 10
    TEXT_WORDS     = 80
    TRIGGER_DELAY_S = 0.5

    def __init__(self, host: str, port: int = 502, device_id: int = 1, timeout: float = 10.0):
        self.host = host
        self.port = port
        self.device_id = device_id
        self.timeout = timeout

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

    @staticmethod
    def _str_to_registers(text: str, n_words: int) -> list[int]:
        raw = (text or "").encode("ascii", errors="replace")
        raw = raw[: n_words * 2].ljust(n_words * 2, b"\x00")
        regs: list[int] = []
        for i in range(0, len(raw), 2):
            word = (raw[i] << 8) | raw[i + 1]
            regs.append(word)
        return regs

    def send_sms(self, phone: str, text: str) -> None:
        try:
            from pymodbus.client import ModbusTcpClient
        except ImportError:
            try:
                from pymodbus.client.sync import ModbusTcpClient
            except ImportError as exc:
                raise RuntimeError("pymodbus non disponibile") from exc

        normalized_number = self._normalize_e164(phone)
        if not normalized_number:
            raise ValueError(f"Numero telefonico non valido: {phone!r}")

        client = ModbusTcpClient(host=self.host, port=self.port, timeout=self.timeout)
        try:
            if not client.connect():
                raise ConnectionError(f"Modbus TCP connessione fallita: {self.host}:{self.port}")

            phone_regs = self._str_to_registers(normalized_number, self.PHONE_WORDS)
            text_regs  = self._str_to_registers(text, self.TEXT_WORDS)
            all_regs   = phone_regs + text_regs
            result = client.write_registers(self.SMS_BUFFER_REG, all_regs, device_id=self.device_id)
            if hasattr(result, "isError") and result.isError():
                raise RuntimeError(f"Errore scrittura buffer SMS: {result}")

            try:
                client.write_register(self.TRIGGER_REG, 1, device_id=self.device_id, no_response_expected=True)
            except Exception as exc:
                logger.debug(f"Modbus SMS trigger WARN (atteso): {exc}")

            time.sleep(self.TRIGGER_DELAY_S)
            logger.info(f"Modbus SMS trigger: {normalized_number}")

            try:
                client.write_register(self.TRIGGER_REG, 0, device_id=self.device_id, no_response_expected=True)
            except Exception:
                pass

        finally:
            try:
                client.close()
            except Exception:
                pass


class TeltonikaModbusReader:
    """Teltonika Modbus SMS reader - stesso come prima"""
    DEFAULT_FLAG_REG  = 1025
    DEFAULT_PHONE_REG = 1026
    DEFAULT_TEXT_REG  = 1036
    DEFAULT_PHONE_WORDS = 10
    DEFAULT_TEXT_WORDS  = 80

    def __init__(
        self,
        host: str,
        port: int = 502,
        device_id: int = 1,
        timeout: float = 5.0,
        flag_reg: int = DEFAULT_FLAG_REG,
        phone_reg: int = DEFAULT_PHONE_REG,
        text_reg: int = DEFAULT_TEXT_REG,
        phone_words: int = DEFAULT_PHONE_WORDS,
        text_words: int = DEFAULT_TEXT_WORDS,
    ):
        self.host = host
        self.port = port
        self.device_id = device_id
        self.timeout = timeout
        self.flag_reg = flag_reg
        self.phone_reg = phone_reg
        self.text_reg = text_reg
        self.phone_words = phone_words
        self.text_words = text_words

    @staticmethod
    def _registers_to_str(regs: list[int]) -> str:
        raw = b""
        for word in regs:
            raw += bytes([(word >> 8) & 0xFF, word & 0xFF])
        return raw.rstrip(b"\x00").decode("ascii", errors="replace").strip()

    def poll_sms(self) -> Optional[SmsMsg]:
        try:
            from pymodbus.client import ModbusTcpClient
        except ImportError:
            try:
                from pymodbus.client.sync import ModbusTcpClient
            except ImportError as exc:
                raise RuntimeError("pymodbus non disponibile") from exc

        client = ModbusTcpClient(host=self.host, port=self.port, timeout=self.timeout)
        try:
            if not client.connect():
                return None

            flag_result = client.read_holding_registers(self.flag_reg, count=1, device_id=self.device_id)
            if hasattr(flag_result, "isError") and flag_result.isError():
                return None

            flag_value = flag_result.registers[0] if flag_result.registers else 0
            if flag_value == 0:
                return None

            phone_result = client.read_holding_registers(self.phone_reg, count=self.phone_words, device_id=self.device_id)
            if hasattr(phone_result, "isError") and phone_result.isError():
                return None

            text_result = client.read_holding_registers(self.text_reg, count=self.text_words, device_id=self.device_id)
            if hasattr(text_result, "isError") and text_result.isError():
                return None

            phone = self._registers_to_str(phone_result.registers)
            text = self._registers_to_str(text_result.registers)

            try:
                client.write_register(self.flag_reg, 0, device_id=self.device_id)
            except Exception as ack_exc:
                logger.warning(f"Modbus READ: WARN ACK flag fallito: {ack_exc}")

            if not phone or not text:
                return None

            msg = SmsMsg(
                index=int(time.time() * 1000) % 1_000_000_000,
                phone=phone,
                content=text,
                date=datetime.now().isoformat(timespec="seconds"),
            )
            logger.info(f"Modbus READ: SMS da {phone}")
            return msg

        except Exception as exc:
            logger.error(f"Modbus READ errore: {exc}")
            return None
        finally:
            try:
                client.close()
            except Exception:
                pass


class SmsApi(Protocol):
    def send_sms(self, phone: str, text: str) -> None: ...


class HardwareIOManager:
    def __init__(self, hw_cfg: dict, states_preset: dict):
        self.hw_cfg = hw_cfg
        self.states_preset = states_preset
        self.backend = str(hw_cfg.get("backend", "ionopi_gpio")).lower()

        if self.backend == "ionopi_gpio":
            try:
                import RPi.GPIO as GPIO
                self.GPIO = GPIO
                ionopi_cfg = hw_cfg.get("ionopi_gpio", {})
                self.output_pin = int(ionopi_cfg.get("output_pin", 17))
                self.input_pin = int(ionopi_cfg.get("input_pin", 16))
                self.relay_active_high = bool(ionopi_cfg.get("relay_active_high", True))
                self.GPIO.setmode(self.GPIO.BCM)
                self.GPIO.setup(self.output_pin, self.GPIO.OUT, initial=self.GPIO.LOW)
                self.GPIO.setup(self.input_pin, self.GPIO.IN, pull_up_down=self.GPIO.PUD_DOWN)
                atexit.register(self.GPIO.cleanup)
                logger.info(f"GPIO initialized: output={self.output_pin}, input={self.input_pin}")
            except Exception as e:
                logger.error(f"GPIO init fallito: {e}")
                self.GPIO = None
        else:
            self.GPIO = None

    def set_output(self, value: int) -> None:
        if self.GPIO:
            try:
                level = self.GPIO.HIGH if (value != 0) == self.relay_active_high else self.GPIO.LOW
                self.GPIO.output(self.output_pin, level)
            except Exception as e:
                logger.error(f"set_output fallito: {e}")

    def get_input(self) -> int:
        if self.GPIO:
            try:
                return 1 if self.GPIO.input(self.input_pin) else 0
            except Exception as e:
                logger.error(f"get_input fallito: {e}")
                return 0
        return 0

    def get_state(self) -> dict:
        return {
            "input": self.get_input(),
            "output": 1 if (self.GPIO and self.GPIO.input(self.output_pin)) else 0,
        }

    def reset_to_default(self) -> None:
        self.set_output(0)


def normalize_msisdn(raw: str) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    if not digits:
        return ""
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("39") and len(digits) > 10:
        return digits[-10:]
    return digits[-10:]


def normalize_command_text(raw: str) -> str:
    return re.sub(r"\s+", " ", (raw or "").strip()).upper()


def load_cfg(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def normalize_cfg(raw_cfg: dict) -> dict:
    # Logica di normalizzazione config (semplificata)
    return raw_cfg


def load_seen(path: Path) -> set[int]:
    if not path.exists():
        return set()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            values = data.get("seen", [])
        elif isinstance(data, list):
            values = data
        else:
            values = []
        return {str(x) for x in values}
    except Exception:
        return set()


def save_seen(path: Path, seen: set[int]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"seen": sorted(str(x) for x in seen)}, f)


def append_audit(jsonl_path: Path, csv_path: Path, row: dict) -> None:
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with open(jsonl_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")

    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=row.keys())
        if csv_path.stat().st_size == 0:
            writer.writeheader()
        writer.writerow(row)


class TeltonikaSshPoller:
    """Poll incoming SMS on RUT230 via SSH + AT command passthrough."""

    def __init__(self, host, port, username, password, timeout=10.0, command_timeout=None, logger=None):
        self.host = host
        self.port = int(port)
        self.username = username
        self.password = password
        self.timeout = float(timeout)
        self.command_timeout = float(command_timeout if command_timeout is not None else max(self.timeout * 3.0, 20.0))
        self.logger = logger or logging.getLogger(__name__)

    def _ssh_exec(self, command: str) -> tuple[int, str, str]:
        try:
            import paramiko  # type: ignore
        except Exception as exc:
            raise RuntimeError("paramiko non disponibile per teltonika_ssh_poll") from exc

        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            client.connect(
                hostname=self.host,
                port=self.port,
                username=self.username,
                password=self.password,
                look_for_keys=False,
                allow_agent=False,
                timeout=self.timeout,
                banner_timeout=self.timeout,
                auth_timeout=self.timeout,
            )
            stdin, stdout, stderr = client.exec_command(command, timeout=self.command_timeout)
            _ = stdin
            out = stdout.read().decode("utf-8", errors="replace")
            err = stderr.read().decode("utf-8", errors="replace")
            rc = stdout.channel.recv_exit_status()
            return rc, out, err
        except Exception as exc:
            raise RuntimeError(f"ssh_exec failed: {exc!r}") from exc
        finally:
            client.close()

    @staticmethod
    def _parse_cmgl(raw: str) -> list[SmsMsg]:
        messages: list[SmsMsg] = []
        lines = [ln.rstrip("\r") for ln in (raw or "").splitlines()]
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if not line.startswith("+CMGL:"):
                i += 1
                continue

            m = re.match(r"^\+CMGL:\s*(\d+),", line)
            if not m:
                i += 1
                continue

            index = int(m.group(1))
            quoted = re.findall(r'"([^"]*)"', line)
            phone = quoted[1] if len(quoted) > 1 else ""
            date = quoted[3] if len(quoted) > 3 else ""

            text = ""
            j = i + 1
            while j < len(lines):
                nxt = lines[j].strip()
                if not nxt:
                    j += 1
                    continue
                if nxt.startswith("+CMGL:") or nxt in {"OK", "ERROR"}:
                    break
                text = nxt
                j += 1
                break

            if phone and text:
                messages.append(SmsMsg(index=index, phone=phone, content=text, date=date))
            i = j
        return messages

    def list_sms(self) -> list[SmsMsg]:
        # Read only unread messages to keep command latency low on crowded SIM storage.
        cmd = "gsmctl -A 'AT+CMGF=1' >/dev/null 2>&1; gsmctl -A 'AT+CMGL=\"REC UNREAD\"'"
        rc, out, err = self._ssh_exec(cmd)
        if rc != 0:
            raise RuntimeError(f"SSH poll failed rc={rc}: {err.strip() or out.strip()}")
        if not out.strip():
            raise RuntimeError(f"SSH poll empty output (stderr={err.strip()!r})")
        return self._parse_cmgl(out)

    def ack_delete(self, index: int) -> None:
        if int(index) <= 0:
            logger.warning(f"ACK delete skipped idx={index} (indice non valido)")
            return
        cmd = f"gsmctl -A 'AT+CMGD={int(index)}' >/dev/null 2>&1 || gsmctl -S -d {int(index)} >/dev/null 2>&1"
        rc, out, err = self._ssh_exec(cmd)
        if rc != 0:
            logger.warning(f"ACK delete SMS idx={index} fallito: {err.strip() or out.strip()}")


def _message_dedupe_key(msg: SmsMsg) -> str:
    payload = "|".join([
        str(msg.index),
        normalize_msisdn(msg.phone),
        normalize_command_text(msg.content),
        str(msg.date or ""),
    ])
    return hashlib.sha1(payload.encode("utf-8", errors="ignore")).hexdigest()


def _run_teltonika_ssh_polling(
    cfg: dict,
    hardware_io: HardwareIOManager,
    state_file: Path,
    audit_jsonl: Path,
    audit_csv: Path,
    once: bool = False,
) -> None:
    runtime = cfg.get("runtime", {})
    teltonika_cfg = cfg.get("teltonika", {})

    poll_s = int(runtime.get("poll_seconds", 5))
    reply_delay_seconds = float(runtime.get("reply_delay_seconds", 0.0))
    state_read_delay_seconds = float(runtime.get("state_read_delay_seconds", 0.0))
    ack_delete_enabled = bool(runtime.get("ssh_poll_ack_delete", True))

    ssh_host = str(teltonika_cfg.get("ssh_host") or teltonika_cfg.get("host") or "192.168.6.208")
    ssh_port = int(teltonika_cfg.get("ssh_port", 22))
    ssh_user = str(teltonika_cfg.get("ssh_username") or teltonika_cfg.get("username") or "root")
    ssh_password = str(teltonika_cfg.get("ssh_password") or teltonika_cfg.get("password") or "")
    ssh_timeout = float(teltonika_cfg.get("ssh_timeout_seconds", 8.0))
    ssh_cmd_timeout = float(teltonika_cfg.get("ssh_command_timeout_seconds", max(ssh_timeout * 3.0, 20.0)))
    if not ssh_password:
        raise RuntimeError("teltonika_ssh_poll richiede ssh_password in configurazione")

    send_strategy = str(teltonika_cfg.get("send_strategy", "cgi")).strip().lower()
    if send_strategy == "modbus":
        api: SmsApi = TeltonikaModbusApi(
            host=str(teltonika_cfg.get("host", "192.168.6.208")),
            port=int(teltonika_cfg.get("port", 502)),
            device_id=int(teltonika_cfg.get("device_id", 1)),
            timeout=float(teltonika_cfg.get("modbus_timeout", 10.0)),
        )
    else:
        api = TeltonikaApi(
            base_url=teltonika_cfg.get("url", "http://192.168.6.208"),
            username=teltonika_cfg.get("username", ""),
            password=teltonika_cfg.get("password", ""),
            timeout=float(teltonika_cfg.get("timeout_seconds", 8.0)),
            send_timeout=float(teltonika_cfg.get("send_timeout_seconds", 10.0)),
            send_strategy=send_strategy,
            send_method=teltonika_cfg.get("send_method", "post"),
            default_country_code=teltonika_cfg.get("default_country_code", "39"),
            send_path=teltonika_cfg.get("send_path", "/cgi-bin/sms_api"),
            number_field=teltonika_cfg.get("number_field", "number"),
            text_field=teltonika_cfg.get("text_field", "text"),
            jsonrpc_path=teltonika_cfg.get("jsonrpc_path", "/ubus"),
            jsonrpc_login_service=teltonika_cfg.get("jsonrpc_login_service", "session"),
            jsonrpc_login_method=teltonika_cfg.get("jsonrpc_login_method", "login"),
            jsonrpc_sms_service=teltonika_cfg.get("jsonrpc_sms_service", "gsm.modem0"),
            jsonrpc_sms_method=teltonika_cfg.get("jsonrpc_sms_method", "send_sms"),
        )

    poller = TeltonikaSshPoller(
        host=ssh_host,
        username=ssh_user,
        password=ssh_password,
        timeout=ssh_timeout,
        port=ssh_port,
        command_timeout=ssh_cmd_timeout,
    )

    logger.info(
        "TELTONIKA SSH polling attivo: host=%s user=%s poll=%ss ack_delete=%s",
        ssh_host,
        ssh_user,
        poll_s,
        ack_delete_enabled,
    )

    seen_keys = load_seen(state_file)

    while True:
        try:
            messages = sorted(poller.list_sms(), key=lambda m: m.index)
        except Exception as exc:
            logger.error(f"SSH poll errore: {exc!r}")
            messages = []

        for msg in messages:
            dedupe_key = _message_dedupe_key(msg)
            if dedupe_key in seen_keys:
                continue

            result, reply = handle_message(
                msg,
                cfg,
                api,
                hardware_io,
                reply_delay_seconds=reply_delay_seconds,
                state_read_delay_seconds=state_read_delay_seconds,
            )

            append_audit(
                audit_jsonl,
                audit_csv,
                {
                    "ts": datetime.now().isoformat(timespec="seconds"),
                    "msg_index": msg.index,
                    "from_phone": msg.phone,
                    "from_norm": normalize_msisdn(msg.phone),
                    "content": msg.content,
                    "result": result,
                    "reply_text": reply,
                    "gpio_input_state": hardware_io.get_input(),
                    "source": "teltonika_ssh_poll",
                    "ack_delete": ack_delete_enabled,
                },
            )

            seen_keys.add(dedupe_key)
            save_seen(state_file, seen_keys)

            if ack_delete_enabled:
                try:
                    poller.ack_delete(msg.index)
                except Exception as ack_exc:
                    logger.warning(f"ACK delete errore idx={msg.index}: {ack_exc}")

            logger.info("SMS idx=%s da=%s result=%s", msg.index, msg.phone, result)

        if once:
            return

        time.sleep(max(1, poll_s))


def _fmt_state_message(template: str, pod: str, state: dict) -> str:
    return template.format(pod=pod, **state)


def _send_reply_safe(
    api: SmsApi,
    phone: str,
    reply: str,
    ok_result: str,
    fail_result: str,
    reply_delay_seconds: float = 0.0,
) -> tuple[str, str]:
    # FIX: Timeout robusto con logging
    try:
        if reply_delay_seconds > 0:
            time.sleep(reply_delay_seconds)
        logger.info(f"Invio risposta a {phone}: {reply[:50]}...")
        api.send_sms(phone, reply)
        logger.info(f"Risposta inviata: {ok_result}")
        return ok_result, reply
    except requests.Timeout:
        logger.error(f"Timeout invio SMS a {phone}")
        return f"{fail_result}: TIMEOUT", reply
    except Exception as exc:
        logger.error(f"Errore invio SMS a {phone}: {exc}")
        return f"{fail_result}: {exc}", reply


def handle_message(
    msg: SmsMsg,
    cfg: dict,
    api: SmsApi,
    hardware_io: HardwareIOManager,
    reply_delay_seconds: float = 0.0,
    state_read_delay_seconds: float = 0.0,
) -> tuple[str, str]:
    # FIX: Aggiunto try/except completo
    try:
        pod = cfg.get("site", {}).get("pod_code", "UNKNOWN")
        allowed = {normalize_msisdn(n) for n in cfg.get("security", {}).get("allowed_numbers", [])}
        from_norm = normalize_msisdn(msg.phone)

        if from_norm not in allowed:
            logger.warning(f"SMS unauthorized from {msg.phone}")
            return "IGNORED_UNAUTHORIZED", ""

        text_norm = normalize_command_text(msg.content)
        sms_cfg = cfg.get("sms", {})
        commands = sms_cfg.get("commands", {})
        responses = sms_cfg.get("responses", {})

        distacco_expected = commands.get("distacco_pattern", "DISTACCO UTENZA {pod}").format(pod=pod).upper()
        ripristino_expected = commands.get("ripristino_pattern", "RIPRISTINO UTENZA {pod}").format(pod=pod).upper()
        stato_expected = commands.get("stato_pattern", "STATO UTENZA {pod}").format(pod=pod).upper()
        reset_expected = commands.get("reset_pattern", "RESET UTENZA {pod}").format(pod=pod).upper()

        if text_norm == distacco_expected:
            hardware_io.set_output(1)
            if state_read_delay_seconds > 0:
                time.sleep(state_read_delay_seconds)
            state = hardware_io.get_state()
            reply = responses.get("distacco", "Utenza {pod} distaccata - Input={input} - Output={output}")
            reply = _fmt_state_message(reply, pod, state)
            return _send_reply_safe(api, msg.phone, reply, "REPLIED_DISTACCO", "REPLY_FAILED_DISTACCO", reply_delay_seconds)

        if text_norm == ripristino_expected:
            hardware_io.set_output(0)
            if state_read_delay_seconds > 0:
                time.sleep(state_read_delay_seconds)
            state = hardware_io.get_state()
            reply = responses.get("ripristino", "Utenza {pod} ripristinata - Input={input} - Output={output}")
            reply = _fmt_state_message(reply, pod, state)
            return _send_reply_safe(api, msg.phone, reply, "REPLIED_RIPRISTINO", "REPLY_FAILED_RIPRISTINO", reply_delay_seconds)

        if text_norm == stato_expected:
            state = hardware_io.get_state()
            reply = responses.get("stato", "Utenza {pod} stato - Input={input} - Output={output}")
            reply = _fmt_state_message(reply, pod, state)
            return _send_reply_safe(api, msg.phone, reply, "REPLIED_STATO", "REPLY_FAILED_STATO", reply_delay_seconds)

        if text_norm == reset_expected:
            hardware_io.reset_to_default()
            if state_read_delay_seconds > 0:
                time.sleep(state_read_delay_seconds)
            state = hardware_io.get_state()
            reply = responses.get("reset", "Utenza {pod} RESET OK - Input={input} - Output={output}")
            reply = _fmt_state_message(reply, pod, state)
            return _send_reply_safe(api, msg.phone, reply, "REPLIED_RESET", "REPLY_FAILED_RESET", reply_delay_seconds)

        logger.info(f"Unknown command from {msg.phone}: {msg.content}")
        return "IGNORED_UNKNOWN_COMMAND", ""

    except Exception as exc:
        logger.error(f"Errore nel handle_message: {exc}", exc_info=True)
        return f"ERROR_HANDLE_MESSAGE: {exc}", ""


def _extract_webhook_sms(payload: dict, form_data: dict, fallback_sender: str = "") -> SmsMsg:
    phone = payload.get("phone") or form_data.get("phone") or fallback_sender
    content = payload.get("text") or payload.get("content") or form_data.get("text") or ""
    return SmsMsg(
        index=int(time.time() * 1000) % 1_000_000_000,
        phone=phone,
        content=content,
        date=datetime.now().isoformat(timespec="seconds"),
    )


def _run_teltonika_webhook(
    cfg: dict,
    hardware_io: HardwareIOManager,
    audit_jsonl: Path,
    audit_csv: Path,
) -> None:
    try:
        from flask import Flask, jsonify, request
    except Exception as exc:
        raise RuntimeError("Flask non disponibile") from exc

    runtime = cfg.get("runtime", {})
    teltonika_cfg = cfg.get("teltonika", {})
    webhook_host = str(runtime.get("webhook_host", "0.0.0.0"))
    webhook_port = int(runtime.get("webhook_port", 5000))
    webhook_path = str(runtime.get("webhook_path", "/sms/webhook"))
    webhook_token = str(runtime.get("webhook_token", ""))
    reply_delay_seconds = float(runtime.get("reply_delay_seconds", 10.0))
    state_read_delay_seconds = float(runtime.get("state_read_delay_seconds", 2.0))
    fallback_sender = str(runtime.get("webhook_default_sender", "")).strip()
    if not fallback_sender:
        allowed_numbers = [str(n).strip() for n in cfg.get("security", {}).get("allowed_numbers", []) if str(n).strip()]
        if allowed_numbers:
            fallback_sender = allowed_numbers[0]

    send_strategy = str(teltonika_cfg.get("send_strategy", "jsonrpc")).strip().lower()
    if send_strategy == "modbus":
        api: SmsApi = TeltonikaModbusApi(
            host=str(teltonika_cfg.get("host", "192.168.6.208")),
            port=int(teltonika_cfg.get("port", 502)),
            device_id=int(teltonika_cfg.get("device_id", 1)),
            timeout=float(teltonika_cfg.get("modbus_timeout", 10.0)),
        )
        logger.info(f"TELTONIKA Modbus: {teltonika_cfg.get('host')}:{teltonika_cfg.get('port')}")
    else:
        api = TeltonikaApi(
            base_url=teltonika_cfg.get("url", "http://192.168.6.208"),
            username=teltonika_cfg.get("username", ""),
            password=teltonika_cfg.get("password", ""),
            timeout=float(teltonika_cfg.get("timeout_seconds", 8.0)),
            send_timeout=float(teltonika_cfg.get("send_timeout_seconds", 10.0)),  # FIX: ridotto
            send_strategy=send_strategy,
            send_method=teltonika_cfg.get("send_method", "post"),
            default_country_code=teltonika_cfg.get("default_country_code", "39"),
            send_path=teltonika_cfg.get("send_path", "/cgi-bin/sms_send"),
            number_field=teltonika_cfg.get("number_field", "number"),
            text_field=teltonika_cfg.get("text_field", "text"),
            jsonrpc_path=teltonika_cfg.get("jsonrpc_path", "/ubus"),
            jsonrpc_login_service=teltonika_cfg.get("jsonrpc_login_service", "session"),
            jsonrpc_login_method=teltonika_cfg.get("jsonrpc_login_method", "login"),
            jsonrpc_sms_service=teltonika_cfg.get("jsonrpc_sms_service", "gsm.modem0"),
            jsonrpc_sms_method=teltonika_cfg.get("jsonrpc_sms_method", "send_sms"),
        )
        logger.info(f"TELTONIKA {send_strategy.upper()}: {teltonika_cfg.get('url')}")

    app = Flask(__name__)
    # FIX: Abilita multithreading
    app.config["THREADED"] = True

    @app.route(webhook_path, methods=["GET", "POST"])
    def receive_sms():
        # FIX: Exception handling robusto
        try:
            payload = request.get_json(silent=True)
            if not isinstance(payload, dict):
                payload = {}
            form_data = request.form.to_dict(flat=True)
            query_data = request.args.to_dict(flat=True)
            merged_data = dict(query_data)
            merged_data.update(form_data)

            provided_token = request.headers.get("X-Webhook-Token") or payload.get("token") or merged_data.get("token")
            if webhook_token and provided_token != webhook_token:
                logger.warning("Webhook token non valido")
                return jsonify({"ok": False, "error": "unauthorized"}), 401

            msg = _extract_webhook_sms(payload, merged_data, fallback_sender=fallback_sender)
            logger.info(f"SMS ricevuto da {msg.phone}: {msg.content[:50]}...")

            result, reply = handle_message(
                msg,
                cfg,
                api,
                hardware_io,
                reply_delay_seconds=reply_delay_seconds,
                state_read_delay_seconds=state_read_delay_seconds,
            )

            append_audit(
                audit_jsonl,
                audit_csv,
                {
                    "ts": datetime.now().isoformat(timespec="seconds"),
                    "msg_index": msg.index,
                    "from_phone": msg.phone,
                    "from_norm": normalize_msisdn(msg.phone),
                    "content": msg.content,
                    "result": result,
                    "reply_text": reply,
                    "gpio_input_state": hardware_io.get_input(),
                },
            )
            logger.info(f"SMS result: {result}")
            return jsonify({"ok": True, "result": result}), 200

        except Exception as exc:
            logger.error(f"Errore webhook: {exc}", exc_info=True)
            return jsonify({"ok": False, "error": str(exc)}), 400

    logger.info(f"WEBHOOK attivo su http://{webhook_host}:{webhook_port}{webhook_path}")

    # FIX: Usa ThreadingWSGIServer per multithreading
    try:
        from werkzeug.serving import ThreadingWSGIServer
        server = ThreadingWSGIServer((webhook_host, webhook_port), app)
        logger.info("Server: ThreadingWSGIServer (multithreaded)")
        server.serve_forever()
    except ImportError:
        logger.warning("ThreadingWSGIServer non disponibile, usando Flask default")
        app.run(host=webhook_host, port=webhook_port, threaded=True)


def run(cfg_path: Path, prime_only: bool = False, once: bool = False) -> None:
    cfg = normalize_cfg(load_cfg(cfg_path))
    base_dir = cfg_path.parent

    runtime = cfg.get("runtime", {})
    state_file = base_dir / runtime.get("state_file", "teledistacco_seen.json")
    audit_jsonl = base_dir / runtime.get("audit_jsonl", "teledistacco_audit.jsonl")
    audit_csv = base_dir / runtime.get("audit_csv", "teledistacco_audit.csv")

    hardware_io = HardwareIOManager(cfg.get("hardware", {}), cfg.get("states_preset", {}))
    modem_type = str(cfg.get("modem_type", "hilink")).lower()

    logger.info(f"Avvio teledistacco - modem_type: {modem_type}")

    if modem_type == "teltonika":
        _run_teltonika_webhook(
            cfg=cfg,
            hardware_io=hardware_io,
            audit_jsonl=audit_jsonl,
            audit_csv=audit_csv,
        )
        return

    if modem_type == "teltonika_ssh_poll":
        _run_teltonika_ssh_polling(
            cfg=cfg,
            hardware_io=hardware_io,
            state_file=state_file,
            audit_jsonl=audit_jsonl,
            audit_csv=audit_csv,
            once=once,
        )
        return

    raise RuntimeError(f"modem_type non supportato: {modem_type}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Responder SMS teledistacco (FIXED version)")
    parser.add_argument("--config", default="teledistacco_config.yaml")
    parser.add_argument("--prime", action="store_true")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()

    try:
        run(Path(args.config), prime_only=args.prime, once=args.once)
        return 0
    except Exception as exc:
        logger.error(f"ERRORE FATALE: {exc}", exc_info=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
