# Guida Rapida - Riabilitazione HiLink

Questa guida ripristina il sistema in modalita `hilink` con avvio automatico al boot.

## 1) Verifiche iniziali

Sul Raspberry:

```bash
hostname
ip -4 addr show eth0
```

Atteso:
- host raggiungibile in LAN (es. `192.168.6.209`)
- utente operativo `corna`

## 2) Configurazione YAML (modalita solo HiLink)

File attivo:

```bash
/home/corna/teledistacco/teledistacco_config.yaml
```

Apri il file:

```bash
nano /home/corna/teledistacco/teledistacco_config.yaml
```

Valori da verificare:

```yaml
site:
  pod_code: "IT001E11155163"

system:
  modem_type: "hilink"
  whitelist:
    - "+393427922612"
    - "+393202041600"
    - "+393401298657"
    - "+393202041592"
    - "+393202041593"
    - "+393202041594"

modem_type: "hilink"

security:
  allowed_numbers:
    - "+393427922612"
    - "+393202041600"
    - "+393401298657"
    - "+393202041592"
    - "+393202041593"
    - "+393202041594"

modem:
  type: "hilink"
  url: "http://192.168.8.1"
```

Nota:
- mantenere i numeri in **entrambi** i blocchi: `system.whitelist` e `security.allowed_numbers`
- il numero in SMS viene normalizzato a 10 cifre (es. `+393427922612` -> `3427922612`)

## 3) Riavvio servizio corretto

```bash
sudo systemctl restart teledistacco-sms.service
sudo systemctl status teledistacco-sms.service
```

Atteso:
- `Active: active (running)`

## 4) Disattivazione eventuale servizio legacy (anti-doppia istanza)

```bash
sudo systemctl stop teledistacco.service
sudo systemctl disable teledistacco.service
```

## 5) Avvio automatico al boot

```bash
sudo systemctl enable teledistacco-sms.service
systemctl is-enabled teledistacco-sms.service
```

Atteso:
- output `enabled`

## 6) Verifica modalita HiLink (no webhook)

```bash
ss -lntp | grep ':5000' || echo no_webhook_port_5000
```

In modalita HiLink polling e normale vedere `no_webhook_port_5000`.

## 7) Verifica operativa SMS

Invia un comando da numero autorizzato, ad esempio:

```text
utenza IT001E11155163 stato Input - Output
```

Controlla audit:

```bash
tail -n 20 /home/corna/teledistacco/teledistacco_audit.csv
tail -n 20 /home/corna/teledistacco/teledistacco_audit.jsonl
```

Atteso:
- `result=REPLIED_STATO` (o `REPLIED_DISTACCO` / `REPLIED_RIPRISTINO`)

## 8) Test persistenza dopo power cycle

Dopo spegnimento/riaccensione Raspberry:

```bash
systemctl is-enabled teledistacco-sms.service
systemctl is-active teledistacco-sms.service
```

Atteso:
- `enabled`
- `active`

## Troubleshooting veloce

- `IGNORED_UNAUTHORIZED`: numero non presente in whitelist.
- `IGNORED_DUPLICATE_COMMAND`: stesso comando ripetuto nella finestra anti-duplicato.
- Nessuna risposta SMS: verificare `modem_type: hilink`, URL modem `http://192.168.8.1`, servizio attivo, e audit/log.

Log live:

```bash
sudo journalctl -u teledistacco-sms.service -f
```
