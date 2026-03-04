import paramiko

HOST='192.168.6.207'
USER='pi'
PASSWORD='solar@net'

cmds = [
    "cd ~/pi_corna/A72 && pkill -f teledistacco_sms_responder.py || true",
    "cd ~/pi_corna/A72 && nohup python3 -u teledistacco_sms_responder.py --config teledistacco_config.yaml > /tmp/teledistacco_hilink.log 2>&1 &",
    "sleep 2; pgrep -af teledistacco_sms_responder.py || true",
    "sed -n '1,80p' /tmp/teledistacco_hilink.log || true",
    "raspi-gpio get 17 || true",
]

c=paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username=USER, password=PASSWORD, timeout=10)

for i, cmd in enumerate(cmds, 1):
    stdin, stdout, stderr = c.exec_command(cmd, timeout=60)
    out = stdout.read().decode('utf-8','replace')
    err = stderr.read().decode('utf-8','replace')
    code = stdout.channel.recv_exit_status()
    print(f"\nSTEP {i} exit={code}\nCMD: {cmd}")
    if out.strip():
        print('STDOUT:\n' + out)
    if err.strip():
        print('STDERR:\n' + err)

c.close()
