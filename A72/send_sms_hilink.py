import argparse

from hilink_sms import HuaweiHiLinkSMS, HiLinkError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Invio SMS via Huawei HiLink API")
    parser.add_argument("--url", default="http://192.168.8.1", help="URL modem HiLink")
    parser.add_argument("--to", required=True, help="Numero destinatario, es. +3934XXXXXXX")
    parser.add_argument("--text", required=True, help="Testo SMS")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    api = HuaweiHiLinkSMS(base_url=args.url)
    try:
        api.send_sms(args.to, args.text)
        print("SMS inviato con successo")
        return 0
    except HiLinkError as exc:
        print(f"Errore HiLink: {exc}")
        return 2
    except Exception as exc:
        print(f"Errore inatteso: {exc}")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
