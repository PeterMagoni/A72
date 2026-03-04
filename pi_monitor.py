#!/usr/bin/env python3
"""
corna_monitoring Pi Monitor — Polling Modbus leggero per Raspberry Pi 3B+.

Raccoglie dati dal SmartLogger 3000A via Modbus TCP e li salva come
file JSON (NDJSON). Nessun MQTT, nessun SQLite, nessun pvlib.
Consumo RAM: ~50-80 MB.

Uso:
    python pi_monitor.py                          # default: 192.168.6.201, IDs 10,2,8
    python pi_monitor.py --interval 60            # poll ogni 60s
    python pi_monitor.py --host 192.168.6.201     # host custom
    python pi_monitor.py --alert                  # abilita alert WhatsApp
    python pi_monitor.py --trace                  # debug Modbus hex
"""

import argparse
import json
import logging
import os
import socket
import struct
import sys
import time
from datetime import datetime
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv

# ── Config ──────────────────────────────────────────────────────────

load_dotenv()

_CFG_PATH = Path(__file__).parent / "config.yaml"
_CFG = {}
if _CFG_PATH.exists():
    with open(_CFG_PATH, encoding="utf-8") as f:
        _CFG = yaml.safe_load(f) or {}

_PLANT = _CFG.get("plant", {})
LAT = _PLANT.get("latitude", 45.6983)
LON = _PLANT.get("longitude", 9.6773)

_MODBUS = _CFG.get("modbus", {})
DEFAULT_HOST = _MODBUS.get("host", "192.168.6.201")
DEFAULT_PORT = _MODBUS.get("port", 502)
DEFAULT_IDS = _MODBUS.get("device_ids", [10, 2, 8])
DEFAULT_TIMEOUT = _MODBUS.get("timeout", 1.2)
DEFAULT_RETRIES = _MODBUS.get("retries", 0)

_THRESH = _CFG.get("thresholds", {})
SENTINEL_CURRENT_MAX = _THRESH.get("sentinel_current_max", 25.0)
STRING_IMBALANCE = _THRESH.get("string_imbalance", 0.20)
INSULATION_MIN = _THRESH.get("insulation_min", 0.5)

_STORAGE = _CFG.get("storage", {})
JSON_DIR = _STORAGE.get("json_dir", "letture")

_MONITOR = _CFG.get("monitoring", {})
DEFAULT_INTERVAL = _MONITOR.get("interval", 30)
NIGHT_START = _MONITOR.get("night_start", 17)
NIGHT_END = _MONITOR.get("night_end", 7)

WA_PHONE = os.environ.get("WA_PHONE", "")
WA_API_KEY = os.environ.get("WA_API_KEY", "")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("pi_monitor")


# ── Huawei Modbus Register Map ──────────────────────────────────────

# (address, count, gain, unit, description)
# count=1 → U16, count=2 → I32/U32
REGISTER_MAP = {
    # PV Strings (Inverter only, ID 2/8)
    32016: (1, 10,   "V",   "PV1_Voltage"),
    32017: (1, 100,  "A",   "PV1_Current"),
    32018: (1, 10,   "V",   "PV2_Voltage"),
    32019: (1, 100,  "A",   "PV2_Current"),
    32020: (1, 10,   "V",   "PV3_Voltage"),
    32021: (1, 100,  "A",   "PV3_Current"),
    32022: (1, 10,   "V",   "PV4_Voltage"),
    32023: (1, 100,  "A",   "PV4_Current"),
    32024: (1, 10,   "V",   "PV5_Voltage"),
    32025: (1, 100,  "A",   "PV5_Current"),
    32026: (1, 10,   "V",   "PV6_Voltage"),
    32027: (1, 100,  "A",   "PV6_Current"),
    32028: (1, 10,   "V",   "PV7_Voltage"),
    32029: (1, 100,  "A",   "PV7_Current"),
    32030: (1, 10,   "V",   "PV8_Voltage"),
    32031: (1, 100,  "A",   "PV8_Current"),
    # Inverter main
    32064: (2, 1000, "kW",  "Input_Power_DC"),
    32080: (2, 1,    "W",   "Active_Power"),
    32082: (2, 1,    "Var", "Reactive_Power"),
    32085: (1, 100,  "Hz",  "Grid_Frequency"),
    32086: (1, 100,  "%",   "Inverter_Efficiency"),
    32087: (1, 10,   "C",   "Internal_Temperature"),
    32088: (1, 1000, "MO",  "Insulation_Resistance"),
    32089: (1, 1,    "",    "Device_Status"),
    32106: (2, 100,  "kWh", "Total_Yield"),
    32114: (2, 100,  "kWh", "Daily_Yield"),
    # Power meter
    37113: (2, 1,    "W",   "Meter_Active_Power"),
    # SmartLogger aggregated (ID 10)
    40525: (2, 1000, "kW",  "Total_Active_Power_Agg"),
    40562: (2, 10,   "kWh", "Daily_Yield_Agg"),
}


