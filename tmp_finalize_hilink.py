from pathlib import Path
import paramiko

HOST = "192.168.6.207"
USER = "pi"
PASSWORD = "solar@net"
LOG = Path("c:/Users/peter.CORNASRL/Documents/pi_corna/tmp_finalize_hilink.log")

cmds = [
    "cd ~/pi_corna/A72 ; sed -i 's/^modem_type:.*/modem_type: \"hilink\"/' teledistacco_config.yaml",
    "cd ~/pi_corna/A72 ; awk 'BEGIN{s=0} /^modem:/{s=1} s==1 && /^security:/{s=0} {if(s==1 && $1==\"type:\") $0=\"  type: \\\"hilink\\\"\"; print}' teledistacco_config.yaml > teledistacco_config.yaml.tmp && mv teledistacco_config.yaml.tmp teledistacco_config.yaml",
    "cd ~/pi_corna/A72 ; grep -n -E 'modem_type|^modem:|^  type:|^  url:' teledistacco_config.yaml | sed -n '1,30p'",
    "cd ~/pi_corna/A72 ; python3 -m py_compile teledistacco_sms_responder.py",
    "cd ~/pi_corna/A72 ; pkill -f teledistacco_sms_responder.py || true",
    "cd ~/pi_corna/A72 ; python3 teledistacco_sms_responder.py --config teledistacco_config.yaml --prime",
    "cd ~/pi_corna/A72 ; nohup python3 -u teledistacco_sms_responder.py --config teledistacco_config.yaml > /tmp/teledistacco_hilink.log 2>&1 & sleep 2 ; pgrep -af teledistacco_sms_responder.py || true",
    "cd ~/pi_corna/A72 ; sed -n '1,60p' /tmp/teledistacco_hilink.log",
    "raspi-gpio get 17",
]

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=10)

lines = []
for i, cmd in enumerate(cmds, 1):
    lines.append(f"\n===== STEP {i} =====")
    lines.append(cmd)
    try:
        stdin, stdout, stderr = ssh.exec_command(cmd, timeout=120)
        out = stdout.read().decode("utf-8", "replace")
        err = stderr.read().decode("utf-8", "replace")
        code = stdout.channel.recv_exit_status()
        lines.append(f"exit={code}")
        if out.strip():
            lines.append("--- STDOUT ---")
            lines.append(out)
        if err.strip():
            lines.append("--- STDERR ---")
            lines.append(err)
    except Exception as exc:
        lines.append(f"EXCEPTION: {exc}")

ssh.close()
LOG.write_text("\n".join(lines), encoding="utf-8")
print(LOG)
