from pathlib import Path
import paramiko

HOST='192.168.6.207'
USER='pi'
PASSWORD='solar@net'

local = Path(r'c:\Users\peter.CORNASRL\Documents\pi_corna\A72\teledistacco_sms_responder.py')
remote = '/home/pi/pi_corna/A72/teledistacco_sms_responder.py'

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username=USER, password=PASSWORD, timeout=10)

sftp = c.open_sftp()
sftp.put(str(local), remote)
sftp.close()

stdin, stdout, stderr = c.exec_command('cd ~/pi_corna/A72 && python3 -m py_compile teledistacco_sms_responder.py', timeout=60)
out = stdout.read().decode('utf-8','replace')
err = stderr.read().decode('utf-8','replace')
code = stdout.channel.recv_exit_status()
print('exit=', code)
if out.strip():
    print(out)
if err.strip():
    print(err)

c.close()
