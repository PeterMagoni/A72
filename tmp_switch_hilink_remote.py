from pathlib import Path
import paramiko

HOST = "192.168.6.207"
USER = "pi"
PASSWORD = "solar@net"
REMOTE_CFG = "/home/pi/pi_corna/A72/teledistacco_config.yaml"
REMOTE_SCRIPT = "/home/pi/pi_corna/A72/teledistacco_sms_responder.py"

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username=USER, password=PASSWORD, timeout=10)

sftp = client.open_sftp()
sftp.put(str(Path("A72/teledistacco_config.yaml")), REMOTE_CFG)
sftp.put(str(Path("A72/teledistacco_sms_responder.py")), REMOTE_SCRIPT)
sftp.close()

commands = [
    "cd ~/pi_corna/A72 ; grep -E 'modem_type|type:|url:' teledistacco_config.yaml | sed -n '1,20p'",
    "cd ~/pi_corna/A72 ; pkill -f teledistacco_sms_responder.py || true ; rm -f /tmp/td_hilink.log ; nohup python3 -u teledistacco_sms_responder.py --config teledistacco_config.yaml > /tmp/td_hilink.log 2>&1 & sleep 2 ; sed -n '1,80p' /tmp/td_hilink.log ; pgrep -af teledistacco_sms_responder.py || true",
    "raspi-gpio get 17",
]

for i, cmd in enumerate(commands, 1):
    print(f"\n===== CMD {i} =====")
    print(cmd)
    stdin, stdout, stderr = client.exec_command(cmd, timeout=90)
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
