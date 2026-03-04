import paramiko

HOST = "192.168.6.207"
USER = "pi"
PASSWORD = "solar@net"

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username=USER, password=PASSWORD, timeout=10)

commands = [
    "python3 -c \"import importlib.util; print('flask=', bool(importlib.util.find_spec('flask')))\"",
    "python3 -m pip install --user flask",
    "python3 -c \"import flask; print('flask_version=', flask.__version__)\"",
    "cd ~/pi_corna/A72 ; pkill -f teledistacco_sms_responder.py || true ; rm -f /tmp/td.log ; nohup python3 -u teledistacco_sms_responder.py --config teledistacco_config.yaml > /tmp/td.log 2>&1 & sleep 2 ; sed -n '1,80p' /tmp/td.log ; pgrep -af teledistacco_sms_responder.py || true",
    "raspi-gpio get 17",
    "python3 - <<'PY'\nimport urllib.request, json\nurl='http://127.0.0.1:5000/sms/webhook'\nfor payload in [\n    {'from':'+393427922612','text':'DISTACCO utenza IT001Eufficio'},\n    {'from':'+393427922612','text':'RIPRISTINO utenza IT001Eufficio'},\n]:\n    req=urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'), headers={'Content-Type':'application/json'})\n    with urllib.request.urlopen(req, timeout=8) as r:\n        print(r.read().decode('utf-8','replace'))\nPY",
    "cd ~/pi_corna/A72 ; tail -n 6 teledistacco_audit.jsonl",
    "raspi-gpio get 17",
]

for i, cmd in enumerate(commands, 1):
    print(f"\n===== CMD {i} =====\n{cmd}")
    stdin, stdout, stderr = client.exec_command(cmd, timeout=180)
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    code = stdout.channel.recv_exit_status()
    print(f"exit={code}")
    if out.strip():
        print("--- STDOUT ---")
        print(out)
    if err.strip():
        print("--- STDERR ---")
        print(err)

client.close()
