# A72 - Test invio/ricezione SMS da chiavetta USB (Raspberry)

Questa cartella contiene uno starter minimale per usare una chiavetta USB con SIM via comandi AT.

## Stato operativo (2026-03-03)

- Produzione: **solo Huawei HiLink**.
- Stack Teltonika dismesso operativamente (vedi `TELTONIKA_POSTMORTEM.md`).

Nel tuo caso attuale (Huawei E3372 HiLink), la chiavetta e rilevata come interfaccia rete (`eth1`, modem `192.168.8.1`) e **non** espone `/dev/ttyUSB*`.
Per questo sono inclusi anche script via API HiLink.

## File

- `modem_sms.py`: wrapper comandi AT (`AT`, `CMGF`, `CMGS`, `CMGL`, `CMGD`)
- `send_sms.py`: invio SMS da CLI
- `read_sms.py`: lettura SMS (singola o polling continuo)
- `hilink_sms.py`: wrapper API HTTP Huawei HiLink
- `send_sms_hilink.py`: invio SMS via `http://192.168.8.1`
- `read_sms_hilink.py`: lettura SMS via `http://192.168.8.1`
- `requirements.txt`: dipendenza Python (`pyserial`)

## 1) Preparazione sul Raspberry

```bash
cd ~/pi_corna/A72
python3 -m pip install -r requirements.txt
```

Controlla le porte seriali della chiavetta:

```bash
ls /dev/ttyUSB*
dmesg | tail -n 50
```

Di solito la porta AT e una tra `/dev/ttyUSB0`, `/dev/ttyUSB1`, `/dev/ttyUSB2`.

## 2) Test base modem

Per provare rapidamente, usa uno script con porta nota. Esempio porta `/dev/ttyUSB2`.

## 2B) Test base HiLink (percorso ufficiale)

Se `ls /dev/ttyUSB*` non mostra nulla ma il modem risponde su `192.168.8.1`, usa gli script HiLink.

Invio SMS:

```bash
python3 send_sms_hilink.py --url http://192.168.8.1 --to +39XXXXXXXXXX --text "Test SMS HiLink"
```

Lettura SMS inbox:

```bash
python3 read_sms_hilink.py --url http://192.168.8.1 --box 1 --count 20
```

Ascolto continuo:

```bash
python3 read_sms_hilink.py --url http://192.168.8.1 --box 1 --watch --interval 5
```

## 3) Inviare SMS

```bash
python3 send_sms.py --port /dev/ttyUSB2 --to +39XXXXXXXXXX --text "Test SMS da Raspberry"
```

## 4) Leggere SMS ricevuti

Lettura una tantum:

```bash
python3 read_sms.py --port /dev/ttyUSB2 --status "REC UNREAD"
```

Ascolto continuo ogni 5 secondi:

```bash
python3 read_sms.py --port /dev/ttyUSB2 --status "REC UNREAD" --watch --interval 5
```

Lettura + cancellazione dopo lettura:

```bash
python3 read_sms.py --port /dev/ttyUSB2 --status "REC UNREAD" --delete-after-read
```

## 5) Se non funziona subito

- verifica PIN SIM disattivato o SIM sbloccata
- verifica copertura rete
- prova un'altra porta `ttyUSBx`
- se permessi negati su seriale:

```bash
sudo usermod -a -G dialout $USER
```

poi fai logout/login.

## Note

- Il parser messaggi e pensato per risposte AT in text mode (`AT+CMGF=1`).
- Se la tua chiavetta usa una sintassi AT differente, adatteremo facilmente il parser.
