import argparse
import atexit
import csv
import json
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional, Protocol

import requests
import yaml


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

    def list_inbox(self, count: int = 20) -> list[SmsMsg]:
        body = f"""<?xml version=\"1.0\" encoding=\"UTF-8\"?>
<request>
  <PageIndex>1</PageIndex>
  <ReadCount>{count}</ReadCount>
  <BoxType>1</BoxType>
  <SortType>0</SortType>
  <Ascending>0</Ascending>
  <UnreadPreferred>1</UnreadPreferred>
</request>"""
        xml_text = self._post_xml("/api/sms/sms-list", body)
        root = ET.fromstring(xml_text)
        items: list[SmsMsg] = []
        for m in root.findall(".//Message"):
            items.append(
                SmsMsg(
                    index=int(m.findtext("Index", "0")),
                    phone=m.findtext("Phone", ""),
                    content=m.findtext("Content", ""),
                    date=m.findtext("Date", ""),
                )
            )
        return items

    def send_sms(self, phone: str, text: str) -> None:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        body = f"""<?xml version=\"1.0\" encoding=\"UTF-8\"?>
<request>
  <Index>-1</Index>
  <Phones><Phone>{phone}</Phone></Phones>
  <Sca></Sca>
  <Content>{text}</Content>
  <Length>{len(text)}</Length>
  <Reserved>1</Reserved>
  <Date>{now}</Date>
</request>"""
        result = self._post_xml("/api/sms/send-sms", body)
        if not self._is_ok(result):
            raise RuntimeError(f"Invio SMS fallito: {result}")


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
        self.send_timeout = float(send_timeout if send_timeout is not None else timeout)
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
        """
        Invio SMS tramite CGI bridge installato sul router Teltonika.
        Il CGI bridge chiama internamente ubus → mobifd → modem (bypassa gsmctl).
        Endpoint: POST /cgi-bin/sms_send con number=+39... e text=...
        Risposta attesa: {"ok":true,"sms_used":N} oppure {"ok":false,"error":"..."}
        """
        normalized_phone = self._normalize_e164(phone)
        if not normalized_phone:
            raise ValueError(f"Numero non valido per CGI SMS: {phone!r}")

        payload = {
            self.number_field: normalized_phone,
            self.text_field: text,
        }
        url = f"{self.base_url}{self.send_path}"
        response = self.session.post(url, data=payload, timeout=self.send_timeout)
        response.raise_for_status()

        # Parse JSON response from CGI bridge
        try:
            data = response.json()
        except Exception:
            data = None

        if isinstance(data, dict):
            if data.get("ok") is True:
                sms_used = data.get("sms_used", "?")
                print(f"CGI SMS inviato: {normalized_phone} (sms_used={sms_used})")
                return
            error_msg = data.get("error", "unknown")
            raise RuntimeError(f"CGI bridge errore: {error_msg} (raw: {data})")

        # Fallback: check raw text for error tokens
        body = (response.text or "").strip()
        if body and any(tok in body.lower() for tok in ["error", "failed", "disabled"]):
            raise RuntimeError(f"CGI SMS fallito: {body}")
        print(f"CGI SMS inviato (no JSON): {normalized_phone}")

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

        # Fallback generico HTTP (legacy)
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
    """
    Sends SMS via Modbus TCP registers on Teltonika RUT240.

    Mappa registri ufficiale (indirizzi PDU 0-based, FC16 write_registers):
      396          uint16  Trigger invio — scrivi 1 per inviare l'SMS caricato
      397 .. 406   String  Buffer numero  — 10 registri (20 byte ASCII), es. +393427922612
      407 .. 486   String  Buffer testo   — 80 registri (160 byte ASCII)

    Sequenza corretta: scrivi numero → scrivi testo → scrivi trigger=1 → attendi → reset trigger=0
    Formato numero atteso dal firmware: E.164 con prefisso '+' (es. +393427922612)
    """

    TRIGGER_REG    = 396
    SMS_BUFFER_REG = 397   # blocco unico 90 reg: 10 numero + 80 testo (scrittura in un'unica FC16)
    PHONE_WORDS    = 10    # registri 397-406 (20 byte ASCII, formato +39...)
    TEXT_WORDS     = 80    # registri 407-486 (160 byte ASCII)
    TRIGGER_DELAY_S = 0.5  # margine per il buffer del modem GSM

    def __init__(self, host: str, port: int = 502, device_id: int = 1, timeout: float = 10.0):
        self.host = host
        self.port = port
        self.device_id = device_id
        self.timeout = timeout

    @staticmethod
    def _normalize_e164(phone: str, default_country: str = "39") -> str:
        """
        Normalizza il numero in formato E.164 con prefisso '+' come atteso dal firmware Teltonika.
        Esempi:
          +393427922612  -> +393427922612  (già corretto)
          0039342...     -> +39342...
          3427922612     -> +393427922612  (10 cifre italiane)
        """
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
        # numero locale senza prefisso paese
        return f"+{default_country}{digits}"

    @staticmethod
    def _str_to_registers(text: str, n_words: int) -> list[int]:
        """Codifica stringa ASCII in registri big-endian (MSB = primo carattere), zero-padded."""
        raw = (text or "").encode("ascii", errors="replace")
        raw = raw[: n_words * 2].ljust(n_words * 2, b"\x00")
        regs: list[int] = []
        for i in range(0, len(raw), 2):
            word = (raw[i] << 8) | raw[i + 1]
            regs.append(word)
        return regs

    def send_sms(self, phone: str, text: str) -> None:
        try:
            from pymodbus.client import ModbusTcpClient  # pymodbus >= 3.x
        except ImportError:
            try:
                from pymodbus.client.sync import ModbusTcpClient  # pymodbus 2.x
            except ImportError as exc:
                raise RuntimeError("pymodbus non disponibile: installa pymodbus nel requirements") from exc

        # Formato E.164 richiesto dal firmware Teltonika (es. +393427922612)
        normalized_number = self._normalize_e164(phone)
        if not normalized_number:
            raise ValueError(f"Numero telefonico non valido per Modbus SMS: {phone!r}")

        client = ModbusTcpClient(host=self.host, port=self.port, timeout=self.timeout)
        try:
            if not client.connect():
                raise ConnectionError(
                    f"Modbus TCP connessione fallita: {self.host}:{self.port} (timeout={self.timeout}s)"
                )

            # Write SMS buffer as single block (90 registers: 10 phone + 80 text)
            # Starting address 397 — must be written in ONE write_registers call
            phone_regs = self._str_to_registers(normalized_number, self.PHONE_WORDS)
            text_regs  = self._str_to_registers(text, self.TEXT_WORDS)
            all_regs   = phone_regs + text_regs
            result = client.write_registers(self.SMS_BUFFER_REG, all_regs, device_id=self.device_id)
            if hasattr(result, "isError") and result.isError():
                raise RuntimeError(f"Errore scrittura buffer SMS (reg {self.SMS_BUFFER_REG}, count={len(all_regs)}): {result}")

            # Fire trigger — no_response_expected perche il firmware Teltonika
            # processa l'SMS fisicamente e non risponde entro il timeout Modbus
            try:
                client.write_register(self.TRIGGER_REG, 1, device_id=self.device_id, no_response_expected=True)
            except Exception as exc:
                # ModbusIOException sul trigger e atteso: il modem sta gia inviando
                print(f"Modbus SMS: trigger WARN (atteso, modem occupato): {exc}")

            time.sleep(self.TRIGGER_DELAY_S)
            print(f"Modbus SMS: trigger inviato, numero={normalized_number!r}, attesa post-trigger {self.TRIGGER_DELAY_S}s")

            # Reset trigger (non-critical)
            try:
                client.write_register(self.TRIGGER_REG, 0, device_id=self.device_id, no_response_expected=True)
            except Exception:
                pass

        except ConnectionError:
            raise
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(f"Invio SMS Modbus TCP fallito ({self.host}:{self.port}): {exc}") from exc
        finally:
            try:
                client.close()
            except Exception:
                pass


