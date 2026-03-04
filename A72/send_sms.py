import argparse
import sys

from modem_sms import GSMModemAT, ModemError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Invia SMS tramite chiavetta USB (AT commands)")
    parser.add_argument("--port", required=True, help="Porta seriale, es. /dev/ttyUSB2")
    parser.add_argument("--baud", type=int, default=115200, help="Baudrate seriale")
    parser.add_argument("--to", required=True, help="Numero destinatario, es. +3934XXXXXXX")
    parser.add_argument("--text", required=True, help="Testo SMS")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    modem = GSMModemAT(args.port, args.baud)

    try:
        modem.open()
        modem.initialize_sms_mode()
        result = modem.send_sms(args.to, args.text)
        print(f"SMS inviato: {result}")
        return 0
    except ModemError as exc:
        print(f"Errore modem: {exc}")
        return 2
    except Exception as exc:
        print(f"Errore inatteso: {exc}")
        return 3
    finally:
        modem.close()


if __name__ == "__main__":
    raise SystemExit(main())