# ── Modbus TCP (raw sockets, no pymodbus dependency) ────────────────

class ModbusTCPError(Exception):
    pass


def _modbus_read_holding(sock, address: int, count: int, slave_id: int,
                         transaction_id: int = 1) -> list[int]:
    """Read holding registers via raw Modbus TCP (function 0x03)."""
    # MBAP Header (7 bytes) + PDU (5 bytes)
    pdu = struct.pack(">BHH", 0x03, address, count)
    mbap = struct.pack(">HHHB", transaction_id, 0, len(pdu) + 1, slave_id)
    sock.sendall(mbap + pdu)

    # Read response header
    header = b""
    while len(header) < 7:
        chunk = sock.recv(7 - len(header))
        if not chunk:
            raise ModbusTCPError("Connection closed")
        header += chunk

    _, _, length, _ = struct.unpack(">HHHB", header)
    # Read response body
    body = b""
    remaining = length - 1  # subtract unit_id already read
    while len(body) < remaining:
        chunk = sock.recv(remaining - len(body))
        if not chunk:
            raise ModbusTCPError("Connection closed during body read")
        body += chunk

    func_code = body[0]
    if func_code & 0x80:  # Error response
        error_code = body[1] if len(body) > 1 else 0
        raise ModbusTCPError(f"Modbus error: func=0x{func_code:02x} code={error_code}")

    byte_count = body[1]
    registers = []
    for i in range(0, byte_count, 2):
        reg = struct.unpack(">H", body[2 + i:4 + i])[0]
        registers.append(reg)
    return registers


def _decode_value(registers: list[int], count: int, gain: float,
                  address: int) -> float | None:
    """Decode register value, handling sentinels and signed values."""
    if count == 1:
        raw = registers[0]
        if raw in (0xFFFF, 0x7FFF):
            return None
        # Signed 16-bit for temperature
        if address in (32087,):
            if raw >= 0x8000:
                raw -= 0x10000
    elif count == 2:
        raw = (registers[0] << 16) | registers[1]
        if raw in (0xFFFFFFFF, 0x80000000):
            return None
        # Signed 32-bit
        if raw >= 0x80000000:
            raw -= 0x100000000
    else:
        return None

    return raw / gain


# ── Weather (Open-Meteo, no API key needed) ─────────────────────────

def get_weather() -> dict | None:
    """Fetch current GHI and temperature from Open-Meteo."""
    url = (
        f"https://api.open-meteo.com/v1/forecast?"
        f"latitude={LAT}&longitude={LON}"
        f"&current=temperature_2m,shortwave_radiation"
        f"&forecast_days=1"
    )
    try:
        r = requests.get(url, timeout=10)
        data = r.json()["current"]
        return {
            "ghi": data["shortwave_radiation"],
            "temp": data["temperature_2m"],
        }
    except Exception as e:
        log.warning("Meteo error: %s", e)
        return None


# ── WhatsApp Alerts ─────────────────────────────────────────────────

