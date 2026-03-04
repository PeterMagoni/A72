from pathlib import Path
import hashlib
import paramiko

HOST='192.168.6.207'
USER='pi'
PASSWORD='solar@net'

local = Path(r'c:\Users\peter.CORNASRL\Documents\pi_corna\A72\teltonika\teledistacco_config_teltonika.yaml')
remote = '/home/pi/pi_corna/A72/teltonika/teledistacco_config_teltonika.yaml'

local_hash = hashlib.sha256(local.read_bytes()).hexdigest()

ssh=paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=10)

sftp=ssh.open_sftp()
sftp.put(str(local), remote)
sftp.close()

cmds = [
    "sha256sum /home/pi/pi_corna/A72/teltonika/teledistacco_config_teltonika.yaml | awk '{print $1}'",
    "grep -n -E 'username:|password:|webhook_token:' /home/pi/pi_corna/A72/teltonika/teledistacco_config_teltonika.yaml",
    "echo 'solar@net' | sudo -S systemctl restart teledistacco-teltonika.service",
    "echo 'solar@net' | sudo -S systemctl is-active teledistacco-teltonika.service",
]

print('LOCAL_SHA256', local_hash)
for i, c in enumerate(cmds, 1):
    stdin, stdout, stderr = ssh.exec_command(c, timeout=60)
    out = stdout.read().decode('utf-8','replace').strip()
    err = stderr.read().decode('utf-8','replace').strip()
    code = stdout.channel.recv_exit_status()
    print(f'STEP {i} exit={code}')
    if out:
        print(out)
    if err:
        print(err)

ssh.close()