class TeltonikaModbusReader:
    """
    Reads incoming SMS from Teltonika RUT240 via Modbus TCP custom register block.

    Prerequisiti (configurazione sul router RUT240 WebUI):
    1. Services > Modbus > Modbus TCP Server > Enable
    2. Enable custom register block: ON
       - First register number: 1025
       - Register count: 128
    3. Services > SMS Utilities > SMS Forwarding
       - Configurare regola che scrive dati SMS nei registri custom
       OPPURE usare I/O Juggler / Event Reporting per copiare SMS inbox
       nei registri custom via Modbus Write interno.

    Layout registri custom (configurabile):
      FLAG_REG  (1025):       uint16  — 1=nuovo SMS disponibile, 0=letto/ACK
      PHONE_REG (1026-1035):  String  — 10 reg (20 byte ASCII), mittente E.164
      TEXT_REG  (1036-1115):  String  — 80 reg (160 byte ASCII), corpo SMS
    """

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
        """Decodifica registri big-endian ASCII in stringa, rimuovendo NUL padding."""
        raw = b""
        for word in regs:
            raw += bytes([(word >> 8) & 0xFF, word & 0xFF])
        return raw.rstrip(b"\x00").decode("ascii", errors="replace").strip()

    def poll_sms(self) -> Optional[SmsMsg]:
        """
        Polling del custom register block per un nuovo SMS.
        Ritorna SmsMsg se disponibile, None altrimenti.
        Esegue ACK scrivendo 0 nel flag register.
        """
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
                print(f"Modbus READ: connessione fallita {self.host}:{self.port}")
                return None

            # 1) Leggi flag register
            flag_result = client.read_holding_registers(
                self.flag_reg, count=1, device_id=self.device_id
            )
            if hasattr(flag_result, "isError") and flag_result.isError():
                return None

            flag_value = flag_result.registers[0] if flag_result.registers else 0
            if flag_value == 0:
                return None  # Nessun nuovo SMS

            # 2) Leggi numero mittente
            phone_result = client.read_holding_registers(
                self.phone_reg, count=self.phone_words, device_id=self.device_id
            )
            if hasattr(phone_result, "isError") and phone_result.isError():
                print(f"Modbus READ: errore lettura numero (reg {self.phone_reg})")
                return None

            # 3) Leggi testo SMS
            text_result = client.read_holding_registers(
                self.text_reg, count=self.text_words, device_id=self.device_id
            )
            if hasattr(text_result, "isError") and text_result.isError():
                print(f"Modbus READ: errore lettura testo (reg {self.text_reg})")
                return None

            phone = self._registers_to_str(phone_result.registers)
            text = self._registers_to_str(text_result.registers)

            # 4) ACK: azzera flag
            try:
                client.write_register(self.flag_reg, 0, device_id=self.device_id)
            except Exception as ack_exc:
                print(f"Modbus READ: WARN ACK flag fallito: {ack_exc}")

            if not phone or not text:
                print(f"Modbus READ: SMS vuoto (phone={phone!r}, text={text!r}), skip")
                return None

            msg = SmsMsg(
                index=int(time.time() * 1000) % 1_000_000_000,
                phone=phone,
                content=text,
                date=datetime.now().isoformat(timespec="seconds"),
            )
            print(f"Modbus READ: SMS ricevuto da {phone}: {text[:60]}")
            return msg

        except Exception as exc:
            print(f"Modbus READ: errore polling: {exc}")
            return None
        finally:
            try:
                client.close()
            except Exception:
                pass