def send_whatsapp(text: str):
    """Send WhatsApp via CallMeBot."""
    if not WA_PHONE or not WA_API_KEY or "XXXXXX" in WA_API_KEY:
        return
    try:
        text_enc = requests.utils.quote(text)
        url = f"https://api.callmebot.com/whatsapp.php?phone={WA_PHONE}&text={text_enc}&apikey={WA_API_KEY}"
        requests.get(url, timeout=10)
        log.info("WhatsApp inviato: %s", text[:60])
    except Exception as e:
        log.warning("WhatsApp error: %s", e)


# ── Data checks (basic anomaly detection) ───────────────────────────

def check_anomalies(results: list[dict], alerts_enabled: bool):
    """Check for string imbalance, insulation, sentinel values."""
    by_device: dict[str, dict] = {}
    for r in results:
        dev = r["Device"]
        param = r["Parameter"]
        val = r["Value"]
        if val is None:
            continue
        if dev not in by_device:
            by_device[dev] = {}
        by_device[dev][param] = val

    for dev, params in by_device.items():
        if not dev.startswith("Inverter"):
            continue

        # String currents
        currents = {}
        for i in range(1, 9):
            key = f"PV{i}_Current"
            if key in params and params[key] is not None:
                val = params[key]
                # Sentinel filter
                if val > SENTINEL_CURRENT_MAX:
                    log.warning("[%s] %s = %.1fA SENTINEL -> filtered", dev, key, val)
                    # Find and nullify in results
                    for r in results:
                        if r["Device"] == dev and r["Parameter"] == key:
                            r["Value"] = None
                    continue
                if val > 0.5:
                    currents[f"PV{i}"] = val

        # String imbalance
        if len(currents) >= 2:
            max_c = max(currents.values())
            min_c = min(currents.values())
            if max_c > 0:
                diff = (max_c - min_c) / max_c
                if diff > STRING_IMBALANCE:
                    msg = f"Allerta Stringhe ({dev}): Squilibrio {diff:.0%} tra {len(currents)} stringhe"
                    log.warning(msg)
                    if alerts_enabled:
                        send_whatsapp(msg)

        # Insulation
        ins = params.get("Insulation_Resistance")
        if ins is not None and ins < INSULATION_MIN:
            msg = f"CRITICO ({dev}): Isolamento basso ({ins:.2f} MO)"
            log.error(msg)
            if alerts_enabled:
                send_whatsapp(msg)


# ── Polling cycle ───────────────────────────────────────────────────

def poll_once(host: str, port: int, device_ids: list[int],
              timeout: float, trace: bool) -> list[dict]:
    """Single poll cycle: read all registers for all devices."""
    results = []
    timestamp = datetime.now()

    for dev_id in device_ids:
        dev_name = f"Logger_{dev_id}" if dev_id == 10 else f"Inverter_{dev_id}"
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            sock.connect((host, port))
        except (socket.timeout, ConnectionRefusedError, OSError) as e:
            log.warning("[%s] Connessione fallita: %s", dev_name, e)
            sock.close()
            continue

        txn_id = 1
        for addr, (count, gain, unit, desc) in sorted(REGISTER_MAP.items()):
            # SmartLogger (ID 10) uses 40xxx range; inverters use 32xxx/37xxx
            if dev_id == 10 and addr < 40000:
                continue
            if dev_id != 10 and addr >= 40000:
                continue

            try:
                regs = _modbus_read_holding(sock, addr, count, dev_id, txn_id)
                txn_id = (txn_id % 65535) + 1
                val = _decode_value(regs, count, gain, addr)

                if trace:
                    log.debug("[%s] %d (%s): raw=%s -> %s %s",
                              dev_name, addr, desc, regs, val, unit)

                results.append({
                    "Timestamp": timestamp.isoformat(),
                    "Device": dev_name,
                    "Address": addr,
                    "Parameter": desc,
                    "Value": val,
                    "Unit": unit,
                })
            except ModbusTCPError:
                pass  # Register not available for this device
            except Exception as e:
                log.debug("[%s] Error reading %d: %s", dev_name, addr, e)

            # Small delay between registers to avoid overloading the SmartLogger
            time.sleep(0.02)

        sock.close()

    return results


