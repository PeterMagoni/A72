# Guida Completa — Teledistacco su Raspberry + Iono Pi RTC + Huawei HiLink

## 1) Obiettivo del sistema

Questa guida descrive in modo completo come mettere in esercizio e mantenere il sistema di teledistacco via SMS su Raspberry Pi, usando:

- scheda **Iono Pi RTC** (controllo relè e ingressi digitali)
- modem **Huawei HiLink** (ricezione/invio SMS in polling)
- script applicativo **teledistacco_sms_responder.py**
- servizio **systemd** per esecuzione robusta, single-instance e auto-restart

Il sistema interpreta SMS autorizzati e comanda l’uscita relè (teledistacco/ripristino), registrando audit completo su JSONL/CSV.

---

## 2) Architettura logica

### 2.1 Flusso operativo

1. Il modem Huawei HiLink riceve SMS.
2. Il responder in polling legge inbox dal modem.
3. Verifica whitelist del mittente.
4. Parsifica comando (`DISTACCO`, `RIPRISTINO`, `STATO`, `RESET`) riferito al POD.
5. Comanda hardware Iono Pi (GPIO reale, non mock).
6. Invia SMS di risposta al mittente.
7. Scrive audit su file JSONL/CSV.

### 2.2 Modalità modem supportate

Lo script supporta due modalità:

- `hilink` (attiva in produzione in questa fase)
- `teltonika` (mantenuta nel codice ma non usata ora)

La selezione avviene via `modem_type` nel file di configurazione.

---

## 3) Mapping hardware Iono Pi usato nel progetto

Configurazione corrente (backend reale):

- `output_out1` → `GPIO17` (Relè O1)
- `input_i12` → `GPIO12` (DI4)

RTC Iono:

- bus I2C: `1`
- address: `0x6f`

Note elettriche importanti:

- i relè O1..O4 sono **contatti puliti NO** (non forniscono tensione propria)
- per vedere effetto sul carico serve cablaggio corretto su morsetti COM/NO
- con Iono alimentata, evitare alimentazione conflittuale del Raspberry

---

## 4) File principali del progetto

- `teledistacco_sms_responder.py` — logica completa SMS + hardware + audit
- `teledistacco_config.yaml` — configurazione POD/modem/hardware/runtime
- `teledistacco-hilink.service` — unit systemd produzione
- `install_teledistacco_systemd.sh` — installazione automatica del servizio
- `teledistacco_audit.jsonl` / `teledistacco_audit.csv` — storico comandi e risposte

---

## 5) Configurazione raccomandata (HiLink + Iono GPIO)

Nel `teledistacco_config.yaml`:

- `modem_type: "hilink"`
- `modem.type: "hilink"`
- `modem.url: "http://192.168.8.1"` (o IP reale del modem)
- `hardware.backend: "ionopi_gpio"`
- `hardware.ionopi_gpio.output_pin: 17`
- `hardware.ionopi_gpio.input_pin: 12`
- `hardware.ionopi_gpio.relay_active_high: true`
- `hardware.ionopi_gpio.input_pull: "down"`

Whitelist:

- impostare numeri autorizzati in `security.allowed_numbers`

---

## 6) Comandi SMS supportati

I pattern sono configurabili, ma in setup corrente:

- `DISTACCO utenza <POD>`
- `RIPRISTINO utenza <POD>`
- `utenza <POD> stato Input - Output`
- `RESET utenza <POD>`

Esempio reale:

- `DISTACCO utenza IT001Eufficio`

Lo script risponde con testo che include `Input` e `Output`.

---

## 7) Robustezza applicata (fix già implementati)

Sono stati introdotti fix specifici per stabilità in campo:

1. Compatibilità Python 3.9
   - sostituita sintassi `float | None` con `Optional[float]`

2. Controllo GPIO affidabile
   - ad ogni `set_output()` viene ribadito `GPIO.setup(pin, OUTPUT)` prima del write
   - `get_output()` legge il livello **reale** del pin GPIO, non solo stato in memoria

3. Modalità hardware reale
   - rimosso uso operativo del mock state
   - backend su Iono reale con fallback controllato solo in caso di errore libreria

---

## 8) Avvio manuale (solo diagnostica)

Eseguire una sola istanza:

```bash
cd ~/pi_corna/A72
pkill -f teledistacco_sms_responder.py || true
python3 teledistacco_sms_responder.py --config teledistacco_config.yaml --prime
nohup python3 -u teledistacco_sms_responder.py --config teledistacco_config.yaml > /tmp/teledistacco_hilink.log 2>&1 &
sleep 2
pgrep -af teledistacco_sms_responder.py
```

Verifiche:

```bash
sed -n '1,80p' /tmp/teledistacco_hilink.log
raspi-gpio get 17
tail -n 20 teledistacco_audit.jsonl
```