class SmsApi(Protocol):
    def send_sms(self, phone: str, text: str) -> None:
        ...



class HardwareIOManager:
    def __init__(self, hardware_cfg: dict, defaults: dict):
        self.hardware_cfg = hardware_cfg or {}
        self.default_state = {
            "input_i12": int(defaults.get("input_i12", 0)),
            "output_out1": int(defaults.get("output_out1", 0)),
        }
        self.state = dict(self.default_state)
        self.backend = str(self.hardware_cfg.get("backend") or "pending_driver").strip().lower()
        self.gpio = None
        self.using_real_gpio = False

        iono_gpio = self.hardware_cfg.get("ionopi_gpio", {}) if isinstance(self.hardware_cfg.get("ionopi_gpio", {}), dict) else {}
        self.output_pin = int(iono_gpio.get("output_pin", 17))
        self.input_pin = int(iono_gpio.get("input_pin", 12))
        self.relay_active_high = bool(iono_gpio.get("relay_active_high", True))
        self.input_pull = str(iono_gpio.get("input_pull", "down")).strip().lower()

        if self.backend == "ionopi_gpio":
            self._init_gpio_backend()

    def _init_gpio_backend(self) -> None:
        try:
            import RPi.GPIO as GPIO

            GPIO.setwarnings(False)
            GPIO.setmode(GPIO.BCM)

            pull_mode = GPIO.PUD_DOWN
            if self.input_pull == "up":
                pull_mode = GPIO.PUD_UP
            elif self.input_pull in {"none", "off", "floating"}:
                pull_mode = GPIO.PUD_OFF

            GPIO.setup(self.output_pin, GPIO.OUT, initial=GPIO.LOW)
            GPIO.setup(self.input_pin, GPIO.IN, pull_up_down=pull_mode)

            self.gpio = GPIO
            self.using_real_gpio = True

            self.set_output(self.default_state.get("output_out1", 0))
            atexit.register(self._cleanup_gpio)

            # Read back both pins at startup to confirm hardware is responding
            out_level = GPIO.input(self.output_pin)
            in_level = GPIO.input(self.input_pin)
            print(
                f"HW GPIO backend attivo: output_pin={self.output_pin} (level={out_level}), "
                f"input_pin={self.input_pin} (level={in_level})"
            )
        except Exception as exc:
            self.gpio = None
            self.using_real_gpio = False
            print(f"HW WARN: backend ionopi_gpio non disponibile ({exc}), uso backend simulato in memoria")

    def _cleanup_gpio(self) -> None:
        try:
            if self.using_real_gpio and self.gpio is not None:
                self.gpio.cleanup()
        except Exception:
            pass

    def _to_gpio_level(self, stato: int) -> int:
        logical_on = 1 if int(stato) else 0
        if self.relay_active_high:
            return 1 if logical_on else 0
        return 0 if logical_on else 1

    def _from_gpio_input_level(self, level: int) -> int:
        raw_level = 1 if int(level) else 0
        if self.input_pull == "up":
            return 0 if raw_level else 1
        return raw_level

    def _from_gpio_output_level(self, level: int) -> int:
        raw_level = 1 if int(level) else 0
        if self.relay_active_high:
            return raw_level
        return 0 if raw_level else 1

    def set_output(self, stato: int) -> None:
        try:
            logical = 1 if int(stato) else 0
            self.state["output_out1"] = logical
            if self.using_real_gpio and self.gpio is not None:
                self.gpio.setup(self.output_pin, self.gpio.OUT)
                self.gpio.output(self.output_pin, self._to_gpio_level(logical))
                # Sync input state immediately after output change so get_state() is fresh
                in_level = int(self.gpio.input(self.input_pin))
                self.state["input_i12"] = self._from_gpio_input_level(in_level)
            print(f"HW set_output output_out1={self.state['output_out1']} input_i12={self.state['input_i12']}")
        except Exception as exc:
            print(f"HW ERROR set_output: {exc}")
            raise

    def get_input(self) -> int:
        try:
            if self.using_real_gpio and self.gpio is not None:
                level = int(self.gpio.input(self.input_pin))
                value = self._from_gpio_input_level(level)
                self.state["input_i12"] = value
                return value
            return int(self.state.get("input_i12", 0))
        except Exception as exc:
            print(f"HW ERROR get_input: {exc}")
            return 0

    def get_output(self) -> int:
        try:
            if self.using_real_gpio and self.gpio is not None:
                level = int(self.gpio.input(self.output_pin))
                value = self._from_gpio_output_level(level)
                self.state["output_out1"] = value
                return value
            return int(self.state.get("output_out1", 0))
        except Exception as exc:
            print(f"HW ERROR get_output: {exc}")
            return 0

    def reset_to_default(self) -> None:
        try:
            self.state = dict(self.default_state)
            self.set_output(self.default_state.get("output_out1", 0))
            print("HW reset_to_default OK")
        except Exception as exc:
            print(f"HW ERROR reset_to_default: {exc}")
            raise

    def get_state(self) -> dict:
        return {
            "input_i12": self.get_input(),
            "output_out1": self.get_output(),
        }


