import pathlib
import posixpath

import paramiko


HOST = "192.168.6.209"
USER = "corna"
PASSWORD = "corna"
BASE_REMOTE = "/home/corna/teledistacco"

LOCAL_FILES = {
	r"c:\Users\peter.CORNASRL\Documents\pi_corna\A72\teledistacco_sms_responder_FIXED.py": f"{BASE_REMOTE}/teledistacco_sms_responder_FIXED.py",
	r"c:\Users\peter.CORNASRL\Documents\pi_corna\A72\teledistacco_config_rut230_ssh_poll.yaml": f"{BASE_REMOTE}/teledistacco_config_rut230_ssh_poll.yaml",
	r"c:\Users\peter.CORNASRL\Documents\pi_corna\A72\teledistacco-rut230-sshpoll.service": f"{BASE_REMOTE}/teledistacco-rut230-sshpoll.service",
}


def run_ssh(client: paramiko.SSHClient, command: str, timeout: int = 60) -> tuple[int, str, str]:
	stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
	_ = stdin
	out = stdout.read().decode("utf-8", errors="replace")
	err = stderr.read().decode("utf-8", errors="replace")
	rc = stdout.channel.recv_exit_status()
	return rc, out, err


def main() -> int:
	client = paramiko.SSHClient()
	client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
	client.connect(
		HOST,
		username=USER,
		password=PASSWORD,
		look_for_keys=False,
		allow_agent=False,
		timeout=15,
		auth_timeout=15,
		banner_timeout=15,
	)

	try:
		sftp = client.open_sftp()
		try:
			for src, dst in LOCAL_FILES.items():
				if not pathlib.Path(src).exists():
					raise FileNotFoundError(src)
				sftp.put(src, dst)
				sftp.chmod(dst, 0o644)
				print(f"UPLOAD OK: {src} -> {dst}")
		finally:
			sftp.close()

		commands = [
			f"mkdir -p {BASE_REMOTE}",
			# Clean conflicting runtime files/logs from previous mode
			f"rm -f {BASE_REMOTE}/teledistacco_seen.json {BASE_REMOTE}/teledistacco_seen_rut230_ssh_poll.json",
			f"rm -f {BASE_REMOTE}/teledistacco_rut230_sshpoll.log {BASE_REMOTE}/teledistacco_rut230_sshpoll.err.log",
			# Disable old service to avoid double handlers
			"echo corna | sudo -S systemctl stop teledistacco.service || true",
			"echo corna | sudo -S systemctl disable teledistacco.service || true",
			# Install and enable dedicated unit
			f"echo corna | sudo -S cp {BASE_REMOTE}/teledistacco-rut230-sshpoll.service /etc/systemd/system/teledistacco-rut230-sshpoll.service",
			"echo corna | sudo -S systemctl daemon-reload",
			"echo corna | sudo -S systemctl enable teledistacco-rut230-sshpoll.service",
			"echo corna | sudo -S systemctl restart teledistacco-rut230-sshpoll.service",
			# Verify
			"systemctl status teledistacco-rut230-sshpoll.service --no-pager --lines=0",
			"systemctl is-enabled teledistacco-rut230-sshpoll.service",
			"systemctl is-active teledistacco-rut230-sshpoll.service",
			# Print last logs for immediate diagnostics
			f"tail -n 40 {BASE_REMOTE}/teledistacco_rut230_sshpoll.log || true",
			f"tail -n 40 {BASE_REMOTE}/teledistacco_rut230_sshpoll.err.log || true",
		]

		for cmd in commands:
			print(f"\n$ {cmd}")
			rc, out, err = run_ssh(client, cmd, timeout=120)
			if out.strip():
				print(out.strip())
			if err.strip():
				print(err.strip())
			print(f"[rc={rc}]")

		return 0
	finally:
		client.close()


if __name__ == "__main__":
	raise SystemExit(main())
