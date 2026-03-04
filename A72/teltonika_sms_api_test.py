import argparse
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import requests
from requests import RequestException
from requests import Timeout as RequestsTimeout


def log(level: str, message: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] [{level}] {message}")


@dataclass
class TokenState:
    token: str
    expires_at: datetime
    token_kind: str


class TeltonikaSmsApiClient:
    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        modem_id: str = "1-1",
        timeout_seconds: float = 10.0,
        send_timeout_seconds: float = 30.0,
        send_retries: int = 3,
        login_retries: int = 2,
        retry_backoff_seconds: float = 2.0,
        preflight_enabled: bool = True,
    ):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.modem_id = modem_id
        self.timeout_seconds = timeout_seconds
        self.send_timeout_seconds = max(float(timeout_seconds), float(send_timeout_seconds))
        self.send_retries = max(1, int(send_retries))
        self.login_retries = max(1, int(login_retries))
        self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))
        self.preflight_enabled = bool(preflight_enabled)
        self.session = requests.Session()
        self.token_state: Optional[TokenState] = None
        self.send_mode = "auto"
        self.cgi_send_path = "/cgi-bin/sms_send"

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def _extract_token_and_ttl(self, payload: dict[str, Any]) -> TokenState:
        candidates = [
            payload,
            payload.get("data", {}) if isinstance(payload.get("data", {}), dict) else {},
            payload.get("result", {}) if isinstance(payload.get("result", {}), dict) else {},
        ]

        token = ""
        ttl_seconds = 300

        token_keys = ["ubus_rpc_session", "token", "access_token", "jwt", "id", "session"]
        ttl_keys = ["expires", "expires_in", "ttl", "timeout", "valid_for"]
        token_kind = "bearer"

        for obj in candidates:
            for key in token_keys:
                value = obj.get(key)
                if isinstance(value, str) and value.strip():
                    token = value.strip()
                    if key == "ubus_rpc_session":
                        token_kind = "ubus"
                    break
            if token:
                break

        for obj in candidates:
            for key in ttl_keys:
                value = obj.get(key)
                if isinstance(value, (int, float)) and value > 0:
                    ttl_seconds = int(value)
                    break
            if ttl_seconds != 300:
                break

        if not token:
            raise RuntimeError(f"Token non trovato nella risposta login: {payload}")

        expires_at = datetime.now(timezone.utc) + timedelta(seconds=max(30, ttl_seconds - 15))
        return TokenState(token=token, expires_at=expires_at, token_kind=token_kind)

    def login(self, force: bool = False) -> None:
        if not force and self.token_state and datetime.now(timezone.utc) < self.token_state.expires_at:
            return

        payload = {"username": self.username, "password": self.password}
        last_error: Optional[Exception] = None

        for attempt in range(1, self.login_retries + 1):
            try:
                log("INFO", f"Login API attempt {attempt}/{self.login_retries}")
                response = self.session.post(
                    self._url("/api/login"),
                    json=payload,
                    timeout=self.timeout_seconds,
                )
                response.raise_for_status()
                data = response.json()
                self.token_state = self._extract_token_and_ttl(data)
                log("INFO", "Login API riuscito, token aggiornato")
                return
            except Exception as exc:
                last_error = exc
                log("WARN", f"Login fallito: {exc}")
                if attempt < self.login_retries:
                    time.sleep(self.retry_backoff_seconds)

        raise RuntimeError(f"Login API non riuscito dopo {self.login_retries} tentativi: {last_error}")

    def _auth_headers(self) -> dict[str, str]:
        if not self.token_state:
            raise RuntimeError("Token non disponibile, eseguire login")
        return {
            "Authorization": f"Bearer {self.token_state.token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _send_sms_via_webapi(self, number: str, message: str) -> tuple[bool, str]:
        body = {
            "data": {
                "number": number,
                "message": message,
                "modem": self.modem_id,
            }
        }
        response = self.session.post(
            self._url("/api/services/sms_send"),
            json=body,
            headers=self._auth_headers(),
            timeout=(3, self.send_timeout_seconds),
        )

        if response.status_code == 401:
            return False, "401"

        if response.status_code == 404:
            try:
                payload = response.json()
                errors = payload.get("errors", [])
                if errors and isinstance(errors, list):
                    msg = str(errors[0].get("error", "")).lower()
                    if "not implemented" in msg:
                        return False, "not_implemented"
            except Exception:
                pass

        response.raise_for_status()
        data = response.json() if response.content else {}
        success = bool(data.get("success", True))
        if not success:
            raise RuntimeError(f"API risponde success=false: {data}")
        return True, f"webapi:{data}"

    def _send_sms_via_ubus(self, number: str, message: str) -> tuple[bool, str]:
        payload = self._ubus_call("gsm.modem0", "send_sms", {"number": number, "text": message})
        result = payload.get("result")
        if isinstance(result, list) and result:
            code = result[0]
            if code in (0, "0"):
                return True, f"ubus:{payload}"
            raise RuntimeError(f"ubus send_sms fallito codice={code} payload={payload}")

        return True, f"ubus:{payload}"

    def _send_sms_via_cgi_bridge(self, number: str, message: str) -> tuple[bool, str]:
        if not self.token_state:
            raise RuntimeError("Sessione non disponibile")

        params = {
            "username": self.username,
            "password": self.password,
            "number": number,
            "text": message,
            "sessionid": self.token_state.token,
            "sid": self.token_state.token,
        }

        response = self.session.get(
            self._url(self.cgi_send_path),
            params=params,
            timeout=(3, self.send_timeout_seconds),
        )

        if response.status_code == 401:
            return False, "401"

        response.raise_for_status()
        body = (response.text or "").strip()
        body_l = body.lower()

        if not body:
            return True, "cgi:empty_response"
        if "ok" in body_l or "success" in body_l or '"success":true' in body_l:
            return True, f"cgi:{body}"
        if "unauthorized" in body_l or "forbidden" in body_l or "invalid" in body_l:
            return False, f"cgi_auth_error:{body}"

        return True, f"cgi:{body}"

    def _ubus_call(self, service: str, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if not self.token_state:
            raise RuntimeError("Sessione ubus non disponibile")

        body = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "call",
            "params": [self.token_state.token, service, method, params],
        }
        response = self.session.post(
            self._url("/ubus"),
            json=body,
            timeout=(3, self.send_timeout_seconds),
        )
        response.raise_for_status()
        payload = response.json() if response.content else {}
        if "error" in payload:
            raise RuntimeError(f"ubus JSON-RPC error: {payload['error']}")
        return payload

    def run_preflight(self) -> None:
        log("INFO", "Preflight modem SMS: set text mode + check stato")
        try:
            self._ubus_call("gsm.modem0", "set_sms_mode", {"mode": "text"})
        except Exception as exc:
            log("WARN", f"Preflight set_sms_mode non riuscito: {exc}")

        try:
            sms_mode = self._ubus_call("gsm.modem0", "get_sms_mode", {})
            log("INFO", f"Preflight get_sms_mode: {sms_mode}")
        except Exception as exc:
            log("WARN", f"Preflight get_sms_mode non riuscito: {exc}")

        try:
            sms_fmt = self._ubus_call("gsm.modem0", "get_ltesms_format", {})
            log("INFO", f"Preflight get_ltesms_format: {sms_fmt}")
        except Exception as exc:
            log("WARN", f"Preflight get_ltesms_format non riuscito: {exc}")

        try:
            storage = self._ubus_call("gsm.modem0", "get_msg_storage", {})
            log("INFO", f"Preflight get_msg_storage: {storage}")
        except Exception as exc:
            log("WARN", f"Preflight get_msg_storage non riuscito: {exc}")

    def send_sms(self, number: str, message: str) -> bool:
        last_error: Optional[Exception] = None
        preflight_done = False

        for attempt in range(1, self.send_retries + 1):
            try:
                self.login(force=False)
                log("INFO", f"Invio SMS attempt {attempt}/{self.send_retries} -> {number} mode={self.send_mode}")

                if self.preflight_enabled and not preflight_done and self.send_mode in ("auto", "ubus", "cgi"):
                    self.run_preflight()
                    preflight_done = True

                if self.send_mode in ("auto", "webapi"):
                    ok, detail = self._send_sms_via_webapi(number, message)
                    if ok:
                        log("INFO", f"SMS inviato con successo ({detail})")
                        return True
                    if detail == "401":
                        log("WARN", "Token scaduto/non valido, refresh token")
                        self.login(force=True)
                        raise RuntimeError("Token rinnovato, riprovo invio")
                    if detail == "not_implemented" and self.send_mode == "auto":
                        log("WARN", "Endpoint Web API SMS non implementato, fallback a ubus")
                    elif detail == "not_implemented" and self.send_mode == "webapi":
                        raise RuntimeError("Endpoint /api/services/sms_send non implementato su questo firmware")

                if self.send_mode in ("auto", "cgi"):
                    ok, detail = self._send_sms_via_cgi_bridge(number, message)
                    if ok:
                        log("INFO", f"SMS inviato con successo ({detail})")
                        return True
                    if detail == "401":
                        log("WARN", "Sessione CGI non valida, refresh token")
                        self.login(force=True)
                        raise RuntimeError("Token rinnovato, riprovo invio")
                    if self.send_mode == "auto":
                        log("WARN", f"Bridge CGI non conclusivo ({detail}), fallback a ubus")
                    else:
                        raise RuntimeError(f"Invio CGI fallito: {detail}")

                ok, detail = self._send_sms_via_ubus(number, message)
                if ok:
                    log("INFO", f"SMS inviato con successo ({detail})")
                    return True

                return True

            except Exception as exc:
                last_error = exc
                if isinstance(exc, RequestsTimeout):
                    log("ERROR", f"Invio timeout: {exc}")
                elif isinstance(exc, RequestException):
                    log("ERROR", f"Invio errore HTTP: {exc}")
                else:
                    log("ERROR", f"Invio fallito: {exc}")
                if attempt < self.send_retries:
                    delay = self.retry_backoff_seconds * attempt
                    log("INFO", f"Retry tra {delay:.1f}s")
                    time.sleep(delay)

        log("ERROR", f"Invio non riuscito dopo {self.send_retries} tentativi: {last_error}")
        return False


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Test invio SMS Teltonika via Web API (/api/login + /api/services/sms_send)")
    parser.add_argument("--url", default="http://192.168.6.208", help="Base URL Teltonika")
    parser.add_argument("--user", default="admin", help="Username API")
    parser.add_argument("--password", default="Corna2025", help="Password API")
    parser.add_argument("--modem", default="1-1", help="Modem ID (es: 1-1)")
    parser.add_argument("--to", required=True, help="Numero destinatario in formato E.164 (es: +3934...) ")
    parser.add_argument("--message", required=True, help="Testo SMS")
    parser.add_argument("--timeout", type=float, default=10.0, help="Timeout HTTP secondi")
    parser.add_argument("--send-timeout", type=float, default=30.0, help="Timeout invio SMS secondi (operazione modem)")
    parser.add_argument("--send-retries", type=int, default=3, help="Tentativi invio SMS")
    parser.add_argument("--login-retries", type=int, default=2, help="Tentativi login")
    parser.add_argument("--retry-backoff", type=float, default=2.0, help="Backoff base retry in secondi")
    parser.add_argument("--no-preflight", action="store_true", help="Disabilita preflight modem SMS prima dell'invio")
    parser.add_argument(
        "--mode",
        choices=["auto", "webapi", "cgi", "ubus"],
        default="auto",
        help="Modalita invio: auto (webapi->cgi->ubus), solo webapi, solo cgi, solo ubus",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    client = TeltonikaSmsApiClient(
        base_url=args.url,
        username=args.user,
        password=args.password,
        modem_id=args.modem,
        timeout_seconds=args.timeout,
        send_timeout_seconds=args.send_timeout,
        send_retries=args.send_retries,
        login_retries=args.login_retries,
        retry_backoff_seconds=args.retry_backoff,
        preflight_enabled=not args.no_preflight,
    )
    client.send_mode = args.mode

    ok = client.send_sms(number=args.to, message=args.message)
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
