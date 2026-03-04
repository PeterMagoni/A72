# Report completo attività — Teledistacco Raspberry (HiLink + Teltonika)

**Data aggiornamento:** 2026-03-04  
**Ambiente:** Windows + Raspberry Pi + Router Teltonika RUT240 (RutOS 07.04.5)  
**Obiettivo generale:** rendere affidabile il sistema di teledistacco via SMS con hardware reale (Iono Pi), mantenendo compatibilità multi-modem.

---

## 1) Executive summary

Nel periodo coperto sono state completate:

1. **Integrazione hardware reale su Raspberry** (relay/input/RTC) e rimozione progressiva del comportamento simulato.
2. **Hardening del flusso Huawei HiLink** fino a raggiungere comportamento stabile in produzione.
3. **Ristrutturazione e troubleshooting approfondito Teltonika** su più piani (Web API, UBUS, CGI bridge, Modbus TCP).
4. **Consolidamento operativo**: systemd pulito, evitare doppie istanze, audit invariato, whitelist invariata.

Esito attuale:
- **HiLink: operativo e stabile.**
- **Teltonika: ricezione webhook OK, invio SMS reply non affidabile/non disponibile sui path testati di firmware.**
- **Modbus TCP Teltonika: porta 502 attivata, ma mappa registri SMS write incompleta/non compatibile (numero scrivibile, testo non scrivibile).**

---

## 2) Obiettivi e vincoli rispettati

### Obiettivi raggiunti
- Supporto operativo per controllo teledistacco con hardware reale.
- Affidabilità del ciclo comandi SMS per canale HiLink.
- Persistenza audit e sicurezza logica (whitelist) mantenute.

### Vincoli rispettati
- **Nessuna rimozione del supporto HiLink esistente**.
- Preservato il flusso di polling dove richiesto.
- Conservato il sistema di audit (`CSV` + `JSONL`) e whitelist.

---

## 3) Cronologia tecnica sintetica

## Fase A — Integrazione hardware + refactor iniziale
- Integrazione Iono Pi RTC e GPIO reali nello script di risposta SMS.
- Predisposizione architettura multi-modem (HiLink/Teltonika) in parallelo.
- Passaggio da stato simulato verso interfaccia hardware reale.

## Fase B — Deploy e stabilizzazione servizio
- Organizzazione componenti in struttura dedicata (`hilink/`, `teltonika/` dove utile).
- Allineamento file di configurazione runtime.
- Stabilizzazione servizi `systemd` e cleanup processi duplicati.

## Fase C — Troubleshooting Teltonika (esteso)
- Ricezione SMS via forwarding HTTP verificata (webhook raggiungibile).
- Esecuzione comando locale/relay verificata.
- Problema persistente lato **reply SMS**: timeout/401/path non implementati.

## Fase D — Decisione operativa temporanea
- Passaggio a **HiLink-only** in produzione per continuità operativa.
- Redazione post-mortem Teltonika e aggiornamento documentazione.

## Fase E — Riapertura analisi Teltonika “con metodo”
- Implementazione script test API Teltonika moderno con:
  - login token,
  - refresh automatico,
  - retry e backoff,
  - fallback `webapi -> cgi -> ubus`,
  - preflight modem.
- Nuovo tentativo bypass via **Modbus TCP**.

---

## 4) File principali coinvolti

## Script core
- `A72/teledistacco_sms_responder.py`
  - Integrazione GPIO reali / timing robusto.
  - Antiduplicazione messaggi.
  - Delay risposta SMS e delay lettura stato post-switch.

## Configurazioni
- `A72/teledistacco_config.yaml`
- `A72/hilink/teledistacco_config_hilink.yaml`
  - Allineamento pin input, stato default output e timing runtime.

## Diagnostica Teltonika
- `A72/teltonika_sms_api_test.py`
  - Modalità `auto/webapi/cgi/ubus`.
  - Retry login/send, timeout separati, preflight modem.
- `A72/teltonika_modbus_sms_test.py`
  - Invio SMS tramite registri Modbus TCP (test bypass API).
- `deploy/probe_teltonika_api_paths.py`
  - Discovery endpoint API disponibili/non implementati.

## Documentazione operativa
- `A72/TELTONIKA_POSTMORTEM.md`
- `A72/README.md`
- `REPORT_ATTIVITA_RASPBERRY_SMS_2026-03-02.md`

---

## 5) Hardening HiLink completato

