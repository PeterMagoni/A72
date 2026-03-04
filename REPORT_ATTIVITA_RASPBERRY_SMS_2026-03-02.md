# Report Attività — Raspberry + Modem USB SIM (02/03/2026)

## 1) Obiettivo della sessione

Impostare un ambiente operativo su Raspberry per testare invio/ricezione SMS tramite chiavetta USB con SIM, pulire completamente il vecchio stack legacy e verificare stabilità sistema.

---

## 2) Contesto tecnico iniziale

- Host Raspberry (LAN): `192.168.6.207`
- Utente: `pi`
- Modem USB rilevato come **Huawei E3372 HiLink** (non modem seriale AT diretto)
- Rete modem (USB net):
  - Modem: `192.168.8.1`
  - Raspberry su `eth1`: `192.168.8.100`

Nota: la chiavetta era inizialmente con SIM inserita in modo errato; dopo reinserimento corretto lo stato SIM/rete è tornato valido.

---

## 3) Lavoro effettuato nel repository locale

### 3.1 Creazione toolkit SMS in cartella A72

È stata creata la cartella [A72](A72) con i seguenti file:

- [A72/modem_sms.py](A72/modem_sms.py) — wrapper AT seriale (scenario `/dev/ttyUSBx`)
- [A72/send_sms.py](A72/send_sms.py) — invio SMS via AT
- [A72/read_sms.py](A72/read_sms.py) — lettura SMS via AT
- [A72/hilink_sms.py](A72/hilink_sms.py) — wrapper API HTTP Huawei HiLink
- [A72/send_sms_hilink.py](A72/send_sms_hilink.py) — invio SMS via HiLink
- [A72/read_sms_hilink.py](A72/read_sms_hilink.py) — lettura SMS via HiLink
- [A72/requirements.txt](A72/requirements.txt)
- [A72/README.md](A72/README.md)

### 3.2 Fix applicato

Correzione parser risposta XML in [A72/hilink_sms.py](A72/hilink_sms.py):

- Prima: `<response>OK</response>` veniva interpretato come errore.
- Dopo: la risposta `OK` viene riconosciuta correttamente come successo.

Effetto: `send_sms_hilink.py` ora riporta `SMS inviato con successo` quando il modem conferma.

---

## 4) Interventi sul Raspberry

### 4.1 Configurazione IP statica richiesta

Impostato su `eth0`:

- IP: `192.168.6.207/24`
- Gateway: `192.168.6.1`
- DNS: `8.8.8.8`

Stato finale verificato:

- `eth0` con `192.168.6.207`
- route default via `192.168.6.1`

### 4.2 Pulizia completa legacy "solarnet"

Eseguita rimozione completa componenti legacy richiesti:

- Eliminata directory `/solarnet`
- Rimossi riferimenti da `/etc/rc.local`
- Rimossi file web legacy denominati `solarnet.*`
- Verifica finale: nessun riferimento residuo `solarnet` su percorsi operativi controllati

### 4.3 Deploy toolkit A72 sul Raspberry

Toolkit copiato in:

- `/home/pi/pi_corna/A72`

---

## 5) Diagnostica prestazioni Raspberry durante setup

Snapshot principali:

- CPU: 1 core (carico elevato durante `apt/dpkg` è normale)
- RAM totale: ~429 MiB
- Swap: ~100 MiB (uso moderato durante installazioni)
- Disco root: ~41% usato
- Temperatura: ~40–42°C
- Throttle flag: `0x50000` (eventi storici, nessun blocco operativo attivo durante test)

Conclusione: sistema limitato ma stabile per il carico previsto.

---

## 6) Stato modem/SIM e test SMS

### 6.1 Fase iniziale (prima correzione SIM)

- Invio SMS falliva con errore modem `113054`
- Indicatori anomali: storage SMS non disponibile (`LocalMax/SimMax` incoerenti)

### 6.2 Dopo reinserimento SIM corretto

Stato modem/SIM tornato operativo:

- `ConnectionStatus=901`
- `ServiceStatus=2`
- `SimStatus=1`
- Storage SMS disponibile (`LocalMax=500`, `SimMax=50`)
- Inbox valorizzata (`LocalInbox` > 0)

### 6.3 Test funzionali eseguiti

- Invio SMS via script HiLink: **OK** (dopo fix parser)
- Ricezione SMS verificata via inbox modem: **OK**
  - Messaggio ricevuto rilevato da `+393427922612`

---

## 7) Accesso WebUI modem

Chiarimento operativo consolidato:

- Raspberry: `192.168.6.207` (LAN)
- Modem HiLink: `192.168.8.1` (rete USB)

Per aprire WebUI dal PC quando non si è sulla rete `192.168.8.x`, usare tunnel SSH:

`plink -N -L 18081:192.168.8.1:80 pi@192.168.6.207 -pw "***"`

poi browser su:

`http://127.0.0.1:18081`

---

## 8) Stato finale

### Completato

- [x] Rete Raspberry impostata come richiesto
- [x] Pulizia completa legacy `solarnet`
- [x] Toolkit SMS creato e deployato (`A72`)
- [x] Diagnostica prestazioni macchina
- [x] Test invio/ricezione SMS riusciti
- [x] Correzione bug parser `OK` in invio HiLink

### Operativo ora

- Invio SMS: **funzionante**
- Ricezione SMS: **funzionante**
- Modem HiLink/API: **funzionante**

---

## 9) Suggerimenti next step

1. Aggiungere logging persistente invio/ricezione in `A72` (CSV/JSON con timestamp).
2. Aggiungere comando `watch` robusto con deduplica e retry automatico.
3. Gestire codici errore HiLink con mappa esplicita (es. SIM lock, rete, credito).
4. Integrare invio/ricezione SMS nel flusso monitoraggio principale (alert bidirezionali).

---

## 10) Nota di tracciabilità

Questo report documenta le attività eseguite in questa sessione fino alla verifica finale ricezione SMS.
