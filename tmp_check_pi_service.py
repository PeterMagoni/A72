"""Quick check: verify teledistacco service on Pi."""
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
    channel.settimeout(30)
    
    cmd = """
echo "=== SERVICE ==="
sudo systemctl is-active teledistacco.service
echo "=== PORT 5000 ==="
ss -tlnp | grep 5000 || echo "NOT listening"
echo "=== JOURNAL (last 20) ==="
sudo journalctl -u teledistacco.service --no-pager -n 20 | cat
echo "=== PROCESSES ==="
ps aux | grep teledist | grep -v grep || echo "not running"
echo "=== END ==="
"""
    channel.exec_command(cmd)
    
    while True:
        if channel.recv_ready():
            data = channel.recv(8192)
            if not data:
                break
            # Use UTF-8 for proper output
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