def save_json(results: list[dict], timestamp: datetime):
    """Save results as NDJSON file."""
    os.makedirs(JSON_DIR, exist_ok=True)
    filename = os.path.join(JSON_DIR, timestamp.strftime("solar_data_%Y%m%d_%H%M.json"))
    with open(filename, "a", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r) + "\n")
    return filename


# ── Main loop ───────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="corna_monitoring Pi Monitor — Modbus polling leggero")
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"SmartLogger IP (default: {DEFAULT_HOST})")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--ids", default=",".join(str(i) for i in DEFAULT_IDS),
                        help=f"Device IDs comma-separated (default: {DEFAULT_IDS})")
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL,
                        help=f"Poll interval seconds (default: {DEFAULT_INTERVAL})")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument("--retries", type=int, default=DEFAULT_RETRIES)
    parser.add_argument("--trace", action="store_true", help="Debug Modbus hex")
    parser.add_argument("--alert", action="store_true", help="Abilita alert WhatsApp")
    parser.add_argument("--weather", action="store_true", default=True,
                        help="Includi dati meteo Open-Meteo (default: si)")
    parser.add_argument("--no-weather", dest="weather", action="store_false")
    parser.add_argument("--once", action="store_true", help="Single poll, no loop")
    args = parser.parse_args()

    device_ids = [int(x.strip()) for x in args.ids.split(",") if x.strip()]

    log.info("corna_monitoring Pi Monitor avviato")
    log.info("  Host: %s:%d  IDs: %s  Interval: %ds",
             args.host, args.port, device_ids, args.interval)
    log.info("  JSON dir: %s  Alerts: %s  Weather: %s",
             JSON_DIR, args.alert, args.weather)

    cycle = 0
    weather_cache = None
    weather_last_fetch = 0

    try:
        while True:
            now = datetime.now()
            cycle += 1

            # Night pause (save power + reduce SD writes)
            if now.hour >= NIGHT_START or now.hour < NIGHT_END:
                if cycle > 1:
                    log.info("Pausa notturna (%02d:00-%02d:00), prossimo poll alle %02d:00",
                             NIGHT_START, NIGHT_END, NIGHT_END)
                    # Sleep until morning
                    while True:
                        time.sleep(300)
                        if NIGHT_END <= datetime.now().hour < NIGHT_START:
                            break
                    continue

            t_start = time.time()

            # Poll Modbus
            results = poll_once(args.host, args.port, device_ids, args.timeout, args.trace)

            # Weather (refresh every 10 min)
            if args.weather and (time.time() - weather_last_fetch > 600):
                weather_cache = get_weather()
                weather_last_fetch = time.time()

            if weather_cache and args.weather:
                results.append({
                    "Timestamp": now.isoformat(),
                    "Device": "Weather",
                    "Address": 0,
                    "Parameter": "GHI_Irradiance",
                    "Value": weather_cache["ghi"],
                    "Unit": "W/m2",
                })
                results.append({
                    "Timestamp": now.isoformat(),
                    "Device": "Weather",
                    "Address": 0,
                    "Parameter": "Ambient_Temp",
                    "Value": weather_cache["temp"],
                    "Unit": "C",
                })

            # Anomaly check + sentinel filter
            if results:
                check_anomalies(results, args.alert)

                # Save JSON
                fname = save_json(results, now)

                # Summary
                n_inv = sum(1 for r in results if r["Device"].startswith("Inverter") and r["Parameter"] == "Active_Power")
                p_total = sum(r["Value"] for r in results if r["Parameter"] == "Active_Power" and r["Value"])
                ghi = weather_cache["ghi"] if weather_cache else 0
                elapsed = time.time() - t_start

                log.info(
                    "Cycle %d: %d records, P_AC=%.0fW, GHI=%.0fW/m2 [%.1fs] -> %s",
                    cycle, len(results), p_total, ghi, elapsed,
                    os.path.basename(fname),
                )
            else:
                log.warning("Cycle %d: nessun dato ricevuto", cycle)

            if args.once:
                break

            # Sleep remaining interval
            elapsed = time.time() - t_start
            sleep_time = max(1, args.interval - elapsed)
            time.sleep(sleep_time)

    except KeyboardInterrupt:
        log.info("Stopped (Ctrl+C)")
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
