import paramiko

HOST = "192.168.6.207"
USER = "pi"
PASSWORD = "solar@net"

COMMANDS = [
    "hostname; whoami; pwd",
    "cd ~/pi_corna/A72 ; grep -n -A20 '^hardware:' teledistacco_config.yaml || true",
    "cd ~/pi_corna/A72 ; python3 -c \"import importlib.util; print('RPi.GPIO=', bool(importlib.util.find_spec('RPi.GPIO')));\"",
    "cd ~/pi_corna/A72 ; pkill -f teledistacco_sms_responder.py || true ; rm -f /tmp/td.log ; sleep 1 ; nohup python3 -u teledistacco_sms_responder.py --config teledistacco_config.yaml > /tmp/td.log 2>&1 & sleep 2 ; sed -n '1,80p' /tmp/td.log ; pgrep -af teledistacco_sms_responder.py || true",
    "cd ~/pi_corna/A72 ; python3 - <<'PY'\nfrom pathlib import Path\np=Path('teledistacco_config.yaml')\nprint('exists=',p.exists(),'size=',p.stat().st_size if p.exists() else -1)\nprint(p.read_text(encoding='utf-8'))\nPY",
    "raspi-gpio get 17",
    "python3 -c \"import RPi.GPIO as G, time; G.setwarnings(False); G.setmode(G.BCM); G.setup(17, G.OUT, initial=G.LOW); print('after_setup');\" ; raspi-gpio get 17 ; python3 -c \"import RPi.GPIO as G; G.setwarnings(False); G.setmode(G.BCM); G.setup(17, G.OUT); G.output(17, 1); print('set_high');\" ; raspi-gpio get 17 ; python3 -c \"import RPi.GPIO as G; G.setwarnings(False); G.setmode(G.BCM); G.setup(17, G.OUT); G.output(17, 0); print('set_low'); G.cleanup();\" ; raspi-gpio get 17",
]

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username=USER, password=PASSWORD, timeout=10)

for i, cmd in enumerate(COMMANDS, 1):
    print(f"\n===== CMD {i} =====")
    print(cmd)
    stdin, stdout, stderr = client.exec_command(cmd, timeout=60)
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    if out.strip():
        print("--- STDOUT ---")
        print(out)
    if err.strip():
        print("--- STDERR ---")
        print(err)

client.close()