---

## 9) Produzione corretta con systemd (raccomandato)

## 9.1 Perché systemd

Vantaggi principali:

- single-instance gestita dal sistema
- restart automatico in crash
- avvio automatico al boot
- logging centralizzato (`journalctl`) e file dedicato

## 9.2 Installazione servizio

Dal Raspberry:

```bash
cd ~/pi_corna/A72
chmod +x install_teledistacco_systemd.sh
./install_teledistacco_systemd.sh
```

La procedura:

1. copia `teledistacco-hilink.service` in `/etc/systemd/system/`
2. verifica sintassi unit
3. `daemon-reload`
4. `enable`
5. `restart`
6. stampa stato

## 9.3 Comandi operativi servizio

```bash
sudo systemctl status teledistacco-hilink.service --no-pager
sudo systemctl restart teledistacco-hilink.service
sudo systemctl stop teledistacco-hilink.service
sudo systemctl disable teledistacco-hilink.service
```

Log runtime:

```bash
sudo journalctl -u teledistacco-hilink.service -f
sudo journalctl -u teledistacco-hilink.service -n 200 --no-pager
tail -n 200 /var/log/teledistacco-hilink.log
```

---

## 10) Procedure di collaudo suggerite

## 10.1 Collaudo base

1. servizio attivo e singola istanza
2. invio SMS `RIPRISTINO` → verificare GPIO17 coerente
3. invio SMS `DISTACCO` → verificare GPIO17 coerente
4. audit record presenti senza duplicazioni anomale

Comandi:

```bash
pgrep -af teledistacco_sms_responder.py
raspi-gpio get 17
tail -n 10 teledistacco_audit.jsonl
```

## 10.2 Rilevazione doppia istanza

Sintomi tipici:

- audit duplicato con stesso `msg_index`
- risposte duplicate al mittente

Mitigazione immediata:

```bash
pkill -f teledistacco_sms_responder.py
sudo systemctl restart teledistacco-hilink.service
```

---

## 11) Troubleshooting rapido

## 11.1 Errore `unsupported operand type(s) for |`

Causa:

- script con sintassi type hint Python 3.10+ su Raspberry Python 3.9

Azione:

- aggiornare script con `Optional[...]` e risincronizzare

## 11.2 SMS risponde ma relè non commuta

Checklist:

1. `raspi-gpio get 17` deve essere `func=OUTPUT`
2. una sola istanza processo
3. backend `ionopi_gpio` attivo nel log
4. cablaggio relè su morsetti COM/NO (contatto pulito)

## 11.3 `hwclock`/RTC non trovato

Checklist:

1. I2C abilitato (`/dev/i2c-1`)
2. `i2cdetect -y 1` mostra `6f` (o `UU` se in uso)
3. overlay RTC configurato

---

## 12) Sicurezza e hardening consigliato

1. mantenere whitelist stretta dei numeri autorizzati
2. evitare credenziali hardcoded in script esterni
3. backup periodico audit e config
4. limitare accesso SSH con chiavi e rete trusted
5. usare solo systemd in produzione (niente `nohup` manuale continuativo)

---

## 13) Manutenzione operativa

Routine consigliata:

- giornaliera: controllo `systemctl status` e ultimi audit
- settimanale: verifica spazio disco e rotazione log
- mensile: test funzionale `DISTACCO/RIPRISTINO`

Comandi utili:

```bash
df -h
sudo journalctl --vacuum-time=7d
```

---

## 14) Runbook di recovery (guasto rapido)

1. stop processo residuo
2. restart servizio
3. verifica pin e audit
4. test SMS di prova

```bash
pkill -f teledistacco_sms_responder.py || true
sudo systemctl restart teledistacco-hilink.service
raspi-gpio get 17
tail -n 20 /var/log/teledistacco-hilink.log
```

---

## 15) Stato attuale (snapshot)

- modalità attiva: **HiLink**
- backend hardware: **Iono GPIO reale**
- relè O1: **GPIO17**
- input monitorato: **GPIO12**
- audit operativo: **JSONL + CSV**
- `systemd`: pronto per installazione con file inclusi in `A72`

---

## 16) Check-list finale prima produzione

- [ ] una sola istanza processo
- [ ] servizio `systemd` abilitato al boot
- [ ] test `DISTACCO` OK
- [ ] test `RIPRISTINO` OK
- [ ] audit senza duplicazioni anomale
- [ ] backup config e audit eseguito

---

## 17) Allegati operativi

- unit systemd: `teledistacco-hilink.service`
- installer: `install_teledistacco_systemd.sh`
- app principale: `teledistacco_sms_responder.py`
- config runtime: `teledistacco_config.yaml`
