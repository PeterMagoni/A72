from pathlib import Path
import posixpath
import paramiko

HOST='192.168.6.207'
USER='pi'
PASSWORD='solar@net'

base = Path(r'c:\Users\peter.CORNASRL\Documents\pi_corna\A72')
files = [
    base / 'hilink' / 'teledistacco_config_hilink.yaml',
    base / 'hilink' / 'run_hilink.sh',
    base / 'hilink' / 'teledistacco-hilink.service',
    base / 'hilink' / 'install_systemd_hilink.sh',
    base / 'teltonika' / 'teledistacco_config_teltonika.yaml',
    base / 'teltonika' / 'run_teltonika.sh',
    base / 'teltonika' / 'teledistacco-teltonika.service',
    base / 'teltonika' / 'install_systemd_teltonika.sh',
    base / 'README_TELEDISTACCO_STRUTTURA.md',
    base / 'teledistacco_sms_responder.py',
]

ssh=paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=10)
sftp=ssh.open_sftp()

for src in files:
    rel = src.relative_to(base).as_posix()
    dst = posixpath.join('/home/pi/pi_corna/A72', rel)
    parts = dst.split('/')[:-1]
    cur = ''
    for p in parts:
        if not p:
            continue
        cur += '/' + p
        try:
            sftp.stat(cur)
        except OSError:
            sftp.mkdir(cur)
    sftp.put(str(src), dst)
    print('uploaded', rel)

sftp.close()

cmd = "cd ~/pi_corna/A72 && chmod +x hilink/run_hilink.sh hilink/install_systemd_hilink.sh teltonika/run_teltonika.sh teltonika/install_systemd_teltonika.sh && ls -R hilink teltonika | sed -n '1,120p'"
stdin, stdout, stderr = ssh.exec_command(cmd, timeout=60)
out = stdout.read().decode('utf-8','replace')
err = stderr.read().decode('utf-8','replace')
code = stdout.channel.recv_exit_status()
print('exit=', code)
print(out)
if err.strip():
    print(err)

ssh.close()
