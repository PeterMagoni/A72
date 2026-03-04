import paramiko

HOST = "192.168.6.207"
USER = "pi"
PASSWORD = "solar@net"

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username=USER, password=PASSWORD, timeout=10)

commands = [
    "sudo -n apt-get update",
    "sudo -n apt-get install -y python3-flask",
    "python3 -c \"import flask; print('flask_version=', flask.__version__)\"",
    "cd ~/pi_corna/A72 ; pkill -f teledistacco_sms_responder.py || true ; rm -f /tmp/td.log ; nohup python3 -u teledistacco_sms_responder.py --config teledistacco_config.yaml > /tmp/td.log 2>&1 & sleep 2 ; sed -n '1,80p' /tmp/td.log ; pgrep -af teledistacco_sms_responder.py || true",
    "raspi-gpio get 17",
]

for i, cmd in enumerate(commands, 1):
    print(f"\n===== CMD {i} =====\n{cmd}")
    stdin, stdout, stderr = client.exec_command(cmd, timeout=240)
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    code = stdout.channel.recv_exit_status()
    print(f"exit={code}")
    if out.strip():
        print("--- STDOUT ---")
        print(out)
    if err.strip():
        print("--- STDERR ---")
        print(err)

client.close()
