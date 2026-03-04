"""Explore new Raspberry Pi at 192.168.6.209."""
import paramiko
import time

PI_HOST = "192.168.6.209"
PI_USER = "corna"
PI_PASS = "corna"

def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    
    print(f"Connecting to {PI_USER}@{PI_HOST}...")
    ssh.connect(PI_HOST, username=PI_USER, password=PI_PASS, timeout=10)
    print("Connected!\n")
    
    transport = ssh.get_transport()
    channel = transport.open_session()
    channel.set_combine_stderr(True)
    channel.settimeout(60)
    
    cmd = r"""
echo "========== SISTEMA =========="
uname -a
cat /etc/os-release | head -6
echo ""

echo "========== HARDWARE =========="
cat /proc/cpuinfo | grep -E "^model name|^Hardware|^Revision|^Model"
free -h | head -2
df -h / | tail -1
echo ""

echo "========== RETE =========="
hostname
ip addr show eth0 2>/dev/null | grep -E "inet |link/ether"
ip route | head -3
echo ""

echo "========== PYTHON =========="
python3 --version 2>&1
which python3
echo ""

echo "========== PACCHETTI PYTHON =========="
python3 -c "import flask; print('flask', flask.__version__)" 2>/dev/null || echo "NO flask"
python3 -c "import yaml; print('yaml OK')" 2>/dev/null || echo "NO yaml"
python3 -c "import requests; print('requests', requests.__version__)" 2>/dev/null || echo "NO requests"
python3 -c "import RPi.GPIO; print('RPi.GPIO OK')" 2>/dev/null || echo "NO RPi.GPIO"
python3 -c "import pymodbus; print('pymodbus', pymodbus.__version__)" 2>/dev/null || echo "NO pymodbus"
python3 -c "import serial; print('serial OK')" 2>/dev/null || echo "NO serial"
echo ""

echo "========== APT / PIP =========="
which pip3 2>/dev/null || echo "NO pip3"
dpkg -l | grep -cE "^ii" | xargs -I{} echo "{} pacchetti installati"
echo ""

echo "========== SERVIZI =========="
systemctl list-units --type=service --state=running --no-pager --no-legend | head -15
echo ""

echo "========== GPIO =========="
ls -la /dev/gpio* 2>/dev/null || echo "No /dev/gpio*"
groups
ls -la /sys/class/gpio/ 2>/dev/null | head -5
echo ""

echo "========== SPAZIO DISCO =========="
df -h
echo ""

echo "========== UPTIME =========="
uptime
echo ""

echo "========== DONE =========="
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
