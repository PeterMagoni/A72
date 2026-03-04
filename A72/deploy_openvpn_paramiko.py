import argparse
import os
import posixpath
import sys

import paramiko


def run_ssh(ssh: paramiko.SSHClient, command: str) -> tuple[int, str, str]:
    stdin, stdout, stderr = ssh.exec_command(command)
    exit_code = stdout.channel.recv_exit_status()
    out = stdout.read().decode("utf-8", errors="replace")
    err = stderr.read().decode("utf-8", errors="replace")
    return exit_code, out, err


def run_ssh_with_stdin(ssh: paramiko.SSHClient, command: str, stdin_text: str) -> tuple[int, str, str]:
    stdin, stdout, stderr = ssh.exec_command(command)
    stdin.write(stdin_text)
    stdin.flush()
    stdin.channel.shutdown_write()
    exit_code = stdout.channel.recv_exit_status()
    out = stdout.read().decode("utf-8", errors="replace")
    err = stderr.read().decode("utf-8", errors="replace")
    return exit_code, out, err


def sftp_put(ssh: paramiko.SSHClient, local_path: str, remote_path: str) -> None:
    sftp = ssh.open_sftp()
    try:
        sftp.put(local_path, remote_path)
    finally:
        sftp.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Deploy OpenVPN client setup to Raspberry via Paramiko")
    parser.add_argument("--host", required=True)
    parser.add_argument("--user", default="pi")
    parser.add_argument("--ssh-password", required=True)
    parser.add_argument("--sudo-password", default="")
    parser.add_argument("--vpn-user", required=True)
    parser.add_argument("--vpn-password", required=True)
    parser.add_argument("--local-ovpn", default=os.path.join("A72", "Corna.ovpn"))
    parser.add_argument("--local-installer", default=os.path.join("A72", "install_openvpn_client.sh"))
    args = parser.parse_args()

    if not os.path.isfile(args.local_ovpn):
        print(f"OVPN file non trovato: {args.local_ovpn}")
        return 2
    if not os.path.isfile(args.local_installer):
        print(f"Installer file non trovato: {args.local_installer}")
        return 2

    remote_ovpn = posixpath.join("/home", args.user, "Corna.ovpn")
    remote_installer = posixpath.join("/home", args.user, "install_openvpn_client.sh")

    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    try:
        ssh.connect(
            hostname=args.host,
            username=args.user,
            password=args.ssh_password,
            timeout=15,
            look_for_keys=False,
            allow_agent=False,
        )

        print("[1/4] Upload file...")
        sftp_put(ssh, args.local_ovpn, remote_ovpn)
        sftp_put(ssh, args.local_installer, remote_installer)

        print("[2/4] Setup OpenVPN client...")
        vpn_user_esc = args.vpn_user.replace("'", "'\\''")
        vpn_pass_esc = args.vpn_password.replace("'", "'\\''")
        sudo_password = args.sudo_password or args.ssh_password
        setup_cmd = (
            f"chmod +x {remote_installer}; "
            f"sudo -S {remote_installer} {remote_ovpn} '{vpn_user_esc}' '{vpn_pass_esc}'"
        )
        code, out, err = run_ssh_with_stdin(ssh, setup_cmd, sudo_password + "\n")
        if out.strip():
            print(out.strip())
        if err.strip():
            print(err.strip())
        if code != 0:
            print(f"Setup fallito (exit={code})")
            return code

        print("[3/4] Verifica servizio e tunnel...")
        check_cmd = "systemctl is-active openvpn-client@corna.service; ip addr show tun0 | sed -n '1,4p'"
        code, out, err = run_ssh(ssh, check_cmd)
        out_clean = out.strip()
        if out_clean:
            print(out_clean)
        if err.strip():
            print(err.strip())

        if "active" not in out_clean.splitlines()[:1]:
            print("Servizio OpenVPN non attivo")
            return 3
        if "tun0" not in out_clean:
            print("Interfaccia tun0 non presente")
            return 4

        print("[4/4] Completato: OpenVPN client attivo.")
        return 0

    finally:
        ssh.close()


if __name__ == "__main__":
    raise SystemExit(main())
