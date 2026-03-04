"""Explore new Pi - save to file."""
import paramiko, time

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect("192.168.6.209", username="corna", password="corna", timeout=10)

ch = ssh.get_transport().open_session()
ch.set_combine_stderr(True)
ch.settimeout(120)

cmd = r"""
echo "=== PYTHON PACKAGES ==="
python3 -c "import flask" 2>&1 && echo "flask OK" || echo "NO flask"
python3 -c "import yaml" 2>&1 && echo "yaml OK" || echo "NO yaml"
python3 -c "import requests" 2>&1 && echo "requests OK" || echo "NO requests"
python3 -c "import RPi.GPIO" 2>&1 && echo "RPi.GPIO OK" || echo "NO RPi.GPIO"
python3 -c "import pymodbus" 2>&1 && echo "pymodbus OK" || echo "NO pymodbus"
echo ""
echo "=== PIP3 ==="
which pip3 2>/dev/null && pip3 --version || echo "NO pip3"
echo ""
echo "=== APT PYTHON PKGS ==="
dpkg -l | grep python3 | grep -iE "flask|yaml|request|gpio|modbus|serial" || echo "nessun pacchetto python3 rilevante"
echo ""
echo "=== GROUPS ==="
groups
echo ""
echo "=== SERVICES ==="
systemctl list-units --type=service --state=running --no-pager --no-legend 2>/dev/null | head -15
echo ""
echo "=== DISK ==="
df -h /
echo ""
echo "=== DONE ==="
"""
ch.exec_command(cmd)

out = b""
while True:
    if ch.recv_ready():
        d = ch.recv(8192)
        if not d: break
        out += d
    elif ch.exit_status_ready():
        while ch.recv_ready():
            out += ch.recv(8192)
        break
    else:
        time.sleep(0.5)

with open("explore_209.txt", "w") as f:
    f.write(out.decode("utf-8", errors="replace"))
print(out.decode("utf-8", errors="replace"))
ch.close()
ssh.close()
