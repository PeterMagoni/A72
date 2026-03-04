"""Modbus TCP client for Huawei SmartLogger / SUN2000 inverters."""

import logging
import socket
from datetime import datetime

from corna_monitoring import config

logger = logging.getLogger(__name__)

# ── Register metadata map ────────────────────────────────────────────
# Format: address -> (gain, unit, description)
REGISTER_META = {
    # --- INVERTER INFO (30000+) ---
    30000: (1, "String15", "Model_Name"),
    30015: (1, "String10", "Serial_Number"),
    30025: (1, "String10", "PN"),
    30070: (1, "", "Model_ID"),
    30073: (1000, "kW", "Rated_Power_Pn"),
    30075: (1000, "kW", "Max_Active_Power_Pmax"),
    30077: (1000, "kVA", "Max_Apparent_Power_Smax"),
    30079: (1000, "kVar", "Max_Reactive_Power_Grid_Fed"),
    30081: (1000, "kVar", "Max_Reactive_Power_Grid_Abs"),
    # --- CONFIGURATION (31xxx) ---
    31000: (1, "String15", "Hardware_Version"),
    31025: (1, "String15", "Monitoring_Soft_Version"),
    31040: (1, "String15", "Master_DSP_Version"),
    # --- RUNNING DATA (32xxx) ---
    32000: (1, "Bitfield16", "Machine_Status"),
    32002: (1, "Bitfield16", "Connection_Status"),
    32008: (1, "Bitfield16", "Alarm_1"),
    32009: (1, "Bitfield16", "Alarm_2"),
    32010: (1, "Bitfield16", "Alarm_3"),
    # --- PV STRINGS ---
    32016: (10, "V", "PV1_Voltage"), 32017: (100, "A", "PV1_Current"),
    32018: (10, "V", "PV2_Voltage"), 32019: (100, "A", "PV2_Current"),
    32020: (10, "V", "PV3_Voltage"), 32021: (100, "A", "PV3_Current"),
    32022: (10, "V", "PV4_Voltage"), 32023: (100, "A", "PV4_Current"),
    32024: (10, "V", "PV5_Voltage"), 32025: (100, "A", "PV5_Current"),
    32026: (10, "V", "PV6_Voltage"), 32027: (100, "A", "PV6_Current"),
    32028: (10, "V", "PV7_Voltage"), 32029: (100, "A", "PV7_Current"),
    32030: (10, "V", "PV8_Voltage"), 32031: (100, "A", "PV8_Current"),
    32064: (1000, "kW", "Input_Power_DC"),
    32066: (10, "V", "Grid_L1_L2_Voltage"),
    32067: (10, "V", "Grid_L2_L3_Voltage"),
    32068: (10, "V", "Grid_L3_L1_Voltage"),
    32069: (10, "V", "Phase_A_Voltage"),
    32070: (10, "V", "Phase_B_Voltage"),
    32071: (10, "V", "Phase_C_Voltage"),
    32072: (1000, "A", "Phase_A_Current"),
    32074: (1000, "A", "Phase_B_Current"),
    32076: (1000, "A", "Phase_C_Current"),
    32078: (1000, "kW", "Peak_Active_Power_Day"),
    32080: (1, "W", "Active_Power"),
    32082: (1, "Var", "Reactive_Power"),
    32084: (1000, "", "Power_Factor"),
    32085: (100, "Hz", "Grid_Frequency"),
    32086: (100, "%", "Inverter_Efficiency"),
    32087: (10, "°C", "Internal_Temperature"),
    32088: (1000, "MΩ", "Insulation_Resistance"),
    32089: (1, "ENUM", "Device_Status"),
    32090: (1, "", "Fault_Code"),
    32106: (100, "kWh", "Total_Yield"),
    32114: (100, "kWh", "Daily_Yield"),
    # --- ENERGY STORAGE (37xxx) ---
    37001: (1, "W", "Storage_Charge_Discharge_Power"),
    37004: (10, "%", "Storage_SOC"),
    37015: (100, "kWh", "Storage_Daily_Charge"),
    37017: (100, "kWh", "Storage_Daily_Discharge"),
    37022: (10, "°C", "Storage_Temperature"),
    37052: (1, "String10", "Storage_SN"),
    37760: (10, "%", "Storage_System_SOC"),
    37765: (1, "W", "Storage_System_Power"),
    37780: (100, "kWh", "Storage_Total_Charge"),
    37784: (100, "kWh", "Storage_Total_Discharge"),
    # --- POWER METER ---
    37113: (1, "W", "Meter_Active_Power"),
    # --- SMARTLOGGER AGGREGATED (ID 10) ---
    40000: (1, "Epoch", "System_Time"),
    40521: (1000, "kW", "Total_Input_Power_Agg"),
    40525: (1000, "kW", "Total_Active_Power_Agg"),
    40532: (1000, "", "System_Power_Factor_Agg"),
    40544: (1000, "kVar", "Total_Reactive_Power_Agg"),
    40560: (10, "kWh", "Total_Yield_Agg"),
    40562: (10, "kWh", "Daily_Yield_Agg"),
    # --- CONTROL REGISTERS ---
    40120: (10, "kW", "Fixed_Active_Power_Derating"),
    40122: (1000, "PF", "Power_Factor_Setting"),
    40125: (10, "%", "Active_Power_Percentage_Derating"),
    40200: (1, "CMD", "Startup_Command"),
    40201: (1, "CMD", "Shutdown_Command"),
}

