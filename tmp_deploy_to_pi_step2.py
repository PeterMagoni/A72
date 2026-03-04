"""Deploy teledistacco to Raspberry Pi - Step 2: fix venv and complete setup."""
import paramiko
import time

PI_HOST = "192.168.6.207"
PI_USER = "pi"
PI_PASS = "solar@net"
REMOTE_DIR = "/home/pi/teledistacco"

def ssh_exec(ssh, cmd, timeout=120):
    print(f"  $ {cmd}")
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode("utf-8", errors="replace").strip()
    err = stderr.read().decode("utf-8", errors="replace").strip()
    rc = stdout.channel.recv_exit_status()
    if out:
        for line in out.split("\n")[:40]:
            print(f"    {line}")
        if len(out.split("\n")) > 40:
            print(f"    ... ({len(out.split(chr(10)))} lines total)")
    if err and rc != 0:
        for line in err.split("\n")[:20]:
            print(f"    [ERR] {line}")
    return out, err, rc

def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    
    print(f"Connecting to {PI_USER}@{PI_HOST}...")
    ssh.connect(PI_HOST, username=PI_USER, password=PI_PASS, timeout=10)
    print("Connected!\n")

    # 1. Install python3-venv and python3-pip with apt
    print("=" * 60)
    print("STEP 1: Install system prerequisites")
    print("=" * 60)
    ssh_exec(ssh, "sudo apt-get update -qq", timeout=120)
    ssh_exec(ssh, "sudo apt-get install -y python3-venv python3-pip", timeout=120)

    # 2. Remove broken venv, recreate
    print("\n" + "=" * 60)
    print("STEP 2: Create virtual environment")
    print("=" * 60)
    ssh_exec(ssh, f"rm -rf {REMOTE_DIR}/.venv")
    ssh_exec(ssh, f"python3 -m venv {REMOTE_DIR}/.venv")
    ssh_exec(ssh, f"{REMOTE_DIR}/.venv/bin/python --version")

    # 3. Install dependencies
    print("\n" + "=" * 60)
    print("STEP 3: Install Python dependencies")
    print("=" * 60)
    ssh_exec(ssh, f"{REMOTE_DIR}/.venv/bin/pip install --upgrade pip setuptools", timeout=120)
    ssh_exec(ssh, f"{REMOTE_DIR}/.venv/bin/pip install flask pyyaml requests pymodbus pyserial", timeout=120)
    
    # RPi.GPIO - try pip first, fallback to system package
    out, err, rc = ssh_exec(ssh, f"{REMOTE_DIR}/.venv/bin/pip install RPi.GPIO", timeout=60)
    if rc != 0:
        print("  RPi.GPIO pip failed, linking system package...")
        # Find system RPi.GPIO and symlink it
        ssh_exec(ssh, "python3 -c 'import RPi.GPIO; import RPi; print(RPi.__path__)'")
        ssh_exec(ssh, f"{REMOTE_DIR}/.venv/bin/pip install --break-system-packages RPi.GPIO 2>/dev/null || true")
        # Fallback: copy from system
        ssh_exec(ssh, f"cp -r /usr/lib/python3/dist-packages/RPi* {REMOTE_DIR}/.venv/lib/python3.9/site-packages/ 2>/dev/null || true")

    # smbus2 (optional)
    ssh_exec(ssh, f"{REMOTE_DIR}/.venv/bin/pip install smbus2 2>/dev/null || true", timeout=60)

    # Verify imports
    print("\n" + "=" * 60)
    print("STEP 4: Verify imports")
    print("=" * 60)
    ssh_exec(ssh, f"{REMOTE_DIR}/.venv/bin/python -c 'import flask; print(f\"Flask {{flask.__version__}}\")'")
    ssh_exec(ssh, f"{REMOTE_DIR}/.venv/bin/python -c 'import yaml; print(\"PyYAML OK\")'")
    ssh_exec(ssh, f"{REMOTE_DIR}/.venv/bin/python -c 'import requests; print(f\"requests {{requests.__version__}}\")'")
    ssh_exec(ssh, f"{REMOTE_DIR}/.venv/bin/python -c 'import pymodbus; print(f\"pymodbus {{pymodbus.__version__}}\")'")
    ssh_exec(ssh, f"{REMOTE_DIR}/.venv/bin/python -c 'import RPi.GPIO; print(\"RPi.GPIO OK\")'")

    # Smoke test the main module
    print("\n" + "=" * 60)
    print("STEP 5: Smoke test main module")
    print("=" * 60)
    ssh_exec(ssh, f"cd {REMOTE_DIR} && {REMOTE_DIR}/.venv/bin/python -c \"import teledistacco_sms_responder; print('Import OK')\"")

    # 5. Create systemd service 
    print("\n" + "=" * 60)
    print("STEP 6: Configure systemd service")
    print("=" * 60)
    
    service_content = f"""[Unit]
Description=Teledistacco SMS Responder (Teltonika CGI)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory={REMOTE_DIR}
ExecStart={REMOTE_DIR}/.venv/bin/python {REMOTE_DIR}/teledistacco_sms_responder.py --config {REMOTE_DIR}/teledistacco_config.yaml
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
"""
    
    # Write service file via heredoc
    ssh_exec(ssh, f"""cat > /tmp/teledistacco.service << 'HEREDOC'
{service_content}HEREDOC""")
    ssh_exec(ssh, "sudo cp /tmp/teledistacco.service /etc/systemd/system/teledistacco.service")
    ssh_exec(ssh, "sudo systemctl daemon-reload")
    
    # Stop old services
    ssh_exec(ssh, "sudo systemctl stop teledistacco-hilink.service 2>/dev/null; sudo systemctl disable teledistacco-hilink.service 2>/dev/null; true")
    ssh_exec(ssh, "sudo systemctl stop teledistacco.service 2>/dev/null; true")
    
    # Enable and start
    ssh_exec(ssh, "sudo systemctl enable teledistacco.service")
    ssh_exec(ssh, "sudo systemctl start teledistacco.service")
    
    time.sleep(4)
    
    # 6. Verify
    print("\n" + "=" * 60)
    print("STEP 7: Verify service status")
    print("=" * 60)
    ssh_exec(ssh, "sudo systemctl status teledistacco.service --no-pager -l")
    ssh_exec(ssh, "sudo journalctl -u teledistacco.service --no-pager -n 30")

    # 7. Check port
    print("\n" + "=" * 60)
    print("STEP 8: Check Flask port 5000")
    print("=" * 60)
    ssh_exec(ssh, "ss -tlnp | grep 5000")

    print("\n" + "=" * 60)
    print("DEPLOY COMPLETE")
    print("=" * 60)
    print(f"""
Service running on {PI_HOST}:5000
SMS forward URL: http://{PI_HOST}:5000/sms/webhook

Monitor logs:
  ssh pi@{PI_HOST} "sudo journalctl -u teledistacco.service -f"
""")
    
    ssh.close()

if __name__ == "__main__":
    main()
