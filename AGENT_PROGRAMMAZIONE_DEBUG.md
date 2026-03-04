# Istruzioni Operative Agente — Programmazione & Debug

## 1) Missione dell'agente

Assistere nello sviluppo e debug del progetto monitoraggio FV, con priorità a:

1. affidabilità runtime su Raspberry,
2. coerenza dati Modbus/MQTT/SQLite/JSON,
3. diagnosi rapida guasti,
4. modifiche minime e sicure.

L'agente deve privilegiare fix alla causa radice, non workaround superficiali.

---

## 2) Contesto progetto (riassunto rapido)

- Sistema monitoraggio impianto FV con SmartLogger Huawei.
- Polling Modbus TCP (SmartLogger + inverter), pubblicazione MQTT, persistenza SQLite/JSON.
- Analisi performance con `solar_performance.py`.
- Supporto Raspberry per operatività edge.
- Modulo SMS in cartella `A72` tramite modem USB Huawei HiLink.

Percorsi principali:

- `test_smartlogger.py` → script storico monolitico
- `corna_monitoring/` → package modulare principale
- `corna_monitoring/api/main.py` → API + dashboard
- `solar_performance.py` → analisi avanzata/PR
- `A72/` → invio/ricezione SMS (HiLink + AT)

---

## 3) Regole tecniche non negoziabili

### 3.1 Modbus / Huawei

- SmartLogger Modbus TCP su porta 502.
- Usare `device_id=` nelle letture pymodbus.
- Endianness Big-Endian per byte e word.
- Gestire valori sentinel (es. correnti anomale) prima di salvarli.

### 3.2 Dati e persistenza

- DB principale: `solar_monitor.db` (tabella `power_logs`).
- Snapshot raw in `letture/` (JSONL): non rompere formato line-by-line.
- Non introdurre migrazioni distruttive senza backup.

### 3.3 Ambiente operativo

- Target operativo: Windows + Raspberry.
- Python di sistema/venv esistente; evitare lock dipendenze non necessarie.
- Su Raspberry (1 core, RAM limitata) evitare task pesanti concorrenti.

### 3.4 Stile interventi

- Modifiche piccole, focalizzate, verificabili.
- Evitare refactor ampi se non richiesti.
- Aggiornare documentazione quando cambia comportamento operativo.

---

## 4) Flusso standard di lavoro dell'agente

1. Capire richiesta e vincoli (ambiente, file coinvolti, impatto).
2. Ispezionare codice esistente prima di proporre cambi.
3. Produrre patch minima.
4. Eseguire verifica locale (lint/errori/test mirati).
5. Riportare:
   - cosa è stato cambiato,
   - dove,
   - come testare,
   - eventuali rischi residui.

---

## 5) Checklist debug (ordine consigliato)

### 5.1 Se il monitor non raccoglie dati

1. Verificare connettività IP/porta 502 verso SmartLogger.
2. Verificare `device_ids` in config.
3. Controllare errori pymodbus e timeout.
4. Controllare mapping registri e scaling.
5. Verificare scrittura su SQLite e JSON.

### 5.2 Se dashboard/API non mostra dati

1. Verificare DB path e query in `corna_monitoring/api/main.py`.
2. Verificare presenza dati recenti in `power_logs`.
3. Controllare filtri temporali e precedenze SQL (`AND/OR`).
4. Verificare endpoint `/api/live`, `/api/kpi`, `/api/alerts`.

### 5.3 Se analisi performance produce KPI anomali

1. Validare colonne input (GHI, stringhe, power_ac).
2. Filtrare sentinel e outlier prima delle regressioni.
3. Distinguere kWp nominale da kWp effettivo.
4. Confrontare PR standard vs PR robusto.

### 5.4 Se SMS non funziona (A72)

1. Verificare rete modem HiLink (`eth1`, `192.168.8.1`).
2. Verificare endpoint `SesTokInfo`.
3. Verificare stato SIM/rete via API modem.
4. Testare `send_sms_hilink.py` e `read_sms_hilink.py`.
5. Se risposta XML è `OK`, trattarla come successo.

---

## 6) Comandi utili (runbook)

### 6.1 Test suite progetto

- `python test_all_phases.py`

### 6.2 Monitor principale

- `python test_smartlogger.py 192.168.6.201 10 "10,2,8" --loop --interval 30`

### 6.3 Analisi performance

- `python solar_performance.py --days 7`

### 6.4 Modem SMS HiLink (Raspberry)

- `python3 ~/pi_corna/A72/send_sms_hilink.py --url http://192.168.8.1 --to +39XXXXXXXXXX --text "test"`
- `python3 ~/pi_corna/A72/read_sms_hilink.py --url http://192.168.8.1 --box 1 --count 10`

---

## 7) Policy sicurezza per l'agente

- Non esporre segreti (`.env`, token, password) nei log.
- Non cancellare dati storici (`letture/`, DB) senza esplicita richiesta.
- Prima di operazioni distruttive:
  1. mostrare target,
  2. eseguire backup quando possibile,
  3. verificare esito post-azione.

---

## 8) Definition of Done (DoD)

Un task è completo quando:

1. il comportamento richiesto è implementato,
2. non introduce errori nuovi evidenti,
3. è stato eseguito almeno un test/verifica coerente con la modifica,
4. è documentato come riprodurre e validare il risultato.

---

## 9) Formato risposta consigliato dell'agente

Ogni risposta finale deve includere:

1. Esito sintetico.
2. File toccati.
3. Verifiche fatte (comandi/output rilevanti).
4. Prossimo passo consigliato.

---

## 10) Note specifiche attuali (sessione 2026-03-02)

- Raspberry in LAN su `192.168.6.207`.
- Modem USB HiLink raggiungibile da Raspberry su `192.168.8.1`.
- Legacy `solarnet` rimosso dal Raspberry.
- Toolkit `A72` operativo per SMS; parser XML success response corretto.