# Addresses that are 32-bit (2 registers)
_32BIT_ADDRS = {
    32064, 32072, 32074, 32076, 32078, 32080, 32082,
    32106, 32114, 37765, 37001, 37113, 40525, 40544, 40521, 40560, 40562,
}

# Signed 16-bit addresses
_SIGNED16_ADDRS = {32087, 32069, 32070, 32071}


# ── Helpers ───────────────────────────────────────────────────────────

def tcp_probe(host: str, port: int, timeout_s: float = 2.0) -> tuple[bool, str]:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout_s)
    try:
        s.connect((host, port))
        return True, "connected"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"
    finally:
        try:
            s.close()
        except Exception:
            pass


def decode_ascii(registers: list[int]) -> str:
    chars = []
    for reg in registers:
        chars.append(chr(reg >> 8))
        chars.append(chr(reg & 0xFF))
    return "".join(chars).strip("\x00")


def is_invalid(val: int, count: int) -> bool:
    if count == 1:
        # 0xFFFF = 65535, 0xFFFE = 65534, 0x8000 = 32768, 0x7FFF = 32767
        return val in (0xFFFF, 0xFFFE, 0x8000, 0x7FFF)
    if count == 2:
        return val in (0xFFFFFFFF, 0x80000000)
    return False


def decode_u32_be(registers: list[int]) -> int:
    return (registers[0] << 16) + registers[1]


def decode_i32_from_u32(u32: int) -> int:
    return u32 if u32 < (1 << 31) else u32 - (1 << 32)


def get_scaled_value(raw, gain: float | int, count: int):
    if isinstance(raw, str):
        return raw
    if is_invalid(raw, count):
        return None
    return raw / gain


# ── Tracers ───────────────────────────────────────────────────────────

def _make_tracers(enabled: bool):
    if not enabled:
        return None, None, None

    def trace_packet(is_tx: bool, packet: bytes) -> bytes:
        direction = "TX" if is_tx else "RX"
        logger.debug("[%s RAW] %s", direction, packet.hex())
        return packet

    def trace_pdu(is_tx: bool, pdu):
        direction = "TX" if is_tx else "RX"
        logger.debug("[%s PDU] %r", direction, pdu)
        return pdu

    def trace_connect(is_open: bool) -> None:
        logger.debug("[CONNECT] %s", "open" if is_open else "close")

    return trace_packet, trace_pdu, trace_connect


# ── Client factory ────────────────────────────────────────────────────

