"""Deploy teledistacco to Pi - minimal: kill stuck pip, use system python3 directly."""
import paramiko
import time

PI_HOST = "192.168.6.207"
PI_USER = "pi"
PI_PASS = "solar@net"
REMOTE_DIR = "/home/pi/teledistacco"

SETUP_SCRIPT = r"""#!/bin/bash
set -e
echo "=== MINIMAL DEPLOY ==="

# Kill stuck pip install if any
pkill -f "pip3 install" 2>/dev/null || true
sleep 1

# Remove broken venv
rm -rf /home/pi/teledistacco/.venv

# Verify system packages sufficient for CGI strategy
echo "=== VERIFY IMPORTS ==="
python3 -c "
import flask; print('flask', flask.__version__)
import yaml; print('yaml OK')
import requests; print('requests', requests.__version__)
import RPi.GPIO; print('RPi.GPIO OK')
print('ALL REQUIRED IMPORTS OK')
"

# Smoke test
echo "=== SMOKE TEST ==="
cd /home/pi/teledistacco
python3 -c "import teledistacco_sms_responder; print('Module import OK')"

# Stop any existing services
echo "=== SETUP SYSTEMD ==="
sudo systemctl stop teledistacco.service 2>/dev/null || true
sudo systemctl stop teledistacco-hilink.service 2>/dev/null || true

# Create service file using system python3
sudo tee /etc/systemd/system/teledistacco.service > /dev/null << 'EOF'
[Unit]
Description=Teledistacco SMS Responder (Teltonika CGI)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=/home/pi/teledistacco
ExecStart=/usr/bin/python3 /home/pi/teledistacco/teledistacco_sms_responder.py --config /home/pi/teledistacco/teledistacco_config.yaml
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl disable teledistacco-hilink.service 2>/dev/null || true
sudo systemctl enable teledistacco.service
sudo systemctl start teledistacco.service

echo "Waiting 5s for startup..."
sleep 5

echo "=== SERVICE STATUS ==="
sudo systemctl status teledistacco.service --no-pager -l 2>&1 || true

echo "=== JOURNAL ==="
sudo journalctl -u teledistacco.service --no-pager -n 30 2>&1 || true

echo "=== PORT 5000 ==="
ss -tlnp | grep 5000 || echo "Port 5000 NOT listening"

echo "=== DONE ==="
"""

def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    
    print(f"Connecting to {PI_USER}@{PI_HOST}...")
    ssh.connect(PI_HOST, username=PI_USER, password=PI_PASS, timeout=10)
    print("Connected!")
    
    # Upload setup script
    sftp = ssh.open_sftp()
    setup_path = f"{REMOTE_DIR}/setup_minimal.sh"
    with sftp.open(setup_path, 'w') as f:
        f.write(SETUP_SCRIPT)
    sftp.chmod(setup_path, 0o755)
    sftp.close()
    
    # Execute
    print("Running setup on Pi...")
    print("-" * 60)
    
    transport = ssh.get_transport()
    channel = transport.open_session()
    channel.set_combine_stderr(True)
    channel.settimeout(60)
    channel.exec_command(f"bash {REMOTE_DIR}/setup_minimal.sh")
    
    buf = b""
    while True:
        try:
            if channel.recv_ready():
                data = channel.recv(4096)
                if not data:
                    break
                print(data.decode("utf-8", errors="replace"), end="", flush=True)
            elif channel.exit_status_ready():
                while channel.recv_ready():
                    data = channel.recv(4096)
                    if data:
                        print(data.decode("utf-8", errors="replace"), end="", flush=True)
                break
            else:
                time.sleep(0.3)
        except Exception as e:
            print(f"\n[Error: {e}]")
            break
    
    rc = channel.recv_exit_status()
    print(f"\nExit code: {rc}")
    channel.close()
    ssh.close()

if __name__ == "__main__":
    main()