def normalize_msisdn(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("39") and len(digits) > 10:
        return digits[-10:]
    return digits[-10:]


def normalize_command_text(raw: str) -> str:
    return re.sub(r"\s+", " ", (raw or "").strip().upper())


def load_cfg(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def normalize_cfg(raw_cfg: dict) -> dict:
    site = raw_cfg.get("site", {}) if isinstance(raw_cfg.get("site", {}), dict) else {}
    system = raw_cfg.get("system", {}) if isinstance(raw_cfg.get("system", {}), dict) else {}
    modem = raw_cfg.get("modem", {}) if isinstance(raw_cfg.get("modem", {}), dict) else {}
    security = raw_cfg.get("security", {}) if isinstance(raw_cfg.get("security", {}), dict) else {}
    sms = raw_cfg.get("sms", {}) if isinstance(raw_cfg.get("sms", {}), dict) else {}
    runtime = raw_cfg.get("runtime", {}) if isinstance(raw_cfg.get("runtime", {}), dict) else {}
    hardware = raw_cfg.get("hardware", {}) if isinstance(raw_cfg.get("hardware", {}), dict) else {}

    normalized = dict(raw_cfg)
    normalized["pod"] = str(raw_cfg.get("pod") or site.get("pod_code") or "")
    # modem_type: root key > system.modem_type > modem.type > default hilink
    normalized["modem_type"] = str(
        raw_cfg.get("modem_type") or system.get("modem_type") or modem.get("type") or "hilink"
    ).strip().lower()
    normalized["modem_url"] = str(raw_cfg.get("modem_url") or modem.get("url") or "http://192.168.8.1")
    # allowed_numbers: root key > security.allowed_numbers > system.whitelist
    normalized["allowed_numbers"] = list(
        raw_cfg.get("allowed_numbers")
        or security.get("allowed_numbers")
        or system.get("whitelist")
        or []
    )

    normalized["states_preset"] = dict(raw_cfg.get("states_preset") or hardware.get("defaults") or hardware.get("mock_defaults") or {})
    normalized["commands"] = dict(raw_cfg.get("commands") or sms.get("commands") or {})
    normalized["responses"] = dict(raw_cfg.get("responses") or sms.get("responses") or {})

    teltonika_cfg = raw_cfg.get("teltonika")
    if not isinstance(teltonika_cfg, dict):
        teltonika_cfg = modem.get("teltonika", {}) if isinstance(modem.get("teltonika", {}), dict) else {}
    timeout_val = float(modem.get("timeout_seconds", 8))
    normalized["teltonika"] = {
        "url": str(teltonika_cfg.get("url") or "http://192.168.6.208"),
        "username": str(teltonika_cfg.get("username") or ""),
        "password": str(teltonika_cfg.get("password") or ""),
        "timeout_seconds": float(teltonika_cfg.get("timeout_seconds", timeout_val)),
        "send_timeout_seconds": float(teltonika_cfg.get("send_timeout_seconds", 35.0)),
        "send_strategy": str(teltonika_cfg.get("send_strategy") or "cgi").strip().lower(),
        "send_method": str(teltonika_cfg.get("send_method") or "post").strip().lower(),
        "default_country_code": str(teltonika_cfg.get("default_country_code") or "39"),
        "send_path": str(teltonika_cfg.get("send_path") or "/cgi-bin/sms_send"),
        "number_field": str(teltonika_cfg.get("number_field") or "number"),
        "text_field": str(teltonika_cfg.get("text_field") or "text"),
        "jsonrpc_path": str(teltonika_cfg.get("jsonrpc_path") or "/ubus"),
        "jsonrpc_login_service": str(teltonika_cfg.get("jsonrpc_login_service") or "session"),
        "jsonrpc_login_method": str(teltonika_cfg.get("jsonrpc_login_method") or "login"),
        "jsonrpc_sms_service": str(teltonika_cfg.get("jsonrpc_sms_service") or "gsm.modem0"),
        "jsonrpc_sms_method": str(teltonika_cfg.get("jsonrpc_sms_method") or "send_sms"),
        # Modbus fields - used when send_strategy == "modbus"
        "host": str(teltonika_cfg.get("host") or "192.168.6.208"),
        "port": int(teltonika_cfg.get("port", 502)),
        "device_id": int(teltonika_cfg.get("device_id", 1)),
        "modbus_timeout": float(teltonika_cfg.get("modbus_timeout", 10.0)),
    }

    # Modbus read config — registri custom per lettura SMS in arrivo
    modbus_read_raw = teltonika_cfg.get("modbus_read", {}) if isinstance(teltonika_cfg.get("modbus_read"), dict) else {}
    normalized["teltonika"]["modbus_read"] = {
        "flag_reg": int(modbus_read_raw.get("flag_reg", 1025)),
        "phone_reg": int(modbus_read_raw.get("phone_reg", 1026)),
        "text_reg": int(modbus_read_raw.get("text_reg", 1036)),
        "phone_words": int(modbus_read_raw.get("phone_words", 10)),
        "text_words": int(modbus_read_raw.get("text_words", 80)),
        "timeout": float(modbus_read_raw.get("timeout", 5.0)),
    }

    normalized_runtime = dict(runtime)
    if "state_file" not in normalized_runtime:
        normalized_runtime["state_file"] = "teledistacco_seen.json"
    if "audit_jsonl" not in normalized_runtime:
        normalized_runtime["audit_jsonl"] = "teledistacco_audit.jsonl"
    if "audit_csv" not in normalized_runtime:
        normalized_runtime["audit_csv"] = "teledistacco_audit.csv"
    if "poll_seconds" not in normalized_runtime:
        normalized_runtime["poll_seconds"] = 4
    if "webhook_host" not in normalized_runtime:
        normalized_runtime["webhook_host"] = "0.0.0.0"
    if "webhook_port" not in normalized_runtime:
        normalized_runtime["webhook_port"] = 5000
    if "webhook_path" not in normalized_runtime:
        normalized_runtime["webhook_path"] = "/sms/webhook"
    if "webhook_token" not in normalized_runtime:
        normalized_runtime["webhook_token"] = ""
    if "webhook_default_sender" not in normalized_runtime:
        normalized_runtime["webhook_default_sender"] = ""
    if "reply_delay_seconds" not in normalized_runtime:
        normalized_runtime["reply_delay_seconds"] = 10
    if "duplicate_window_seconds" not in normalized_runtime:
        normalized_runtime["duplicate_window_seconds"] = 30
    if "state_read_delay_seconds" not in normalized_runtime:
        normalized_runtime["state_read_delay_seconds"] = 2
    normalized["runtime"] = normalized_runtime

    normalized["hardware"] = hardware
    return normalized


def load_seen(path: Path) -> set[int]:
    if not path.exists():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return set(int(x) for x in data.get("seen", []))
    except Exception:
        return set()


def save_seen(path: Path, seen: set[int]) -> None:
    path.write_text(json.dumps({"seen": sorted(seen)}), encoding="utf-8")


def append_audit(jsonl_path: Path, csv_path: Path, row: dict) -> None:
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)

    with jsonl_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")

    csv_exists = csv_path.exists()
    with csv_path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "ts",
                "msg_index",
                "from_phone",
                "from_norm",
                "content",
                "result",
                "reply_text",
                "gpio_input_state",
            ],
        )
        if not csv_exists:
            writer.writeheader()
        writer.writerow(
            {
                "ts": row.get("ts", ""),
                "msg_index": row.get("msg_index", ""),
                "from_phone": row.get("from_phone", ""),
                "from_norm": row.get("from_norm", ""),
                "content": row.get("content", ""),
                "result": row.get("result", ""),
                "reply_text": row.get("reply_text", ""),
                "gpio_input_state": row.get("gpio_input_state", ""),
            }
        )


