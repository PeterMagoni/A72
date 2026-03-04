# Post-mortem Teltonika (RUT240) — progetto teledistacco

Data: 2026-03-03

## Decisione finale

Lo stack Teltonika viene dismesso per il progetto teledistacco operativo.

Motivazione: il canale di invio SMS in uscita (MO) dal router RUT240 non e risultato affidabile/non utilizzabile in modo ripetibile, mentre lo stack HiLink Huawei e stabile e gia validato in produzione.

## Cosa ha funzionato

- Ricezione webhook SMS dal RUT240 verso il responder Python: OK (HTTP 200).
- Parsing messaggi e whitelist: OK.
- Esecuzione comandi (`DISTACCO`, `RIPRISTINO`, `STATO`, `RESET`) su hardware Iono Pi: OK.
- Audit JSONL/CSV: OK.

## Problemi riscontrati (Teltonika)

1. **Invio SMS via CGI Teltonika non affidabile**
   - Endpoint `/cgi-bin/sms_send` ha restituito risposte di autenticazione (`401`) con piu combinazioni di metodo/credenziali.

2. **Invio SMS via JSON-RPC/ubus non affidabile**
   - Login JSON-RPC riuscito (`session.login`), ma invio su `gsm.modem0` con `send_sms` ha restituito timeout o codici errore non risolutivi.

3. **Conferma problema lato router/modem, non lato app**
   - Test diretti da shell router (`ubus call gsm.modem0 send_sms ...`) hanno prodotto `Command failed: Request timed out`.
   - Questo isola il problema fuori dal codice Python del responder.

4. **Disallineamenti API tra firmware/configurazioni**
   - Differenze tra formati/parametri attesi (CGI vs JSON-RPC) e comportamento runtime non consistente.

5. **Rischio operativo**
   - Catena comando->azione hardware funzionante, ma risposta SMS all'operatore non garantita.
   - Per un sistema di teledistacco, l'acknowledgement affidabile e requisito essenziale.

## Verifiche fatte

- Modalita SMS modem verificata in text mode (`AT+CMGF=1`): OK.
- Charset (`AT+CSCS="GSM"`): OK.
- `get_sms_mode` / `get_ltesms_format`: allineati a Text/GSM.
- Nonostante cio, `send_sms` via ubus ha continuato a timeout.

Conclusione tecnica: non e un problema di formattazione SMS nel responder.

## Impatto sul progetto

- Il supporto Teltonika resta nel codice solo come riferimento storico/tecnico.
- Operativamente si usa **solo HiLink Huawei**.
- Tutti i runbook e servizi devono puntare al profilo HiLink.

## Piano operativo adottato

1. Impostare `modem_type: "hilink"` nel config principale.
2. Usare esclusivamente:
   - `hilink/run_hilink.sh`
   - `teledistacco-hilink.service`
3. Tenere fermo/disabilitato il servizio Teltonika.

Comandi consigliati su Raspberry:

```bash
sudo systemctl stop teledistacco-teltonika.service || true
sudo systemctl disable teledistacco-teltonika.service || true
sudo systemctl enable teledistacco-hilink.service
sudo systemctl restart teledistacco-hilink.service
sudo systemctl status teledistacco-hilink.service --no-pager
```

## Checklist hardening Teltonika (futuro riutilizzo)

Sequenza rapida (10 comandi) da eseguire su router prima di dichiarare KO lo stack SMS:

```bash
# 1) Stato modem
ubus call gsm.modem0 info

# 2) Modalita SMS lato modem
ubus call gsm.modem0 get_sms_mode

# 3) Formato LTE SMS
ubus call gsm.modem0 get_ltesms_format

# 4) Verifica text mode AT
gsmctl -A 'AT+CMGF?'

# 5) Verifica charset
gsmctl -A 'AT+CSCS?'

# 6) Verifica memoria SMS
gsmctl --sms --total

# 7) Pulizia messaggi vecchi (attenzione: distruttivo)
gsmctl -A 'AT+CMGD=1,4'

# 8) Restart demone modem
/etc/init.d/gsmd restart

# 9) Test invio nativo ubus
ubus call gsm.modem0 send_sms '{"number":"0039XXXXXXXXXX","text":"TEST RUT"}'

# 10) Discovery modem-id per Web API moderne
cat /etc/board.json | jsonfilter -e '@.modems.id'
```

Esito atteso:

- Se il punto 9 fallisce con timeout anche dopo i punti 6-8, il problema e lato router/modem/SIM/APN.
- Se il punto 9 funziona, l'integrazione applicativa puo usare `ubus` o Web API come fallback.
