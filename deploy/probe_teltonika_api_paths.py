import json
import requests

BASE = "http://192.168.6.208"
USER = "admin"
PASSWORD = "Corna2025"

PATHS = [
    "/api/login",
    "/api",
    "/api/messages",
    "/api/messages/actions",
    "/api/messages/actions/send",
    "/api/sms",
    "/api/mobile",
    "/api/system/device/status",
    "/api/openapi.json",
    "/api/docs",
]


def short(text: str) -> str:
    return (text or "").replace("\n", " ")[:220]


s = requests.Session()
login = s.post(f"{BASE}/api/login", json={"username": USER, "password": PASSWORD}, timeout=10)
print("LOGIN", login.status_code, short(login.text))
login.raise_for_status()
data = login.json()

token = (
    (data.get("data", {}) if isinstance(data.get("data", {}), dict) else {}).get("token")
    or data.get("token")
    or (data.get("result", {}) if isinstance(data.get("result", {}), dict) else {}).get("token")
)

print("TOKEN_FOUND", bool(token))
headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

for path in PATHS[1:]:
    try:
        r = s.get(f"{BASE}{path}", headers=headers, timeout=10)
        print(path, r.status_code, short(r.text))
    except Exception as exc:
        print(path, "ERR", exc)

candidates = [
    "/api/messages/actions/send",
    "/api/messages/send",
    "/api/sms/send",
    "/api/mobile/messages/send",
]
payload = {
    "data": {
        "number": "+393427922612",
        "message": "TEST PROBE",
        "modem": "1-1",
    }
}

for path in candidates:
    try:
        r = s.post(f"{BASE}{path}", headers={**headers, "Content-Type": "application/json"}, json=payload, timeout=10)
        print("POST", path, r.status_code, short(r.text))
    except Exception as exc:
        print("POST", path, "ERR", exc)
