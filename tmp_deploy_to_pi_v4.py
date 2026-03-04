"""Deploy teledistacco to Raspberry Pi - single bash script approach."""
import paramiko
import time

PI_HOST = "192.168.6.207"
PI_USER = "pi"
PI_PASS = "solar@net"
REMOTE_DIR = "/home/pi/teledistacco"

SETUP_SCRIPT = r"""#!/bin/bash
set -e
echo "=== DEPLOY START ==="
echo "Date: $(date)"
echo "Host: $(hostname)"
echo "Python: $(python3 --version 2>&1)"

# Check existing packages
echo ""
echo "=== CHECKING SYSTEM PACKAGES ==="
python3 -c "import flask; print('flask ' + flask.__version__)" 2>/dev/null || echo "NO flask"
python3 -c "import yaml; print('yaml OK')" 2>/dev/null || echo "NO yaml"
python3 -c "import requests; print('requests ' + requests.__version__)" 2>/dev/null || echo "NO requests" 
python3 -c "import pymodbus; print('pymodbus ' + pymodbus.__version__)" 2>/dev/null || echo "NO pymodbus"
python3 -c "import RPi.GPIO; print('RPi.GPIO OK')" 2>/dev/null || echo "NO RPi.GPIO"
python3 -c "import serial; print('serial OK')" 2>/dev/null || echo "NO serial"

# Install missing packages
echo ""
echo "=== INSTALLING PACKAGES ==="
pip3 install --user flask pyyaml requests pymodbus pyserial 2>&1 | tail -5
echo "pip install done"

# Verify
echo ""
echo "=== VERIFY IMPORTS ==="
python3 -c "
import flask, yaml, requests, pymodbus
print('flask', flask.__version__)
print('yaml OK')
print('requests', requests.__version__)
print('pymodbus', pymodbus.__version__)
try:
    import RPi.GPIO
    print('RPi.GPIO OK')
except:
    print('RPi.GPIO MISSING (will fail on GPIO ops)')
print('ALL IMPORTS OK')
"

# Smoke test
echo ""
echo "=== SMOKE TEST ==="
cd /home/pi/teledistacco
python3 -c "import teledistacco_sms_responder; print('Module import OK')"

# Remove broken venv if any
rm -rf /home/pi/teledistacco/.venv

# Create systemd service
echo ""
echo "=== SYSTEMD SERVICE ==="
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
sudo systemctl stop teledistacco-hilink.service 2>/dev/null || true
sudo systemctl disable teledistacco-hilink.service 2>/dev/null || true
sudo systemctl stop teledistacco.service 2>/dev/null || true
sudo systemctl enable teledistacco.service
sudo systemctl start teledistacco.service

echo "Waiting 5 seconds for service startup..."
sleep 5

echo ""
echo "=== SERVICE STATUS ==="
sudo systemctl status teledistacco.service --no-pager -l 2>&1 || true

echo ""
echo "=== JOURNAL (last 20 lines) ==="
sudo journalctl -u teledistacco.service --no-pager -n 20 2>&1 || true

echo ""
echo "=== PORT 5000 ==="
ss -tlnp | grep 5000 || echo "Port 5000 NOT listening"

echo ""
echo "=== DEPLOY COMPLETE ==="
"""

def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    
    print(f"1. Connecting to {PI_USER}@{PI_HOST}...")
    ssh.connect(PI_HOST, username=PI_USER, password=PI_PASS, timeout=10)
    print("   Connected!")
    
    # Upload files first
    print("2. Uploading files via SFTP...")
    import os
    sftp = ssh.open_sftp()
    
    # Ensure directory exists
    try:
        sftp.stat(REMOTE_DIR)
    except FileNotFoundError:
        sftp.mkdir(REMOTE_DIR)
    
    base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "A72")
    for fname in ["teledistacco_sms_responder.py", "teledistacco_config.yaml", "requirements.txt"]:
        local = os.path.join(base, fname)
        remote = f"{REMOTE_DIR}/{fname}"
        print(f"   {fname}...")
        sftp.put(local, remote)
    
    # Upload the setup script
    setup_remote = f"{REMOTE_DIR}/setup.sh"
    with sftp.open(setup_remote, 'w') as f:
        f.write(SETUP_SCRIPT)
    sftp.chmod(setup_remote, 0o755)
    sftp.close()
    print("   Files uploaded!")
    
    # Execute setup script
    print("3. Running setup script on Pi (this may take a few minutes)...")
    print("-" * 60)
    
    transport = ssh.get_transport()
    channel = transport.open_session()
    channel.set_combine_stderr(True)
    channel.settimeout(300)  # 5 minute timeout
    channel.exec_command(f"bash {REMOTE_DIR}/setup.sh")
    
    # Read output incrementally
    buf = b""
    while True:
        try:
            if channel.recv_ready():
                data = channel.recv(4096)
                if not data:
                    break
                text = data.decode("utf-8", errors="replace")
                print(text, end="", flush=True)
                buf += data
            elif channel.exit_status_ready():
                # Drain remaining
                while channel.recv_ready():
                    data = channel.recv(4096)
                    if data:
                        print(data.decode("utf-8", errors="replace"), end="", flush=True)
                break
            else:
                time.sleep(0.5)
        except Exception as e:
            print(f"\n[Timeout/Error: {e}]")
            break
    
    rc = channel.recv_exit_status()
    print(f"\n{'=' * 60}")
    print(f"Setup script exit code: {rc}")
    
    channel.close()
    ssh.close()

if __name__ == "__main__":
    main()