Interventi completati:
- Correzione doppio processo / doppia risposta SMS.
- Introduzione finestra anti-duplicato sui messaggi in ingresso.
- Ritardo invio reply (10s) per evitare race/collisioni modem.
- Ritardo lettura input post-switch per stato fisico coerente.
- Correzione pin ingresso a `GPIO16`.

Risultato:
- Pipeline HiLink stabile in esercizio continuo.

---

## 6) Diagnosi Teltonika eseguita (dettaglio)

## 6.1 Web API (/api)
- Login API: funzionante (`/api/login`, token/ubus session ottenuta).
- Endpoint send SMS testati: non disponibili/non implementati su firmware corrente.
- Evidenze tipiche: `404 Endpoint not implemented`, `501 Endpoint for actions/config not implemented`.

## 6.2 UBUS (/ubus)
- Chiamate di preflight modem rispondono in più casi (`set/get sms mode`, storage, format).
- Invio SMS via metodo modem (`send_sms`) non affidabile: timeout persistenti/errore non risolto.

## 6.3 CGI bridge
- Endpoint legacy testato (`/cgi-bin/sms_send`) con parametri sessione/login.
- Esito non deterministico/inaffidabile, non idoneo a produzione.

## 6.4 Modbus TCP (bypass)
- Inizialmente nessun listener su 502.
- Installazione/attivazione servizio Modbus router e verifica processi.
- Correzione porta Modbus a `502` e listener confermato.
- Test script Modbus:
  - scrittura numero su registro area phone: possibile,
  - scrittura testo SMS su area testo: `illegal address`.
- Conclusione: mappa registri SMS write non completa/abilitata sul firmware/config corrente.

---

## 7) Ultimo stato verificato (snapshot)

1. **Modbusd attivo su 502**: verificato durante test.  
2. **Test invio SMS Modbus fallito su blocco testo** (`exception code 2`).  
3. Probe endpoint API conferma assenza path di invio SMS realmente implementato.  
4. Nella fase finale il router è risultato temporaneamente non raggiungibile da LAN, bloccando ulteriori prove immediate.

---

## 8) Stato produzione consigliato

## Raccomandazione attuale
- Tenere **HiLink come canale primario di produzione** (stabile).
- Mantenere Teltonika in ramo diagnostico/sperimentale finché non viene validato un path di invio reply realmente supportato dal firmware target.

## Motivazione
- Le funzioni di comando locali e ricezione eventi sono disponibili.
- Il blocco è specifico del **send SMS outbound** lato Teltonika su firmware attuale.

---

## 9) Checklist attività completate

- [x] Integrazione hardware reale relay/input su Raspberry.
- [x] Mantenzione audit e whitelist.
- [x] Hardening completo percorso HiLink.
- [x] Eliminazione doppie istanze servizio e doppi reply.
- [x] Script diagnostico Teltonika con token/retry/fallback.
- [x] Discovery endpoint API Teltonika.
- [x] Tentativo bypass via Modbus TCP con apertura porta 502.
- [x] Documentazione post-mortem e report tecnico.

---

## 10) Gap aperti (Teltonika)

1. Endpoint SMS send non implementati nel piano API firmware utilizzato.
2. UBUS send path con timeout/intermittenza non risolta.
3. Registri Modbus per testo SMS non scrivibili nella configurazione attuale.
4. Necessario verificare eventuale differenza su firmware più recente o feature package dedicato SMS API/modem integration.

---

## 11) Prossime azioni proposte (quando si riprende Teltonika)

1. Ripristino reachability router e raccolta log runtime (`modbusd`, mobile utilities, ubus/rpcd).
2. Export completo configurazioni UCI legate a mobile/sms/modbus.
3. Verifica firmware branch più recente con changelog API SMS.
4. Re-test automatico con suite:
   - `webapi` endpoint discovery,
   - `ubus` send con timeout lungo e diagnostica radio/SIM,
   - `modbus` con scan RW registri e validazione trigger.
5. Solo dopo evidenza positiva: reintegro Teltonika nel responder di produzione.

---

## 12) Nota sicurezza

Nel report non sono riportate credenziali in chiaro; usare i file di configurazione locali protetti (`.yaml`, `.env`) e, in ambienti condivisi, preferire variabili d’ambiente/secrets manager.

---

## 13) Conclusione

Il progetto è **operativamente coperto** grazie alla stabilizzazione HiLink e all’integrazione hardware reale.  
L’analisi Teltonika è stata approfondita su tutti i piani tecnici principali; allo stato attuale il canale di invio SMS non ha ancora una via affidabile su firmware/config testati.  
La base codice e la diagnostica sviluppata consentono comunque una ripartenza rapida non appena si dispone di firmware/path supportati in modo esplicito.