def is_duplicate_command(recent_commands: dict[str, float], command_key: str, now_ts: float, window_s: float) -> bool:
    if window_s <= 0:
        return False

    last_ts = recent_commands.get(command_key)
    if last_ts is not None and (now_ts - last_ts) <= window_s:
        return True

    recent_commands[command_key] = now_ts
    stale_threshold = now_ts - max(window_s * 3, 30.0)
    for key, ts in list(recent_commands.items()):
        if ts < stale_threshold:
            recent_commands.pop(key, None)
    return False


def _fmt_state_message(template: str, pod: str, state: dict) -> str:
    return template.format(
        pod=pod,
        input=state.get("input_i12", 0),
        output=state.get("output_out1", 0),
    )


def _send_reply_safe(
    api: SmsApi,
    phone: str,
    reply: str,
    ok_result: str,
    fail_result: str,
    reply_delay_seconds: float = 0.0,
) -> tuple[str, str]:
    try:
        if reply_delay_seconds > 0:
            time.sleep(reply_delay_seconds)
        api.send_sms(phone, reply)
        return ok_result, reply
    except Exception as exc:
        return f"{fail_result}: {exc}", reply


def handle_message(
    msg: SmsMsg,
    cfg: dict,
    api: SmsApi,
    hardware_io: HardwareIOManager,
    reply_delay_seconds: float = 0.0,
    state_read_delay_seconds: float = 0.0,
) -> tuple[str, str]:
    pod = cfg["pod"]
    allowed = {normalize_msisdn(n) for n in cfg.get("allowed_numbers", [])}
    from_norm = normalize_msisdn(msg.phone)

    if from_norm not in allowed:
        return "IGNORED_UNAUTHORIZED", ""

    text_norm = normalize_command_text(msg.content)
    commands = cfg.get("commands", {})
    responses = cfg.get("responses", {})

    distacco_expected = commands.get("distacco_pattern", "DISTACCO UTENZA {pod}").format(pod=pod).upper()
    ripristino_expected = commands.get("ripristino_pattern", "RIPRISTINO UTENZA {pod}").format(pod=pod).upper()
    stato_expected = commands.get("stato_pattern", "STATO UTENZA {pod}").format(pod=pod).upper()
    reset_expected = commands.get("reset_pattern", "RESET UTENZA {pod}").format(pod=pod).upper()

    if text_norm == distacco_expected:
        hardware_io.set_output(1)
        if state_read_delay_seconds > 0:
            time.sleep(state_read_delay_seconds)
        state = hardware_io.get_state()
        reply = responses.get(
            "distacco",
            "Utenza {pod} distaccata - Input={input} - Output={output}",
        )
        reply = _fmt_state_message(reply, pod, state)
        return _send_reply_safe(
            api,
            msg.phone,
            reply,
            "REPLIED_DISTACCO",
            "REPLY_FAILED_DISTACCO",
            reply_delay_seconds=reply_delay_seconds,
        )

    if text_norm == ripristino_expected:
        hardware_io.set_output(0)
        if state_read_delay_seconds > 0:
            time.sleep(state_read_delay_seconds)
        state = hardware_io.get_state()
        reply = responses.get(
            "ripristino",
            "Utenza {pod} ripristinata - Input={input} - Output={output}",
        )
        reply = _fmt_state_message(reply, pod, state)
        return _send_reply_safe(
            api,
            msg.phone,
            reply,
            "REPLIED_RIPRISTINO",
            "REPLY_FAILED_RIPRISTINO",
            reply_delay_seconds=reply_delay_seconds,
        )

    if text_norm == stato_expected:
        state = hardware_io.get_state()
        reply = responses.get(
            "stato",
            "Utenza {pod} stato - Input={input} - Output={output}",
        )
        reply = _fmt_state_message(reply, pod, state)
        return _send_reply_safe(
            api,
            msg.phone,
            reply,
            "REPLIED_STATO",
            "REPLY_FAILED_STATO",
            reply_delay_seconds=reply_delay_seconds,
        )

    if text_norm == reset_expected:
        hardware_io.reset_to_default()
        if state_read_delay_seconds > 0:
            time.sleep(state_read_delay_seconds)
        state = hardware_io.get_state()
        reply = responses.get(
            "reset",
            "Utenza {pod} RESET OK - Input={input} - Output={output}",
        )
        reply = _fmt_state_message(reply, pod, state)
        return _send_reply_safe(
            api,
            msg.phone,
            reply,
            "REPLIED_RESET",
            "REPLY_FAILED_RESET",
            reply_delay_seconds=reply_delay_seconds,
        )

    return "IGNORED_UNKNOWN_COMMAND", ""


