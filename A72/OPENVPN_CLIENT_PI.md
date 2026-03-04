# OpenVPN client su Raspberry (Teledistacco)

## Prerequisiti
- Raspberry OS con accesso `sudo`
- File profilo OpenVPN disponibile sul Raspberry (es. `Corna.ovpn`)

## Setup rapido da Windows (consigliato)

È disponibile uno script one-shot che copia i file e configura OpenVPN da remoto:

```powershell
powershell -ExecutionPolicy Bypass -File C:\Users\peter.CORNASRL\Documents\pi_corna\A72\setup_openvpn_client_remote.ps1 -RaspberryHost <IP_RASPBERRY> -RaspberryUser pi -VpnUser peter.magoni
```

Se non passi `-VpnPassword`, lo script la chiede in modo interattivo.

## Setup manuale (alternativa)

### 1) Copia profilo sul Raspberry
Da PC Windows:

```powershell
scp C:\Users\peter.CORNASRL\Documents\pi_corna\A72\Corna.ovpn pi@<IP_RASPBERRY>:/home/pi/Corna.ovpn
scp C:\Users\peter.CORNASRL\Documents\pi_corna\A72\install_openvpn_client.sh pi@<IP_RASPBERRY>:/home/pi/install_openvpn_client.sh
```

### 2) Installa e abilita client OpenVPN
Sul Raspberry:

```bash
chmod +x /home/pi/install_openvpn_client.sh
sudo /home/pi/install_openvpn_client.sh /home/pi/Corna.ovpn
```

### 3) Verifiche rapide

```bash
ip addr show tun0
systemctl status openvpn-client@corna.service
journalctl -u openvpn-client@corna.service -n 100 --no-pager
```

Se `tun0` è presente e il servizio è `active (running)`, la VPN client è attiva.

## Note importanti per il tuo file Corna.ovpn
- Il profilo contiene `auth-user-pass`: OpenVPN potrebbe richiedere user/password.
- Se vuoi avvio automatico senza prompt, crea:

```bash
sudo bash -c 'printf "USERNAME\nPASSWORD\n" > /etc/openvpn/client/creds.txt'
sudo chmod 600 /etc/openvpn/client/creds.txt
sudo sed -i 's#^auth-user-pass$#auth-user-pass /etc/openvpn/client/creds.txt#' /etc/openvpn/client/corna.conf
sudo systemctl restart openvpn-client@corna.service
```

## Sicurezza
Il profilo include una chiave privata inline (`<key>`). Trattalo come segreto:
- permessi `600`
- non inviarlo via chat/email non cifrata
- valuta rotazione certificato se è già stato condiviso in ambienti non sicuri
