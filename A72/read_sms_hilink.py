import argparse
import time

from hilink_sms import HuaweiHiLinkSMS, HiLinkError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Lettura SMS via Huawei HiLink API")
    parser.add_argument("--url", default="http://192.168.8.1", help="URL modem HiLink")
    parser.add_argument("--box", type=int, default=1, help="BoxType: 1 inbox, 2 sent, 3 drafts")
    parser.add_argument("--count", type=int, default=20, help="Numero messaggi da leggere")
    parser.add_argument("--watch", action="store_true", help="Polling continuo")
    parser.add_argument("--interval", type=int, default=5, help="Intervallo polling in secondi")
    parser.add_argument("--delete-after-read", action="store_true", help="Elimina i messaggi letti")
    parser.add_argument("--unread-preferred", type=int, default=1, help="1 prefer unread")
    return parser


def print_messages(messages) -> None:
    if not messages:
        print("Nessun messaggio.")
        return
    for msg in messages:
        print("-" * 70)
        print(f"Index: {msg.index}")
        print(f"From: {msg.phone}")
        print(f"Date: {msg.date}")
        print(f"Status: {msg.smstat}")
        print(f"Text: {msg.content}")


def main() -> int:
    args = build_parser().parse_args()
    api = HuaweiHiLinkSMS(base_url=args.url)

    try:
        if not args.watch:
            messages = api.list_sms(box_type=args.box, read_count=args.count, unread_preferred=args.unread_preferred)
            print_messages(messages)
            if args.delete_after_read and messages:
                api.delete_sms([m.index for m in messages])
                print(f"Eliminati {len(messages)} messaggi")
            return 0

        print(f"Ascolto SMS su {args.url} ogni {args.interval}s...")
        seen = set()
        while True:
            messages = api.list_sms(box_type=args.box, read_count=args.count, unread_preferred=args.unread_preferred)
            new_messages = [m for m in messages if m.index not in seen]
            if new_messages:
                print_messages(new_messages)
                for msg in new_messages:
                    seen.add(msg.index)
                if args.delete_after_read:
                    api.delete_sms([m.index for m in new_messages])
                    print(f"Eliminati {len(new_messages)} messaggi")
            time.sleep(max(1, args.interval))

    except KeyboardInterrupt:
        print("Interrotto dall'utente")
        return 0
    except HiLinkError as exc:
        print(f"Errore HiLink: {exc}")
        return 2
    except Exception as exc:
        print(f"Errore inatteso: {exc}")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
