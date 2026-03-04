"""Fix yaml import issue when running as root."""
import paramiko
import time

PI_HOST = "192.168.6.207"
PI_USER = "pi"
PI_PASS = "solar@net"

def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(PI_HOST, username=PI_USER, password=PI_PASS, timeout=10)
    
    transport = ssh.get_transport()
    channel = transport.open_session()
    channel.set_combine_stderr(True)
    channel.settimeout(60)
    
    cmd = r"""
echo "=== Kill any stuck pip ==="
sudo pkill -f "pip3 install" 2>/dev/null
sudo pkill -f "pip install" 2>/dev/null
sleep 2

echo "=== Check yaml as pi ==="
python3 -c "import yaml; print('yaml as pi: OK', yaml.__file__)"

echo "=== Check yaml as root ==="
sudo python3 -c "import yaml; print('yaml as root: OK', yaml.__file__)" 2>&1 || echo "yaml as root: FAILED"

echo "=== Check requests as root ==="
sudo python3 -c "import requests; print('requests as root: OK')" 2>&1 || echo "requests as root: FAILED"

echo "=== Check flask as root ==="
sudo python3 -c "import flask; print('flask as root: OK')" 2>&1 || echo "flask as root: FAILED"

echo "=== Check RPi.GPIO as root ==="
sudo python3 -c "import RPi.GPIO; print('RPi.GPIO as root: OK')" 2>&1 || echo "RPi.GPIO as root: FAILED"

echo "=== System packages ==="
dpkg -l | grep -iE "python3-yaml|python3-flask|python3-requests" || echo "No system packages found"

echo "=== pip3 list as root ==="
sudo pip3 list 2>/dev/null | grep -iE "yaml|flask|requests|pymodbus" || echo "No pip packages"

echo "=== pip3 list as pi ==="
pip3 list 2>/dev/null | grep -iE "yaml|flask|requests|pymodbus" || echo "No pip packages"

echo "=== Fix: install yaml system-wide ==="
sudo pip3 install pyyaml 2>&1 | tail -3
echo "=== Fix: verify ==="
sudo python3 -c "import yaml; print('yaml as root: FIXED')" 2>&1 || echo "yaml STILL BROKEN"

echo "=== Restart service ==="
sudo systemctl restart teledistacco.service
sleep 8

echo "=== Service status ==="
sudo systemctl is-active teledistacco.service
echo "=== Port 5000 ==="
ss -tlnp | grep 5000 || echo "NOT listening"
echo "=== Journal ==="
sudo journalctl -u teledistacco.service --no-pager -n 15 | cat
echo "=== DONE ==="
"""
    channel.exec_command(cmd)
    
    while True:
        if channel.recv_ready():
            data = channel.recv(8192)
            if not data:
                break
            print(data.decode("utf-8", errors="replace"), end="", flush=True)
        elif channel.exit_status_ready():
            while channel.recv_ready():
                data = channel.recv(8192)
                if data:
                    print(data.decode("utf-8", errors="replace"), end="", flush=True)
            break
        else:
            time.sleep(0.3)
    
    channel.close()
    ssh.close()

if __name__ == "__main__":
    main()