def _extract_webhook_sms(payload: dict, form_data: dict, fallback_sender: str = "") -> SmsMsg:
    sender = str(
        payload.get("from")
        or payload.get("sender")
        or payload.get("number")
        or payload.get("src")
        or payload.get("source")
        or payload.get("originator")
        or payload.get("phone_number")
        or payload.get("phone")
        or payload.get("msisdn")
        or form_data.get("from")
        or form_data.get("sender")
        or form_data.get("number")
        or form_data.get("src")
        or form_data.get("source")
        or form_data.get("originator")
        or form_data.get("phone_number")
        or form_data.get("phone")
        or form_data.get("msisdn")
        or ""
    ).strip()
    content = str(
        payload.get("text")
        or payload.get("message")
        or payload.get("sms")
        or payload.get("body")
        or form_data.get("text")
        or form_data.get("message")
        or form_data.get("sms")
        or form_data.get("body")
        or ""
    )
    msg_id_raw = (
        payload.get("id")
        or payload.get("sms_id")
        or payload.get("index")
        or form_data.get("id")
        or form_data.get("sms_id")
        or form_data.get("index")
        or int(time.time() * 1000)
    )
    msg_id_digits = re.sub(r"\D", "", str(msg_id_raw))
    msg_index = int(msg_id_digits[-9:] or int(time.time() * 1000) % 1_000_000_000)

    if not sender:
        sender = str(fallback_sender or "").strip()

    if not sender or not content:
        raise ValueError("Webhook SMS privo di mittente o contenuto")

    return SmsMsg(
        index=msg_index,
        phone=sender,
        content=content,
        date=datetime.now().isoformat(timespec="seconds"),
    )


