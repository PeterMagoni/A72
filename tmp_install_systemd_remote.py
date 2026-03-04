from pathlib import Path
import paramiko

HOST = "192.168.6.207"
USER = "pi"
PASSWORD = "solar@net"

files = {
    Path(r"c:\Users\peter.CORNASRL\Documents\pi_corna\A72\teledistacco-hilink.service"): "/home/pi/pi_corna/A72/teledistacco-hilink.service",
    Path(r"c:\Users\peter.CORNASRL\Documents\pi_corna\A72\install_teledistacco_systemd.sh"): "/home/pi/pi_corna/A72/install_teledistacco_systemd.sh",
    Path(r"c:\Users\peter.CORNASRL\Documents\pi_corna\A72\teledistacco_sms_responder.py"): "/home/pi/pi_corna/A72/teledistacco_sms_responder.py",
    Path(r"c:\Users\peter.CORNASRL\Documents\pi_corna\A72\teledistacco_config.yaml"): "/home/pi/pi_corna/A72/teledistacco_config.yaml",
}

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=10)

sftp = ssh.open_sftp()
for src, dst in files.items():
    sftp.put(str(src), dst)
sftp.close()

cmds = [
    "cd ~/pi_corna/A72 && chmod +x install_teledistacco_systemd.sh",
    "cd ~/pi_corna/A72 && ./install_teledistacco_systemd.sh",
    "sudo systemctl status teledistacco-hilink.service --no-pager -l",
    "pgrep -af teledistacco_sms_responder.py || true",
    "raspi-gpio get 17 || true",
]

for i, cmd in enumerate(cmds, 1):
    print(f"\n===== STEP {i} =====")
    print(cmd)
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=180)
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
