"""Deploy teledistacco to Raspberry Pi and run setup commands."""
import paramiko
import os
import sys
import time

PI_HOST = "192.168.6.207"
PI_USER = "pi"
PI_PASS = "solar@net"
REMOTE_DIR = "/home/pi/teledistacco"

def ssh_exec(ssh, cmd, timeout=30):
    """Execute command and return stdout."""
    print(f"  $ {cmd}")
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode("utf-8", errors="replace").strip()
    err = stderr.read().decode("utf-8", errors="replace").strip()
    rc = stdout.channel.recv_exit_status()
    if out:
        for line in out.split("\n"):
            print(f"    {line}")
    if err and rc != 0:
        for line in err.split("\n"):
            print(f"    [ERR] {line}")
    return out, err, rc

def scp_upload(ssh, local_path, remote_path):
    """Upload file via SFTP."""
    sftp = ssh.open_sftp()
    print(f"  SCP: {local_path} -> {remote_path}")
    sftp.put(local_path, remote_path)
    sftp.close()

def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    
    print(f"Connecting to {PI_USER}@{PI_HOST}...")
    ssh.connect(PI_HOST, username=PI_USER, password=PI_PASS, timeout=10)
    print("Connected!\n")

    # 1. Check Pi state
    print("=" * 60)
    print("STEP 1: Check Pi state")
    print("=" * 60)
    ssh_exec(ssh, "uname -a")
    ssh_exec(ssh, "python3 --version")
    ssh_exec(ssh, f"ls -la {REMOTE_DIR}/ 2>/dev/null || echo 'Directory not found'")
    ssh_exec(ssh, "systemctl is-active teledistacco-hilink.service 2>/dev/null || echo 'service not found'")
    ssh_exec(ssh, "ps aux | grep -i teledist | grep -v grep || echo 'not running'")

    # 2. Create directory
    print("\n" + "=" * 60)
    print("STEP 2: Create directory and deploy files")
    print("=" * 60)
    ssh_exec(ssh, f"mkdir -p {REMOTE_DIR}")

    # Upload files
    base = os.path.dirname(os.path.abspath(__file__))
    files_to_deploy = [
        (os.path.join(base, "A72", "teledistacco_sms_responder.py"), f"{REMOTE_DIR}/teledistacco_sms_responder.py"),
        (os.path.join(base, "A72", "teledistacco_config.yaml"), f"{REMOTE_DIR}/teledistacco_config.yaml"),
        (os.path.join(base, "A72", "requirements.txt"), f"{REMOTE_DIR}/requirements.txt"),
    ]
    
    for local, remote in files_to_deploy:
        if os.path.exists(local):
            scp_upload(ssh, local, remote)
        else:
            print(f"  SKIP: {local} not found")

    ssh_exec(ssh, f"ls -la {REMOTE_DIR}/")

    # 3. Install dependencies
    print("\n" + "=" * 60)
    print("STEP 3: Install Python dependencies")
    print("=" * 60)
    
    # Check if venv exists, create if not
    ssh_exec(ssh, f"test -d {REMOTE_DIR}/.venv && echo 'venv exists' || python3 -m venv {REMOTE_DIR}/.venv")
    ssh_exec(ssh, f"{REMOTE_DIR}/.venv/bin/pip install --upgrade pip", timeout=60)
    ssh_exec(ssh, f"{REMOTE_DIR}/.venv/bin/pip install flask pyyaml requests pymodbus", timeout=120)
    
    # Verify RPi.GPIO (should be pre-installed on Pi)
    ssh_exec(ssh, f"{REMOTE_DIR}/.venv/bin/python -c 'import RPi.GPIO; print(\"RPi.GPIO OK\")' 2>/dev/null || echo 'RPi.GPIO not in venv'")
    ssh_exec(ssh, f"{REMOTE_DIR}/.venv/bin/pip install RPi.GPIO 2>/dev/null || echo 'RPi.GPIO install skipped (may need system pkg)'")

    # 4. Quick smoke test (--once mode, no GPIO action)
    print("\n" + "=" * 60)
    print("STEP 4: Smoke test (import check)")
    print("=" * 60)
    ssh_exec(ssh, f"cd {REMOTE_DIR} && {REMOTE_DIR}/.venv/bin/python -c \"import teledistacco_sms_responder; print('Import OK')\"")

    # 5. Create systemd service
    print("\n" + "=" * 60)
    print("STEP 5: Create systemd service")
    print("=" * 60)
    
    service_content = f"""[Unit]
Description=Teledistacco SMS Responder (Teltonika CGI)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=pi
Group=pi
WorkingDirectory={REMOTE_DIR}
ExecStart={REMOTE_DIR}/.venv/bin/python {REMOTE_DIR}/teledistacco_sms_responder.py --config {REMOTE_DIR}/teledistacco_config.yaml
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal

# GPIO access
SupplementaryGroups=gpio

[Install]
WantedBy=multi-user.target
"""
    
    # Write service file
    ssh_exec(ssh, f"cat > /tmp/teledistacco.service << 'ENDSERVICE'\n{service_content}ENDSERVICE")
    ssh_exec(ssh, "sudo cp /tmp/teledistacco.service /etc/systemd/system/teledistacco.service")
    ssh_exec(ssh, "sudo systemctl daemon-reload")
    
    # Stop old service if running
    ssh_exec(ssh, "sudo systemctl stop teledistacco-hilink.service 2>/dev/null || true")
    ssh_exec(ssh, "sudo systemctl disable teledistacco-hilink.service 2>/dev/null || true")
    
    # Enable and start new service
    ssh_exec(ssh, "sudo systemctl enable teledistacco.service")
    ssh_exec(ssh, "sudo systemctl start teledistacco.service")
    
    time.sleep(3)
    
    # 6. Verify service is running
    print("\n" + "=" * 60)
    print("STEP 6: Verify service status")
    print("=" * 60)
    ssh_exec(ssh, "sudo systemctl status teledistacco.service --no-pager -l")
    ssh_exec(ssh, "sudo journalctl -u teledistacco.service --no-pager -n 20")

    print("\n" + "=" * 60)
    print("DEPLOY COMPLETE")
    print("=" * 60)
    print(f"""
Servizio attivo su {PI_HOST}:5000
SMS forward URL: http://{PI_HOST}:5000/sms/webhook

Per testare: invia SMS dal telefono al Teltonika con:
  DISTACCO utenza IT001Eufficio
  RIPRISTINO utenza IT001Eufficio
  utenza IT001Eufficio stato Input - Output

Per monitorare:
  ssh pi@{PI_HOST} "sudo journalctl -u teledistacco.service -f"
""")
    
    ssh.close()

if __name__ == "__main__":
    main()
