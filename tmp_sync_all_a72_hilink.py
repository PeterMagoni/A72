from __future__ import annotations

from pathlib import Path
import posixpath
import paramiko

HOST = "192.168.6.207"
USER = "pi"
PASSWORD = "solar@net"

LOCAL_ROOT = Path(r"c:\Users\peter.CORNASRL\Documents\pi_corna\A72")
REMOTE_ROOT = "/home/pi/pi_corna/A72"

EXCLUDE_DIRS = {"__pycache__", ".git", ".venv", "venv"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo"}
EXCLUDE_FILES = {"ionopi-user-guide.pdf", "ionopi-user-guide.extracted.txt", "ionopi-user-guide.clean.txt"}


def ensure_remote_dir(sftp: paramiko.SFTPClient, remote_dir: str) -> None:
    parts = []
    cur = remote_dir
    while cur not in ("/", ""):
        parts.append(cur)
        cur = posixpath.dirname(cur)
    for path in reversed(parts):
        try:
            sftp.stat(path)
        except OSError:
            sftp.mkdir(path)


def should_upload(path: Path) -> bool:
    if any(part in EXCLUDE_DIRS for part in path.parts):
        return False
    if path.name in EXCLUDE_FILES:
        return False
    if path.suffix.lower() in EXCLUDE_SUFFIXES:
        return False
    return path.is_file()


def main() -> None:
    if not LOCAL_ROOT.exists():
        raise SystemExit(f"Missing local root: {LOCAL_ROOT}")

    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username=USER, password=PASSWORD, timeout=10)
    sftp = ssh.open_sftp()

    uploaded = 0
    for file_path in LOCAL_ROOT.rglob("*"):
        if not should_upload(file_path):
            continue

        rel = file_path.relative_to(LOCAL_ROOT).as_posix()
        remote_path = posixpath.join(REMOTE_ROOT, rel)
        remote_dir = posixpath.dirname(remote_path)
        ensure_remote_dir(sftp, remote_dir)
        sftp.put(str(file_path), remote_path)
        uploaded += 1

    sftp.close()

    cmds = [
        "cd ~/pi_corna/A72 ; sed -i 's/^modem_type:.*/modem_type: \"hilink\"/' teledistacco_config.yaml ; sed -i 's/^  type:.*/  type: \"hilink\"/' teledistacco_config.yaml",
        "cd ~/pi_corna/A72 ; grep -n -E 'modem_type|^modem:|^  type:|^  url:' teledistacco_config.yaml | sed -n '1,30p'",
        "cd ~/pi_corna/A72 ; python3 -m py_compile teledistacco_sms_responder.py",
        "cd ~/pi_corna/A72 ; pkill -f teledistacco_sms_responder.py || true",
        "cd ~/pi_corna/A72 ; python3 teledistacco_sms_responder.py --config teledistacco_config.yaml --prime",
        "cd ~/pi_corna/A72 ; nohup python3 -u teledistacco_sms_responder.py --config teledistacco_config.yaml > /tmp/teledistacco_hilink.log 2>&1 & sleep 2 ; pgrep -af teledistacco_sms_responder.py || true ; sed -n '1,80p' /tmp/teledistacco_hilink.log",
        "raspi-gpio get 17",
    ]

    print(f"UPLOADED_FILES={uploaded}")
    for i, cmd in enumerate(cmds, 1):
        print(f"\n===== REMOTE STEP {i} =====")
        print(cmd)
        stdin, stdout, stderr = ssh.exec_command(cmd, timeout=180)
        out = stdout.read().decode("utf-8", "replace")
        err = stderr.read().decode("utf-8", "replace")
        code = stdout.channel.recv_exit_status()
        print(f"exit={code}")
        if out.strip():
            print("--- STDOUT ---")
            print(out)
        if err.strip():
            print("--- STDERR ---")
            print(err)

    ssh.close()


if __name__ == "__main__":
    main()
