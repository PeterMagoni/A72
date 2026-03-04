"""Deploy teledistacco to Raspberry Pi - use system Python (no venv)."""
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
    if err:
        for line in err.split("\n")[:15]:
            tag = "[ERR]" if rc != 0 else "[warn]"
            print(f"    {tag} {line}")
    return out, err, rc

def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    
    print(f"Connecting to {PI_USER}@{PI_HOST}...")
    ssh.connect(PI_HOST, username=PI_USER, password=PI_PASS, timeout=10)
    print("Connected!\n")

    # 1. Check what system packages are available
    print("=" * 60)
    print("STEP 1: Check system Python packages")
    print("=" * 60)
    ssh_exec(ssh, "python3 --version")
    ssh_exec(ssh, "python3 -c 'import flask; print(f\"flask {flask.__version__}\")' 2>&1 || echo 'NO flask'")
    ssh_exec(ssh, "python3 -c 'import yaml; print(\"yaml OK\")' 2>&1 || echo 'NO yaml'")
    ssh_exec(ssh, "python3 -c 'import requests; print(f\"requests {requests.__version__}\")' 2>&1 || echo 'NO requests'")
    ssh_exec(ssh, "python3 -c 'import pymodbus; print(f\"pymodbus {pymodbus.__version__}\")' 2>&1 || echo 'NO pymodbus'")
    ssh_exec(ssh, "python3 -c 'import RPi.GPIO; print(\"RPi.GPIO OK\")' 2>&1 || echo 'NO RPi.GPIO'")
    ssh_exec(ssh, "which pip3 2>/dev/null || echo 'NO pip3'")
    
    # 2. Install missing packages with pip3 (--break-system-packages for PEP 668)
    print("\n" + "=" * 60)
    print("STEP 2: Install missing Python packages with pip3")
    print("=" * 60)
    # Check if pip3 exists
    out, _, rc = ssh_exec(ssh, "pip3 --version")
    if rc != 0:
        print("  pip3 not found, trying to install...")
        ssh_exec(ssh, "sudo apt-get install -y python3-pip", timeout=180)
    
    # Install packages - use --break-system-packages if needed (Debian 12+), else normal
    pip_cmd = "pip3 install --user"
    ssh_exec(ssh, f"{pip_cmd} flask pyyaml requests pymodbus pyserial 2>&1 || pip3 install flask pyyaml requests pymodbus pyserial", timeout=180)

    # 3. Verify all imports with system python
    print("\n" + "=" * 60)
    print("STEP 3: Verify all imports")
    print("=" * 60)
    ssh_exec(ssh, "python3 -c 'import flask; print(f\"Flask {flask.__version__}\")'")
    ssh_exec(ssh, "python3 -c 'import yaml; print(\"PyYAML OK\")'")
    ssh_exec(ssh, "python3 -c 'import requests; print(f\"requests {requests.__version__}\")'")
    ssh_exec(ssh, "python3 -c 'import pymodbus; print(f\"pymodbus {pymodbus.__version__}\")'")
    ssh_exec(ssh, "python3 -c 'import RPi.GPIO; print(\"RPi.GPIO OK\")'")

    # 4. Smoke test
    print("\n" + "=" * 60)
    print("STEP 4: Smoke test main module")
    print("=" * 60)
    ssh_exec(ssh, f"cd {REMOTE_DIR} && python3 -c \"import teledistacco_sms_responder; print('Import OK')\"")

    # 5. Create systemd service (using system python3)
    print("\n" + "=" * 60)
    print("STEP 5: Configure systemd service")
    print("=" * 60)
    
    # Stop any running services first
    ssh_exec(ssh, "sudo systemctl stop teledistacco.service 2>/dev/null; true")
    ssh_exec(ssh, "sudo systemctl stop teledistacco-hilink.service 2>/dev/null; true")
    
    # Remove broken venv
    ssh_exec(ssh, f"rm -rf {REMOTE_DIR}/.venv")
    
    service_content = f"""[Unit]
Description=Teledistacco SMS Responder (Teltonika CGI)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory={REMOTE_DIR}
ExecStart=/usr/bin/python3 {REMOTE_DIR}/teledistacco_sms_responder.py --config {REMOTE_DIR}/teledistacco_config.yaml
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
"""
    
    ssh_exec(ssh, f"""cat > /tmp/teledistacco.service << 'HEREDOC'
{service_content}HEREDOC""")
    ssh_exec(ssh, "sudo cp /tmp/teledistacco.service /etc/systemd/system/teledistacco.service")
    ssh_exec(ssh, "sudo systemctl daemon-reload")
    ssh_exec(ssh, "sudo systemctl disable teledistacco-hilink.service 2>/dev/null; true")
    ssh_exec(ssh, "sudo systemctl enable teledistacco.service")
    ssh_exec(ssh, "sudo systemctl start teledistacco.service")
    
    time.sleep(5)
    
    # 6. Verify
    print("\n" + "=" * 60)
    print("STEP 6: Verify service status")
    print("=" * 60)
    ssh_exec(ssh, "sudo systemctl status teledistacco.service --no-pager -l")
    ssh_exec(ssh, "sudo journalctl -u teledistacco.service --no-pager -n 30")

    # 7. Check port
    print("\n" + "=" * 60)
    print("STEP 7: Check Flask port 5000")
    print("=" * 60)
    ssh_exec(ssh, "ss -tlnp | grep 5000 || echo 'Port 5000 NOT listening'")

    print("\n" + "=" * 60)
    print("DEPLOY COMPLETE")
    print("=" * 60)
    
    ssh.close()

if __name__ == "__main__":
    main()
