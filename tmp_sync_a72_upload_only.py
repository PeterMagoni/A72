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


def ensure_remote_dir(sftp: paramiko.SFTPClient, remote_dir: str) -> None:
    parts = []
    cur = remote_dir
    while cur not in ("/", ""):
        parts.append(cur)
        cur = posixpath.dirname(cur)
    for p in reversed(parts):
        try:
            sftp.stat(p)
        except OSError:
            sftp.mkdir(p)


def should_upload(path: Path) -> bool:
    if not path.is_file():
        return False
    if any(part in EXCLUDE_DIRS for part in path.parts):
        return False
    if path.suffix.lower() in EXCLUDE_SUFFIXES:
        return False
    return True


def main() -> None:
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username=USER, password=PASSWORD, timeout=10)
    sftp = ssh.open_sftp()

    uploaded = 0
    for fp in LOCAL_ROOT.rglob("*"):
        if not should_upload(fp):
            continue
        rel = fp.relative_to(LOCAL_ROOT).as_posix()
        dst = posixpath.join(REMOTE_ROOT, rel)
        ensure_remote_dir(sftp, posixpath.dirname(dst))
        sftp.put(str(fp), dst)
        uploaded += 1

    sftp.close()
    ssh.close()
    print(f"UPLOADED={uploaded}")


if __name__ == "__main__":
    main()
