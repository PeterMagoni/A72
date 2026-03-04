from pathlib import Path
import paramiko

HOST = "192.168.6.207"
USER = "pi"
PASSWORD = "solar@net"
REMOTE_DIR = "/home/pi/pi_corna/A72"

local_files = {
    Path("A72/teledistacco_sms_responder.py"): f"{REMOTE_DIR}/teledistacco_sms_responder.py",
    Path("A72/teledistacco_config.yaml"): f"{REMOTE_DIR}/teledistacco_config.yaml",
}

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=10)

sftp = ssh.open_sftp()
for src, dst in local_files.items():
    if not src.exists():
        raise FileNotFoundError(src)
    print(f"UPLOAD {src} -> {dst}")
    sftp.put(str(src), dst)
sftp.close()

commands = [
    "cd ~/pi_corna/A72 ; python3 -m py_compile teledistacco_sms_responder.py",
    "cd ~/pi_corna/A72 ; grep -n -A20 '^hardware:' teledistacco_config.yaml",
    "cd ~/pi_corna/A72 ; pkill -f teledistacco_sms_responder.py || true ; rm -f /tmp/td.log ; nohup python3 -u teledistacco_sms_responder.py --config teledistacco_config.yaml > /tmp/td.log 2>&1 & sleep 2 ; ls -l /tmp/td.log ; sed -n '1,120p' /tmp/td.log ; pgrep -af teledistacco_sms_responder.py || true",
    "raspi-gpio get 17",
    "python3 - <<'PY'\nimport urllib.request, json\nurl='http://127.0.0.1:5000/sms/webhook'\ndef post(payload):\n    data=json.dumps(payload).encode('utf-8')\n    req=urllib.request.Request(url, data=data, headers={'Content-Type':'application/json'})\n    with urllib.request.urlopen(req, timeout=8) as r:\n        print(r.read().decode())\npost({'from':'+393427922612','text':'DISTACCO utenza IT001Eufficio'})\npost({'from':'+393427922612','text':'RIPRISTINO utenza IT001Eufficio'})\nPY",
    "cd ~/pi_corna/A72 ; tail -n 6 teledistacco_audit.jsonl",
    "raspi-gpio get 17",
    "cd ~/pi_corna/A72 ; python3 teledistacco_sms_responder.py --config teledistacco_config.yaml --once 2>&1 | sed -n '1,120p'",
]

for i, cmd in enumerate(commands, 1):
    print(f"\n===== STEP {i} =====")
    print(cmd)
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=90)
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    if out.strip():
        print("--- STDOUT ---")
        print(out)
    if err.strip():
        print("--- STDERR ---")
        print(err)

ssh.close()
