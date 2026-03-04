import requests
import json

BASE = 'http://192.168.6.208/ubus'
USER = 'admin'
PWD = 'Corna2025'


def rpc(session, service, method, payload):
    body = {
        'jsonrpc': '2.0',
        'id': 1,
        'method': 'call',
        'params': [session, service, method, payload],
    }
    r = requests.post(BASE, json=body, timeout=20)
    r.raise_for_status()
    return r.json()

login = rpc('00000000000000000000000000000000', 'session', 'login', {'username': USER, 'password': PWD})
print('LOGIN:', json.dumps(login)[:500])
res = login.get('result', [])
sid = res[1].get('ubus_rpc_session') if isinstance(res, list) and len(res) > 1 and isinstance(res[1], dict) else None
if not sid:
    raise SystemExit('No session id')

probes = [
    ('file', 'exec', {'command': 'ubus', 'params': ['-v', 'list', 'gsm.modem0']}),
    ('file', 'exec', {'command': 'ubus', 'params': ['-v', 'list', 'gsm']}),
    ('file', 'exec', {'command': 'ubus', 'params': ['-v', 'list', 'gsmd']}),
    ('file', 'exec', {'command': 'ubus', 'params': ['-v', 'list', 'vuci.services.mobile_utilities']}),
    ('file', 'exec', {'command': 'ubus', 'params': ['-v', 'list', 'vuci.services.mobile_utilities.sms_messages.send']}),
]

for service, method, payload in probes:
    print('\n=== PROBE', service, method, payload)
    out = rpc(sid, service, method, payload)
    print(json.dumps(out)[:5000])

# direct method guesses
candidates = [
    {'number': '00393427922612', 'text': 'TEST_SIG'},
    {'number': '00393427922612', 'message': 'TEST_SIG'},
    {'phone': '00393427922612', 'text': 'TEST_SIG'},
    {'phone': '00393427922612', 'message': 'TEST_SIG'},
    {'sms': {'number': '00393427922612', 'text': 'TEST_SIG'}},
]

for payload in candidates:
    print('\n=== TRY gsm.modem0 sms_send', payload)
    out = rpc(sid, 'gsm.modem0', 'sms_send', payload)
    print(out)
