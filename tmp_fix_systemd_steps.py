import paramiko

HOST='192.168.6.207'
USER='pi'
PASSWORD='solar@net'
SUDO="echo 'solar@net' | sudo -S"

steps = [
    f"{SUDO} sed -i '/^ExecStartPre=/d' /etc/systemd/system/teledistacco-hilink.service",
    f"{SUDO} grep -n 'ExecStartPre\\|ExecStart' /etc/systemd/system/teledistacco-hilink.service",
    f"{SUDO} systemctl daemon-reload",
    f"{SUDO} systemctl reset-failed teledistacco-hilink.service",
    "pkill -f teledistacco_sms_responder.py || true",
    f"{SUDO} systemctl restart teledistacco-hilink.service",
    f"{SUDO} systemctl is-active teledistacco-hilink.service",
    f"{SUDO} systemctl status teledistacco-hilink.service --no-pager -l | sed -n '1,25p'",
    "pgrep -af teledistacco_sms_responder.py || true",
]

ssh=paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=10)

for i, cmd in enumerate(steps,1):
    print(f"\n--- STEP {i} ---\n{cmd}")
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=60)
    out=stdout.read().decode('utf-8','replace')
    err=stderr.read().decode('utf-8','replace')
    code=stdout.channel.recv_exit_status()
    print('exit=', code)
    if out.strip():
        print('STDOUT:\n'+out)
    if err.strip():
        print('STDERR:\n'+err)

ssh.close()
