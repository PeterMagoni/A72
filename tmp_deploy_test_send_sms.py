from pathlib import Path
import paramiko

HOST='192.168.6.207'
USER='pi'
PASSWORD='solar@net'

uploads={
    Path(r'c:\Users\peter.CORNASRL\Documents\pi_corna\A72\teledistacco_sms_responder.py'):'/home/pi/pi_corna/A72/teledistacco_sms_responder.py',
    Path(r'c:\Users\peter.CORNASRL\Documents\pi_corna\A72\teltonika\teledistacco_config_teltonika.yaml'):'/home/pi/pi_corna/A72/teltonika/teledistacco_config_teltonika.yaml',
}

ssh=paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=10)

sftp=ssh.open_sftp()
for src,dst in uploads.items():
    sftp.put(str(src),dst)
    print('uploaded', src.name)
sftp.close()

cmds=[
    "cd ~/pi_corna/A72 && python3 -m py_compile teledistacco_sms_responder.py",
    "grep -n -E 'send_strategy|jsonrpc_sms_method|username:|password:' ~/pi_corna/A72/teltonika/teledistacco_config_teltonika.yaml",
    "echo 'solar@net' | sudo -S systemctl restart teledistacco-teltonika.service",
    "echo 'solar@net' | sudo -S systemctl is-active teledistacco-teltonika.service",
    "curl -s \"http://127.0.0.1:5000/sms/webhook?number=%2B393427922612&message=RIPRISTINO%20utenza%20IT001Eufficio\"",
    "tail -n 2 /home/pi/pi_corna/A72/teltonika/teledistacco_audit_teltonika.jsonl",
]

for cmd in cmds:
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=90)
    out=stdout.read().decode('utf-8','replace').strip()
    err=stderr.read().decode('utf-8','replace').strip()
    code=stdout.channel.recv_exit_status()
    print('\nCMD:', cmd)
    print('exit=', code)
    if out:
        print(out)
    if err:
        print(err)

ssh.close()
