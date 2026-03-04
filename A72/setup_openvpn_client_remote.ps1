param(
    [Parameter(Mandatory = $true)]
    [string]$RaspberryHost,

    [Parameter(Mandatory = $false)]
    [string]$RaspberryUser = "pi",

    [Parameter(Mandatory = $false)]
    [string]$VpnUser = "peter.magoni",

    [Parameter(Mandatory = $false)]
    [string]$VpnPassword = "",

    [Parameter(Mandatory = $false)]
    [string]$LocalOvpnPath = "C:\Users\peter.CORNASRL\Documents\pi_corna\A72\Corna.ovpn",

    [Parameter(Mandatory = $false)]
    [string]$LocalInstallScriptPath = "C:\Users\peter.CORNASRL\Documents\pi_corna\A72\install_openvpn_client.sh"
)

$ErrorActionPreference = "Stop"
$sshOpts = "-o StrictHostKeyChecking=accept-new"

if (-not (Test-Path $LocalOvpnPath)) {
    throw "File OVPN non trovato: $LocalOvpnPath"
}
if (-not (Test-Path $LocalInstallScriptPath)) {
    throw "Script installazione non trovato: $LocalInstallScriptPath"
}

if ([string]::IsNullOrWhiteSpace($VpnPassword)) {
    $secure = Read-Host "Inserisci password OpenVPN" -AsSecureString
    $ptr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try {
        $VpnPassword = [System.Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
    }
    finally {
        [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
    }
}

Write-Host "[1/4] Copia file su Raspberry..."
scp $sshOpts "$LocalOvpnPath" "${RaspberryUser}@${RaspberryHost}:/home/${RaspberryUser}/Corna.ovpn"
scp $sshOpts "$LocalInstallScriptPath" "${RaspberryUser}@${RaspberryHost}:/home/${RaspberryUser}/install_openvpn_client.sh"

Write-Host "[2/4] Esecuzione setup OpenVPN client..."
$remoteCmd = "chmod +x /home/$RaspberryUser/install_openvpn_client.sh; sudo /home/$RaspberryUser/install_openvpn_client.sh /home/$RaspberryUser/Corna.ovpn '$VpnUser' '$VpnPassword'"
ssh $sshOpts "${RaspberryUser}@${RaspberryHost}" "bash -lc \"$remoteCmd\""

Write-Host "[3/4] Verifica tunnel e servizio..."
$checkCmd = "set -e; systemctl is-active openvpn-client@corna.service | grep -qx active; ip addr show tun0 >/dev/null; ip addr show tun0 | sed -n '1,4p'"
ssh $sshOpts "${RaspberryUser}@${RaspberryHost}" "bash -lc \"$checkCmd\""

Write-Host "[4/4] Completato."
Write-Host "OpenVPN client attivo su $RaspberryHost (servizio: openvpn-client@corna.service)."
