import argparse
import time
from datetime import datetime

from pymodbus.client import ModbusTcpClient


def log(level: str, msg: str) -> None:
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] [{level}] {msg}")


def text_to_registers(text: str, reg_count: int) -> list[int]:
    raw = text.encode("ascii", errors="ignore")
    max_len = reg_count * 2
    raw = raw[:max_len]
    raw = raw + b"\x00" * (max_len - len(raw))

    regs: list[int] = []
    for i in range(0, len(raw), 2):
        regs.append((raw[i] << 8) | raw[i + 1])
    return regs


def write_or_raise(result, label: str) -> None:
    if result is None or result.isError():
        raise RuntimeError(f"{label} failed: {result}")


def send_sms_modbus(
    host: str,
    port: int,
    device_id: int,
    number: str,
    message: str,
    timeout: float,
    addr_shift: int,
    pulse_seconds: float,
) -> None:
    reg_trigger = 396 + addr_shift
    reg_phone = 397 + addr_shift
    reg_text = 407 + addr_shift

    phone_regs = text_to_registers(number, 10)
    text_regs = text_to_registers(message, 80)

    log("INFO", f"Connect Modbus TCP {host}:{port} device_id={device_id}")
    client = ModbusTcpClient(host=host, port=port, timeout=timeout)

    try:
        if not client.connect():
            raise RuntimeError("Connessione Modbus TCP non riuscita")

        log("INFO", f"Write phone regs {reg_phone}-{reg_phone + 9}: {number}")
        r1 = client.write_registers(address=reg_phone, values=phone_regs, device_id=device_id)
        write_or_raise(r1, "write phone")

        log("INFO", f"Write text regs {reg_text}-{reg_text + 79}: {message}")
        r2 = client.write_registers(address=reg_text, values=text_regs, device_id=device_id)
        write_or_raise(r2, "write text")

        log("INFO", f"Trigger send @ reg {reg_trigger} = 1")
        r3 = client.write_register(address=reg_trigger, value=1, device_id=device_id)
        write_or_raise(r3, "write trigger=1")

        if pulse_seconds > 0:
            time.sleep(pulse_seconds)
            log("INFO", f"Reset trigger @ reg {reg_trigger} = 0")
            r4 = client.write_register(address=reg_trigger, value=0, device_id=device_id)
            write_or_raise(r4, "write trigger=0")

        log("INFO", "Comando SMS Modbus inviato")
    finally:
        client.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Test invio SMS RUT240 via Modbus TCP")
    parser.add_argument("--host", default="192.168.6.208", help="IP router Teltonika")
    parser.add_argument("--port", type=int, default=502, help="Porta Modbus TCP")
    parser.add_argument("--device-id", type=int, default=1, help="Modbus device_id/unit id")
    parser.add_argument("--to", required=True, help="Numero destinatario (es: +3934...)")
    parser.add_argument("--message", required=True, help="Testo SMS")
    parser.add_argument("--timeout", type=float, default=5.0, help="Timeout socket secondi")
    parser.add_argument(
        "--addr-shift",
        type=int,
        default=0,
        help="Shift indirizzi Modbus (0 usa 396/397/407; -1 se il server usa offset zero-based)",
    )
    parser.add_argument("--pulse", type=float, default=0.3, help="Durata impulso trigger in secondi (0 per non resettare)")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        send_sms_modbus(
            host=args.host,
            port=args.port,
            device_id=args.device_id,
            number=args.to,
            message=args.message,
            timeout=args.timeout,
            addr_shift=args.addr_shift,
            pulse_seconds=args.pulse,
        )
        return 0
    except Exception as exc:
        log("ERROR", str(exc))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