def make_client(host: str, port: int, *, timeout_s: float, retries: int,
                trace: bool, framer: str):
    from pymodbus.client import ModbusTcpClient

    trace_packet, trace_pdu, trace_connect = _make_tracers(trace)
    framer_type = None
    if framer:
        try:
            from pymodbus.framer import FramerType
            framer_type = {"socket": FramerType.SOCKET, "rtu": FramerType.RTU}.get(
                framer.lower(), FramerType.SOCKET
            )
        except Exception:
            framer_type = None

    kwargs = dict(
        host=host, port=port, timeout=timeout_s, retries=retries,
        trace_packet=trace_packet, trace_pdu=trace_pdu, trace_connect=trace_connect,
    )
    if framer_type is not None:
        kwargs["framer"] = framer_type

    return ModbusTcpClient(**kwargs)


# ── Register read wrappers ────────────────────────────────────────────

def _read_regs(client, func, address, count, slave_id):
    for kw in ("device_id", "slave", "unit"):
        try:
            return func(address=address, count=count, **{kw: slave_id})
        except TypeError:
            continue
    return func(address=address, count=count)


def read_input_registers(client, address, count, slave_id):
    return _read_regs(client, client.read_input_registers, address, count, slave_id)


def read_holding_registers(client, address, count, slave_id):
    return _read_regs(client, client.read_holding_registers, address, count, slave_id)


# ── Data collection ──────────────────────────────────────────────────

def collect_data(host: str, port: int, device_ids: list[int], *,
                 timeout_s: float = 1.2, retries: int = 0,
                 trace: bool = False, framer: str = "socket",
                 full: bool = False) -> list[dict]:
    """Poll all known registers for the given device IDs."""
    results = []
    timestamp = datetime.now()

    sorted_addrs = sorted(REGISTER_META.keys())

    for dev_id in device_ids:
        client = make_client(host, port, timeout_s=timeout_s, retries=retries,
                             trace=trace, framer=framer)
        try:
            if not client.connect():
                logger.error("Impossibile connettersi a %s:%s per device %s", host, port, dev_id)
                continue

            dev_label = f"{'Logger' if dev_id == 10 else 'Inverter'}_{dev_id}"

            # Full discovery mode
            if full:
                for start_addr, b_count in [(32000, 100), (37000, 100), (40500, 70)]:
                    res = read_holding_registers(client, start_addr, b_count, dev_id)
                    if res and not res.isError():
                        for b_idx in range(b_count):
                            curr_addr = start_addr + b_idx
                            if curr_addr in REGISTER_META:
                                continue
                            results.append({
                                "Timestamp": timestamp, "Device": dev_label,
                                "Address": curr_addr, "Parameter": f"Raw_Reg_{curr_addr}",
                                "Value": res.registers[b_idx], "Unit": "raw",
                            })

            # Metadata-driven polling
            i = 0
            while i < len(sorted_addrs):
                addr = sorted_addrs[i]
                gain, unit, desc = REGISTER_META[addr]

                is_32 = addr in _32BIT_ADDRS
                is_str = "String" in (unit or "")
                count = 2 if is_32 else (int(unit.replace("String", "")) if is_str else 1)

                res = read_holding_registers(client, addr, count, dev_id)
                if res and not res.isError():
                    regs = res.registers
                    if is_str:
                        val = decode_ascii(regs)
                    elif count == 2:
                        val = decode_i32_from_u32(decode_u32_be(regs))
                    else:
                        val = regs[0]
                        if addr in _SIGNED16_ADDRS:
                            val = decode_i32_from_u32(val << 16) >> 16

                    results.append({
                        "Timestamp": timestamp, "Device": dev_label,
                        "Address": addr, "Parameter": desc,
                        "Value": get_scaled_value(val, gain or 1, count),
                        "Unit": unit,
                    })

                i += 1
                while i < len(sorted_addrs) and sorted_addrs[i] < addr + count:
                    i += 1
        finally:
            client.close()

    return results
