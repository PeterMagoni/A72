import paramiko

HOST='192.168.6.207'
USER='pi'
PASSWORD='solar@net'

cmd = "cd ~/pi_corna/A72 && python3 -c \"import teledistacco_sms_responder as t; print('import_ok')\""

c=paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username=USER, password=PASSWORD, timeout=10)
stdin, stdout, stderr = c.exec_command(cmd, timeout=60)
out = stdout.read().decode('utf-8','replace')
err = stderr.read().decode('utf-8','replace')
code = stdout.channel.recv_exit_status()
print('exit=', code)
print('stdout=', out)
print('stderr=', err)
c.close()
