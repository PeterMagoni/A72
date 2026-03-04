import paramiko

HOST='192.168.6.207'
USER='pi'
PASSWORD='solar@net'

cmd = "pgrep -af teledistacco_sms_responder.py || true; echo '---LOG---'; sed -n '1,80p' /tmp/teledistacco_hilink.log 2>/dev/null || true; echo '---GPIO---'; raspi-gpio get 17 || true"

c=paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username=USER, password=PASSWORD, timeout=10)
stdin, stdout, stderr = c.exec_command(cmd, timeout=60)
out = stdout.read().decode('utf-8','replace')
err = stderr.read().decode('utf-8','replace')
code = stdout.channel.recv_exit_status()
print('exit=', code)
print(out)
if err.strip():
    print('stderr=', err)
c.close()
