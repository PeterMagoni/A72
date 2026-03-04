import sys
import paramiko

HOST = "192.168.6.207"
USER = "pi"
PASSWORD = "solar@net"
cmd = " ".join(sys.argv[1:])

if not cmd:
    raise SystemExit("usage: python tmp_pi_exec.py <remote command>")

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username=USER, password=PASSWORD, timeout=10)
stdin, stdout, stderr = c.exec_command(cmd, timeout=120)
out = stdout.read().decode("utf-8", "replace")
err = stderr.read().decode("utf-8", "replace")
code = stdout.channel.recv_exit_status()
print(f"EXIT={code}")
if out:
    print("--- STDOUT ---")
    print(out)
if err:
    print("--- STDERR ---")
    print(err)
c.close()
