import json
import paramiko

HOST = "192.168.6.207"
USER = "pi"
PASSWORD = "solar@net"
TELTONIKA = "192.168.6.208"
SMS_NUMBER = "00393427922612"
SMS_TEXT = "TEST_SEND_ONLY"

commands = [
    # 1) CGI GET classico
    (
        "CGI_GET_number_text",
        f"curl -sS -m 15 -i \"http://{TELTONIKA}/cgi-bin/sms_send?username=admin&password=Corna2025&number={SMS_NUMBER}&text={SMS_TEXT}\"",
    ),
    # 2) CGI GET con campi message/phone
    (
        "CGI_GET_phone_message",
        f"curl -sS -m 15 -i \"http://{TELTONIKA}/cgi-bin/sms_send?username=admin&password=Corna2025&phone={SMS_NUMBER}&message={SMS_TEXT}\"",
    ),
    # 3) CGI POST form
    (
        "CGI_POST_number_text",
        f"curl -sS -m 15 -i -X POST \"http://{TELTONIKA}/cgi-bin/sms_send\" -d \"username=admin&password=Corna2025&number={SMS_NUMBER}&text={SMS_TEXT}\"",
    ),
    # 4) JSON-RPC login
    (
        "JSONRPC_LOGIN",
        f"curl -sS -m 15 -i -H \"Content-Type: application/json\" -d '{{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"call\",\"params\":[\"00000000000000000000000000000000\",\"session\",\"login\",{{\"username\":\"admin\",\"password\":\"Corna2025\"}}]}}' http://{TELTONIKA}/ubus",
    ),
    # 5) JSON-RPC sms_send number/text
    (
        "JSONRPC_SMS_number_text",
        "python3 - <<'PY'\n"
        "import requests\n"
        "base='http://192.168.6.208/ubus'\n"
        "login={\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"call\",\"params\":[\"00000000000000000000000000000000\",\"session\",\"login\",{\"username\":\"admin\",\"password\":\"Corna2025\"}]}\n"
        "r=requests.post(base,json=login,timeout=15)\n"
        "print('login_status',r.status_code)\n"
        "print('login_json',r.text)\n"
        "j=r.json()\n"
        "sid=j.get('result',[None,{}])[1].get('ubus_rpc_session','') if isinstance(j.get('result'),list) and len(j.get('result'))>1 else ''\n"
        "if not sid:\n"
        "    raise SystemExit(2)\n"
        "payload={\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"call\",\"params\":[sid,\"gsm.modem0\",\"sms_send\",{\"number\":\"00393427922612\",\"text\":\"TEST_SEND_ONLY\"}]}\n"
        "r2=requests.post(base,json=payload,timeout=15)\n"
        "print('sms_status',r2.status_code)\n"
        "print('sms_json',r2.text)\n"
        "PY",
    ),
    # 6) JSON-RPC sms_send phone/message
    (
        "JSONRPC_SMS_phone_message",
        "python3 - <<'PY'\n"
        "import requests\n"
        "base='http://192.168.6.208/ubus'\n"
        "login={\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"call\",\"params\":[\"00000000000000000000000000000000\",\"session\",\"login\",{\"username\":\"admin\",\"password\":\"Corna2025\"}]}\n"
        "r=requests.post(base,json=login,timeout=15)\n"
        "j=r.json()\n"
        "sid=j.get('result',[None,{}])[1].get('ubus_rpc_session','') if isinstance(j.get('result'),list) and len(j.get('result'))>1 else ''\n"
        "if not sid:\n"
        "    raise SystemExit(2)\n"
        "payload={\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"call\",\"params\":[sid,\"gsm.modem0\",\"sms_send\",{\"phone\":\"00393427922612\",\"message\":\"TEST_SEND_ONLY\"}]}\n"
        "r2=requests.post(base,json=payload,timeout=15)\n"
        "print('sms_status',r2.status_code)\n"
        "print('sms_json',r2.text)\n"
        "PY",
    ),
]

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=10)

for name, cmd in commands:
    print(f"\n===== {name} =====")
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=90)
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    code = stdout.channel.recv_exit_status()
    print(f"exit={code}")
    if out.strip():
        print(out)
    if err.strip():
        print("STDERR:")
        print(err)

ssh.close()
