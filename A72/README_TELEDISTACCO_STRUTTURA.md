# Struttura Ordinata Teledistacco (HiLink operativo)

La struttura mantiene un solo core applicativo (`teledistacco_sms_responder.py`).

**Stato progetto attuale:** operativo solo in modalita HiLink Huawei.

Per dettagli sulla dismissione Teltonika: vedere `TELTONIKA_POSTMORTEM.md`.

## Layout

- `A72/hilink/`
  - `teledistacco_config_hilink.yaml`
  - `run_hilink.sh`
  - `teledistacco-hilink.service`
  - `install_systemd_hilink.sh`

- `A72/teltonika/` (archivio tecnico, non operativo)
  - file mantenuti per storico/debug

- `A72/teledistacco_sms_responder.py`
  - core condiviso (supporta entrambi i modem)

## Regola operativa

Usare solo stack `hilink`.

## Avvio manuale

HiLink:

```bash
cd ~/pi_corna/A72
bash hilink/run_hilink.sh --prime
bash hilink/run_hilink.sh
```

## Installazione systemd

HiLink:

```bash
cd ~/pi_corna/A72
chmod +x hilink/install_systemd_hilink.sh
./hilink/install_systemd_hilink.sh
```

## Servizi da usare

- HiLink: `teledistacco-hilink.service`

Servizio Teltonika da tenere disabilitato:

```bash
sudo systemctl stop teledistacco-teltonika.service || true
sudo systemctl disable teledistacco-teltonika.service || true
```

## Verifica singola istanza

```bash
pgrep -af teledistacco_sms_responder.py
```

## Note di ordine progetto

- Evitare avvii misti (`nohup` + `systemd`) sullo stesso stack.
- Usare audit HiLink come fonte ufficiale (`teledistacco_audit_hilink.*` oppure file configurati nel profilo in uso).
- Tenere i file Teltonika solo come materiale storico.