def _run_hilink_polling(
    cfg: dict,
    hardware_io: HardwareIOManager,
    state_file: Path,
    audit_jsonl: Path,
    audit_csv: Path,
    poll_s: int,
    prime_only: bool,
    once: bool,
) -> None:
    api = HiLinkApi(cfg.get("modem_url", "http://192.168.8.1"))
    seen = load_seen(state_file)
    runtime = cfg.get("runtime", {})
    reply_delay_seconds = float(runtime.get("reply_delay_seconds", 10.0))
    duplicate_window_seconds = float(runtime.get("duplicate_window_seconds", 30.0))
    state_read_delay_seconds = float(runtime.get("state_read_delay_seconds", 2.0))
    recent_commands: dict[str, float] = {}

    inbox = api.list_inbox(count=30)
    if prime_only:
        for m in inbox:
            seen.add(m.index)
        save_seen(state_file, seen)
        print(f"PRIME_OK: marcati {len(inbox)} messaggi esistenti")
        return

    while True:
        inbox = api.list_inbox(count=30)
        new_msgs = [m for m in inbox if m.index not in seen]

        for msg in sorted(new_msgs, key=lambda x: x.index):
            command_key = f"{normalize_msisdn(msg.phone)}|{normalize_command_text(msg.content)}"
            now_ts = time.time()
            if is_duplicate_command(recent_commands, command_key, now_ts, duplicate_window_seconds):
                result = "IGNORED_DUPLICATE_COMMAND"
                reply = ""
            else:
                result, reply = handle_message(
                    msg,
                    cfg,
                    api,
                    hardware_io,
                    reply_delay_seconds=reply_delay_seconds,
                    state_read_delay_seconds=state_read_delay_seconds,
                )
            print(f"MSG index={msg.index} from={msg.phone} result={result} text={msg.content}")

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

            seen.add(msg.index)

        save_seen(state_file, seen)

        if once:
            return

        time.sleep(max(1, poll_s))


def _run_teltonika_webhook(
    cfg: dict,
    hardware_io: HardwareIOManager,
    audit_jsonl: Path,
    audit_csv: Path,
) -> None:
    try:
        from flask import Flask, jsonify, request
    except Exception as exc:
        raise RuntimeError("Flask non disponibile: installa flask nel requirements") from exc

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
        allowed_numbers = [str(n).strip() for n in cfg.get("allowed_numbers", []) if str(n).strip()]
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
        print(
            f"TELTONIKA send API: Modbus TCP -> "
            f"{teltonika_cfg.get('host', '192.168.6.208')}:{teltonika_cfg.get('port', 502)}"
        )
    else:
        api = TeltonikaApi(
            base_url=teltonika_cfg.get("url", "http://192.168.6.208"),
            username=teltonika_cfg.get("username", ""),
            password=teltonika_cfg.get("password", ""),
            timeout=float(teltonika_cfg.get("timeout_seconds", 8.0)),
            send_timeout=float(teltonika_cfg.get("send_timeout_seconds", 35.0)),
            send_strategy=send_strategy,
            send_method=teltonika_cfg.get("send_method", "post"),
            default_country_code=teltonika_cfg.get("default_country_code", "39"),
            send_path=teltonika_cfg.get("send_path", "/ubus"),
            number_field=teltonika_cfg.get("number_field", "number"),
            text_field=teltonika_cfg.get("text_field", "text"),
            jsonrpc_path=teltonika_cfg.get("jsonrpc_path", "/ubus"),
            jsonrpc_login_service=teltonika_cfg.get("jsonrpc_login_service", "session"),
            jsonrpc_login_method=teltonika_cfg.get("jsonrpc_login_method", "login"),
            jsonrpc_sms_service=teltonika_cfg.get("jsonrpc_sms_service", "gsm.modem0"),
            jsonrpc_sms_method=teltonika_cfg.get("jsonrpc_sms_method", "send_sms"),
        )
        print(f"TELTONIKA send API: HTTP/{send_strategy} -> {teltonika_cfg.get('url', 'http://192.168.6.208')}")

    app = Flask(__name__)

    @app.route(webhook_path, methods=["GET", "POST"])
    def receive_sms():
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
                return jsonify({"ok": False, "error": "unauthorized"}), 401

            msg = _extract_webhook_sms(payload, merged_data, fallback_sender=fallback_sender)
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
            return jsonify({"ok": True, "result": result}), 200
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    print(f"TELTONIKA webhook attivo su http://{webhook_host}:{webhook_port}{webhook_path}")
    app.run(host=webhook_host, port=webhook_port)


