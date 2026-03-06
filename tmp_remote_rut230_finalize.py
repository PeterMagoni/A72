import paramiko

HOST = "192.168.6.209"
USER = "corna"
PASSWORD = "corna"


def run(c: paramiko.SSHClient, cmd: str, timeout: int = 180):
    print(f"\n$ {cmd}")
    _stdin, stdout, stderr = c.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode("utf-8", errors="replace")
    err = stderr.read().decode("utf-8", errors="replace")
    rc = stdout.channel.recv_exit_status()
    if out.strip():
        print(out.strip())
    if err.strip():
        print(err.strip())
    print(f"[rc={rc}]")
    return rc


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username=USER, password=PASSWORD, look_for_keys=False, allow_agent=False, timeout=15)
    try:
        rc = run(c, "echo corna | sudo -S python3 -m pip install paramiko")
        if rc != 0:
            run(c, "echo corna | sudo -S apt-get update")
            run(c, "echo corna | sudo -S apt-get install -y python3-paramiko")
        run(c, "python3 -c 'import paramiko; print(paramiko.__version__)'")
        run(c, "echo corna | sudo -S rm -f /etc/systemd/system/teledistacco.service")
        run(c, "echo corna | sudo -S systemctl daemon-reload")
        run(c, "echo corna | sudo -S systemctl restart teledistacco-rut230-sshpoll.service")
        run(c, "systemctl status teledistacco-rut230-sshpoll.service --no-pager --lines=0")
        run(c, "systemctl list-unit-files | grep teledistacco || true")
        run(c, "tail -n 60 /home/corna/teledistacco/teledistacco_rut230_sshpoll.err.log")
    finally:
        c.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
