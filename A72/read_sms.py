import argparse
import time

from modem_sms import GSMModemAT, ModemError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Legge SMS tramite chiavetta USB (AT commands)")
    parser.add_argument("--port", required=True, help="Porta seriale, es. /dev/ttyUSB2")
    parser.add_argument("--baud", type=int, default=115200, help="Baudrate seriale")
    parser.add_argument("--status", default="REC UNREAD", help="Filtro: REC UNREAD, REC READ, ALL")
    parser.add_argument("--watch", action="store_true", help="Polling continuo")
    parser.add_argument("--interval", type=int, default=5, help="Intervallo polling in secondi")
    parser.add_argument("--delete-after-read", action="store_true", help="Cancella SMS letti")
    return parser


def print_messages(messages) -> None:
    if not messages:
        print("Nessun messaggio.")
        return

    for msg in messages:
        print("-" * 70)
        print(f"Index: {msg.index}")
        print(f"Status: {msg.status}")
        print(f"From: {msg.sender}")
        print(f"Timestamp: {msg.timestamp}")
        print(f"Text: {msg.text}")


def main() -> int:
    args = build_parser().parse_args()
    modem = GSMModemAT(args.port, args.baud)

    try:
        modem.open()
        modem.initialize_sms_mode()

        if not args.watch:
            messages = modem.list_sms(args.status)
            print_messages(messages)
            if args.delete_after_read:
                for msg in messages:
                    modem.delete_sms(msg.index)
                    print(f"Messaggio {msg.index} eliminato")
            return 0

        print(f"In ascolto SMS su {args.port} ogni {args.interval}s...")
        seen = set()
        while True:
            messages = modem.list_sms(args.status)
            new_messages = [m for m in messages if m.index not in seen]
            if new_messages:
                print_messages(new_messages)
                for msg in new_messages:
                    seen.add(msg.index)
                    if args.delete_after_read:
                        modem.delete_sms(msg.index)
                        print(f"Messaggio {msg.index} eliminato")
            time.sleep(max(1, args.interval))

    except KeyboardInterrupt:
        print("Interrotto dall'utente")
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