def _run_teltonika_modbus_polling(
    cfg: dict,
    hardware_io: HardwareIOManager,
    audit_jsonl: Path,
    audit_csv: Path,
    once: bool = False,
) -> None:
    """
    Modalita Teltonika Modbus puro: legge SMS in arrivo via registri custom Modbus
    e invia risposte sempre via Modbus TCP (registri 396-486).

    Prerequisiti lato router RUT240:
    - Modbus TCP Server abilitato su porta 502
    - Custom register block abilitato (first_reg=1025, count>=128)
    - Regola SMS Forwarding / I/O Juggler che scrive SMS ricevuti nei registri:
        1025 = flag (1=nuovo), 1026-1035 = mittente, 1036-1115 = testo
    """
    runtime = cfg.get("runtime", {})
    teltonika_cfg = cfg.get("teltonika", {})
    poll_s = int(runtime.get("poll_seconds", 4))
    reply_delay_seconds = float(runtime.get("reply_delay_seconds", 10.0))
    state_read_delay_seconds = float(runtime.get("state_read_delay_seconds", 2.0))
    duplicate_window_seconds = float(runtime.get("duplicate_window_seconds", 30.0))

    modbus_host = str(teltonika_cfg.get("host", "192.168.6.208"))
    modbus_port = int(teltonika_cfg.get("port", 502))
    modbus_device_id = int(teltonika_cfg.get("device_id", 1))
    modbus_timeout = float(teltonika_cfg.get("modbus_timeout", 10.0))

    modbus_read_cfg = teltonika_cfg.get("modbus_read", {})
    if not isinstance(modbus_read_cfg, dict):
        modbus_read_cfg = {}

    # SMS sender (Modbus TCP write registri 396-486)
    api: SmsApi = TeltonikaModbusApi(
        host=modbus_host,
        port=modbus_port,
        device_id=modbus_device_id,
        timeout=modbus_timeout,
    )

    # SMS reader (Modbus TCP read registri custom)
    reader = TeltonikaModbusReader(
        host=modbus_host,
        port=modbus_port,
        device_id=modbus_device_id,
        timeout=float(modbus_read_cfg.get("timeout", 5.0)),
        flag_reg=int(modbus_read_cfg.get("flag_reg", 1025)),
        phone_reg=int(modbus_read_cfg.get("phone_reg", 1026)),
        text_reg=int(modbus_read_cfg.get("text_reg", 1036)),
        phone_words=int(modbus_read_cfg.get("phone_words", 10)),
        text_words=int(modbus_read_cfg.get("text_words", 80)),
    )

    print(
        f"TELTONIKA Modbus polling attivo: {modbus_host}:{modbus_port} "
        f"(flag_reg={reader.flag_reg}, phone_reg={reader.phone_reg}, "
        f"text_reg={reader.text_reg}, poll ogni {poll_s}s)"
    )
    print(
        f"TELTONIKA Modbus send: trigger_reg={TeltonikaModbusApi.TRIGGER_REG}, "
        f"buffer_reg={TeltonikaModbusApi.SMS_BUFFER_REG}"
    )

    recent_commands: dict[str, float] = {}

    while True:
        try:
            msg = reader.poll_sms()
        except Exception as poll_exc:
            print(f"Modbus POLL errore: {poll_exc}")
            msg = None

        if msg is not None:
            command_key = f"{normalize_msisdn(msg.phone)}|{normalize_command_text(msg.content)}"
            now_ts = time.time()

            if is_duplicate_command(recent_commands, command_key, now_ts, duplicate_window_seconds):
                result = "IGNORED_DUPLICATE_COMMAND"
                reply = ""
            else:
                result, reply = handle_message(
                    msg,
                    cfg,
                    api,
                    hardware_io,
                    reply_delay_seconds=reply_delay_seconds,
                    state_read_delay_seconds=state_read_delay_seconds,
                )

            print(f"MSG from={msg.phone} result={result} text={msg.content}")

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

        if once:
            return

        time.sleep(max(1, poll_s))


def run(cfg_path: Path, prime_only: bool = False, once: bool = False) -> None:
    cfg = normalize_cfg(load_cfg(cfg_path))
    base_dir = cfg_path.parent
    runtime = cfg.get("runtime", {})

    state_file = base_dir / runtime.get("state_file", "teledistacco_seen.json")
    audit_jsonl = base_dir / runtime.get("audit_jsonl", "teledistacco_audit.jsonl")
    audit_csv = base_dir / runtime.get("audit_csv", "teledistacco_audit.csv")
    poll_s = int(runtime.get("poll_seconds", 4))
    modem_type = str(cfg.get("modem_type", "hilink")).lower()

    hardware_io = HardwareIOManager(cfg.get("hardware", {}), cfg.get("states_preset", {}))

    if modem_type == "hilink":
        _run_hilink_polling(
            cfg=cfg,
            hardware_io=hardware_io,
            state_file=state_file,
            audit_jsonl=audit_jsonl,
            audit_csv=audit_csv,
            poll_s=poll_s,
            prime_only=prime_only,
            once=once,
        )
        return

    if modem_type == "teltonika":
        if prime_only or once:
            print("INFO: --prime e --once non usati in modalita teltonika webhook")
        _run_teltonika_webhook(
            cfg=cfg,
            hardware_io=hardware_io,
            audit_jsonl=audit_jsonl,
            audit_csv=audit_csv,
        )
        return

    if modem_type == "teltonika_modbus":
        _run_teltonika_modbus_polling(
            cfg=cfg,
            hardware_io=hardware_io,
            audit_jsonl=audit_jsonl,
            audit_csv=audit_csv,
            once=once,
        )
        return

    raise RuntimeError(f"modem_type non supportato: {modem_type}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Responder SMS teledistacco (hilink polling / teltonika webhook)")
    parser.add_argument("--config", default="teledistacco_config.yaml")
    parser.add_argument("--prime", action="store_true", help="Marca i messaggi attuali come gia processati")
    parser.add_argument("--once", action="store_true", help="Esegue un singolo ciclo")
    args = parser.parse_args()

    try:
        run(Path(args.config), prime_only=args.prime, once=args.once)
        return 0
    except Exception as exc:
        print(f"ERRORE: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
