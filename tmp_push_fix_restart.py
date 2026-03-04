from pathlib import Path
import paramiko

HOST = "192.168.6.207"
USER = "pi"
PASSWORD = "solar@net"

local = Path(r"c:\Users\peter.CORNASRL\Documents\pi_corna\A72\teledistacco_sms_responder.py")
remote = "/home/pi/pi_corna/A72/teledistacco_sms_responder.py"

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=10)

sftp = ssh.open_sftp()
sftp.put(str(local), remote)
sftp.close()

cmds = [
    "cd ~/pi_corna/A72 ; python3 -m py_compile teledistacco_sms_responder.py",
    "cd ~/pi_corna/A72 ; pkill -f teledistacco_sms_responder.py || true",
    "cd ~/pi_corna/A72 ; python3 teledistacco_sms_responder.py --config teledistacco_config.yaml --prime",
    "cd ~/pi_corna/A72 ; nohup python3 -u teledistacco_sms_responder.py --config teledistacco_config.yaml > /tmp/teledistacco_hilink.log 2>&1 & sleep 2 ; pgrep -af teledistacco_sms_responder.py || true",
    "cd ~/pi_corna/A72 ; sed -n '1,80p' /tmp/teledistacco_hilink.log",
    "raspi-gpio get 17",
]

for i, cmd in enumerate(cmds, 1):
    print(f"\n===== STEP {i} =====")
    print(cmd)
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=120)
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

ssh.close()
