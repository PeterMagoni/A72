import paramiko

HOST='192.168.6.207'
USER='pi'
PASSWORD='solar@net'

cmds=[
    "echo 'solar@net' | sudo -S systemctl status teledistacco-teltonika.service --no-pager -l | sed -n '1,40p'",
    "echo 'solar@net' | sudo -S systemctl cat teledistacco-teltonika.service",
    "pgrep -af teledistacco_sms_responder.py || true",
    "echo 'solar@net' | sudo -S ss -ltnp | grep :5000 || true",
    "echo 'solar@net' | sudo -S tail -n 60 /var/log/teledistacco-teltonika.log",
]

ssh=paramiko.SSHClient(); ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy()); ssh.connect(HOST, username=USER, password=PASSWORD, timeout=10)
for c in cmds:
    stdin, stdout, stderr = ssh.exec_command(c, timeout=90)
    out=stdout.read().decode('utf-8','replace')
    err=stderr.read().decode('utf-8','replace')
    code=stdout.channel.recv_exit_status()
    print('\nCMD:', c, '\nexit=', code)
    if out.strip():
        print(out)
    if err.strip():
        print('STDERR:\n'+err)
ssh.close()
