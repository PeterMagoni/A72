#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Esegui come root: sudo bash install_openvpn_client.sh /percorso/Corna.ovpn"
  exit 1
fi

OVPN_SOURCE="${1:-}"
if [[ -z "${OVPN_SOURCE}" || ! -f "${OVPN_SOURCE}" ]]; then
  echo "Uso: sudo bash install_openvpn_client.sh /percorso/Corna.ovpn [VPN_USER] [VPN_PASS]"
  exit 2
fi

VPN_USER="${2:-}"
VPN_PASS="${3:-}"

VPN_NAME="corna"
OVPN_TARGET="/etc/openvpn/client/${VPN_NAME}.conf"
CREDS_PATH="/etc/openvpn/client/creds.txt"

apt-get update
apt-get install -y openvpn resolvconf

install -m 600 -o root -g root "${OVPN_SOURCE}" "${OVPN_TARGET}"

if [[ -n "${VPN_USER}" && -n "${VPN_PASS}" ]]; then
  printf "%s\n%s\n" "${VPN_USER}" "${VPN_PASS}" > "${CREDS_PATH}"
  chmod 600 "${CREDS_PATH}"
  chown root:root "${CREDS_PATH}"

  if grep -qE '^auth-user-pass(\s+.+)?$' "${OVPN_TARGET}"; then
    sed -i 's#^auth-user-pass\(\s\+.*\)\?$#auth-user-pass /etc/openvpn/client/creds.txt#' "${OVPN_TARGET}"
  else
    echo "auth-user-pass /etc/openvpn/client/creds.txt" >> "${OVPN_TARGET}"
  fi
fi

# Assicura cartella runtime se manca
mkdir -p /run/openvpn

# Abilita e avvia il servizio client
systemctl daemon-reload
systemctl enable "openvpn-client@${VPN_NAME}.service"
systemctl restart "openvpn-client@${VPN_NAME}.service"

sleep 2
systemctl --no-pager --full status "openvpn-client@${VPN_NAME}.service" || true

echo
echo "Installazione completata."
echo "File config: ${OVPN_TARGET}"
if [[ -f "${CREDS_PATH}" ]]; then
  echo "Credenziali: ${CREDS_PATH}"
fi
echo "Verifica tunnel: ip addr show tun0"
echo "Log live: journalctl -u openvpn-client@${VPN_NAME}.service -f"
