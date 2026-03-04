"""Quick check: what's on the Pi right now."""
import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect("192.168.6.207", username="pi", password="solar@net", timeout=10)

transport = ssh.get_transport()
ch = transport.open_session()
ch.set_combine_stderr(True)
ch.settimeout(30)
ch.exec_command("ls -la /home/pi/teledistacco/ && md5sum /home/pi/teledistacco/*.py /home/pi/teledistacco/*.yaml 2>/dev/null")

import time
while True:
    if ch.recv_ready():
        data = ch.recv(8192)
        if not data: break
        print(data.decode("utf-8", errors="replace"), end="")
    elif ch.exit_status_ready():
        while ch.recv_ready():
            print(ch.recv(8192).decode("utf-8", errors="replace"), end="")
        break
    else:
        time.sleep(0.3)

ch.close()
ssh.close()
