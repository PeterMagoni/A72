# Piano di Sviluppo - Solarnet Monitoring System

## Stato Attuale (Febbraio 2026)

### Cosa funziona
- Polling Modbus TCP (SmartLogger + 2 inverter) con loop continuo
- Broker MQTT embedded (amqtt) + ricezione dati CCI Selta
- Digital Twin pvlib con meteo real-time (Open-Meteo)
- Storage su SQLite, Excel, JSON snapshot
- Allerta WhatsApp (CallMeBot) per squilibrio stringhe e isolamento
- Analisi base con pvanalytics (clipping, outlier)
- Dashboard 6-panel (analyze_data.py)

### Dati raccolti
- **SQLite**: ~43k record, dal 12/01/2026
- **JSON**: ~2660 file NDJSON (~271 MB), dal 02/02/2026
- **Dispositivi**: Logger_10, Inverter_2 (8 kWp), Inverter_8 (36 kWp), Weather, CCI

---

## Fase 1 - Igiene del Codice ✅ COMPLETATA

### 1.1 Gestione Configurazione
- [x] Creato `config.yaml` con tutti i parametri (impianto, Modbus, MQTT, CCI, soglie, storage, logging)
- [x] Creato `.env` e `.env.example` per credenziali sensibili (WA_PHONE, WA_API_KEY, CCI_USER/PASS)
- [x] Integrato `python-dotenv` per caricamento automatico

### 1.2 Dipendenze
- [x] Generato `requirements.txt` con versioni pinned
- [x] Verificata compatibilita Python 3.13 free-threaded (lazy imports per h5py/kiwisolver)
- [x] Documentati workaround per cp313t (pvlib e matplotlib degradano gracefully)

### 1.3 Version Control
- [x] Creato `.gitignore` (esclude .env, .venv/, *.db, letture/, logs/, *.xlsx, *.png)
- [ ] Inizializzare repository Git (a cura utente)

### 1.4 Logging
- [x] Modulo `solarnet/logger_setup.py` con RotatingFileHandler (5MB, 5 backups)
- [x] Livelli: DEBUG/INFO/WARNING/ERROR su console + file

---

## Fase 2 - Modularizzazione ✅ COMPLETATA

Monolite `test_smartlogger.py` (984 righe) suddiviso in 8 moduli:

```
solarnet/
  __init__.py          # Package v2.0.0
  config.py            # Caricamento config.yaml + .env, dot-notation access
  logger_setup.py      # RotatingFileHandler console + file
  modbus_client.py     # REGISTER_META (80+ registri), collect_data(), decode helpers
  mqtt_service.py      # MQTTService: broker embedded + client + handler CCI Selta
  digital_twin.py      # DigitalTwin: pvlib lazy, fallback irradiance-proportional
  storage.py           # Storage: SQLite, Excel, JSON I/O, pivot_results()
  alerts.py            # AlertManager: WhatsApp, soglie configurabili
  analytics.py         # pvanalytics batch + MPPT distribution
  cli.py               # Orchestratore: build_parser(), run_single(), run_loop()
```

### Caratteristiche
- Ogni modulo ha una sola responsabilita
- `cli.py` orchestra tutto senza logica di business
- Import lazy per pvlib/h5py (compatibilita cp313t)
- Fallback graceful quando matplotlib non disponibile

---

## Fase 3 - Analisi Avanzata ✅ COMPLETATA

### `solar_performance.py` (~500 righe, standalone)

```python
class SolarPerformanceAnalyzer:
    # Data Loading
    load_data()              # Merge SQLite + JSON
    _load_sqlite()           # power_logs -> DataFrame wide
    _load_json_weather()     # GHI, DNI, DHI, temp da JSON
    _load_json_strings()     # PV1-8 V/I per inverter

    # Performance Ratio
    compute_pr()             # PR giornaliero per inverter
    compute_pr_normalized()  # PR corretto per temperatura (IEC 61724)

    # Digital Twin
    simulate_expected()      # pvlib con meteo reale (lazy, skip se non disponibile)

    # Anomalie (pvanalytics)
    detect_anomalies()       # Clipping, outlier, stuck, night production, gaps
    detect_string_mismatch() # Squilibrio PV1-PV8

    # Perdite
    compute_losses()         # Termiche, clipping, inverter efficiency

    # Degradazione (rdtools)
    compute_degradation()    # Year-on-year rate

    # Report
    generate_report()        # Dashboard 8-panel PNG (se matplotlib disponibile)
    export_csv()             # Tabella KPI
    print_summary()          # Console testuale
    run_all()                # Pipeline completa
```

### CLI
```bash
python solar_performance.py                          # Ultimi 7 giorni
python solar_performance.py --days 30
python solar_performance.py --start 2026-01-15 --end 2026-02-06
python solar_performance.py --inverter Inverter_2
python solar_performance.py --output report_feb/
```

### Risultati dal DB reale (7 giorni)
- 36502 record analizzati (Inverter_2 + Inverter_8)
- Inverter_2: picco 4096 W, PR medio 72.5%
- Inverter_8: picco 31421 W, PR medio 126.1%
- KPI esportati in CSV

---

## Fase 4 - Dashboard Web ✅ COMPLETATA

### `solarnet/api/main.py` (FastAPI)

**Endpoints REST:**
- `GET /api/live` - Dati real-time ultimo polling
- `GET /api/history?hours=24` - Serie storiche
- `GET /api/kpi?days=7` - PR, yield, anomalies aggregati
- `GET /api/alerts` - Allarmi attivi (ultime 24h)
- `GET /api/weather` - Meteo attuale (Open-Meteo)

**WebSocket:**
- `WS /ws/telemetry` - Streaming real-time con auto-reconnect

**Frontend:**
- Dashboard inline (Tailwind CSS + Chart.js) - nessun file template esterno
- Pannelli: potenza istantanea, produzione giornaliera, PR trend, stato stringhe, allarmi, meteo
- Aggiornamento real-time via WebSocket

**Avvio:**
```bash
python -m solarnet.api.main    # http://localhost:8000
```

---

## Fase 5 - Affidabilita e Operativita ✅ COMPLETATA

### `solarnet/resilience.py`

- **ConnectionManager**: Reconnect con backoff esponenziale (base * 2^retry, max 5min, max 10 tentativi)
- **DataRotator**: Compressione JSON dopo 7 giorni, eliminazione dopo 90 giorni
- **DatabaseBackup**: Backup SQLite giornaliero (API backup nativa), retention 30 giorni
- **HealthMonitor**: Tracking uptime, poll count, errori, data gap (allarme dopo 10min)

### Testato
- Backoff esponenziale verificato (delay crescente)
- Health monitor: uptime, poll count, error count funzionali
- Data rotator: run sicuro anche senza file
- Database backup: backup creato con successo dal DB reale

---

## Fase 6 - Espansioni Future ✅ COMPLETATA (placeholder)

### 6.1 IEC 60870-5-104 - `solarnet/iec104.py`
- Server placeholder con PARAMETER_IOA_MAP (16 mapping)
- `update_value()`, `update_from_results()`, `get_data_model()`
- Pronto per integrazione con lib60870

### 6.2 Previsione Produzione - `solarnet/forecast.py`
- `ProductionForecaster`: Ridge regression su features meteo
- Open-Meteo forecast API per previsione giorno successivo
- Training su dati storici SQLite, predizione con intervallo di confidenza

### 6.3 Ottimizzazione Autoconsumo - `solarnet/self_consumption.py`
- `SelfConsumptionAnalyzer`: analisi produzione vs consumo
- `hourly_profile()`: profilo orario medio
- `suggest_load_shifting()`: suggerimenti schedulazione carichi

### Da implementare (futuro)
- [ ] Multi-impianto (database multi-tenant)
- [ ] Storage batterie (SOC, strategia carica/scarica)
- [ ] Windows Service (nssm/pywin32)

---

## Risultati Test Suite

**Data**: 07/02/2026
**Risultato**: **32 PASS, 0 FAIL, 0 SKIP** ✅

| Fase | Test | Risultato |
|------|------|-----------|
| 1 - Igiene | config.yaml, .env, requirements.txt, .gitignore | 4/4 PASS |
| 2 - Modularizzazione | 10 moduli (config, logger, modbus, mqtt, twin, storage, alerts, analytics, cli) | 10/10 PASS |
| 3 - Analisi Avanzata | SolarPerformanceAnalyzer, data loading, pipeline completa | 4/4 PASS |
| 4 - Dashboard Web | API module, FastAPI endpoints, HTML dashboard, endpoint calls | 4/4 PASS |
| 5 - Affidabilita | ConnectionManager, HealthMonitor, DataRotator, DatabaseBackup | 5/5 PASS |
| 6 - Espansioni | forecast, self_consumption, iec104, inizializzazione | 5/5 PASS |

### Nota su Python 3.13 free-threaded (cp313t)
- pvlib non disponibile (manca h5py wheel per cp313t) → **digital twin usa fallback irradiance-proportional**
- matplotlib non disponibile (manca kiwisolver wheel) → **report grafico saltato, KPI CSV comunque generato**
- Tutti i moduli funzionano in modalita degradata senza errori

---

## Priorita e Sequenza

| Fase | Descrizione | Priorita | Stato |
|------|-------------|----------|-------|
| 1 | Igiene codice | Alta | ✅ Completata |
| 2 | Modularizzazione | Alta | ✅ Completata |
| 3 | solar_performance.py | Alta | ✅ Completata |
| 4 | Dashboard Web | Media | ✅ Completata |
| 5 | Affidabilita | Media | ✅ Completata |
| 6 | Espansioni | Bassa | ✅ Placeholder pronti |

---

## Problemi Noti

### Ambiente
- Python 3.13.3 free-threaded (cp313t): mancano wheel per kiwisolver, h5py, statsmodels
- Soluzione: lazy imports + fallback graceful (nessun crash)
- Alternativa: installare MSVC Build Tools oppure passare a Python 3.13 standard (non-free-threaded)

### Operativi
- Inverter 8, Stringa 2 stagnante (verifica fisica necessaria)
- Inverter 2 isolamento a 0.32 MOhm (sotto soglia 0.5 MOhm)
- PR Inverter_8 > 100% (possibile errore nei dati kWp o metadata)
- Efficienza inverter anomala nei dati (power_dc probabilmente non corretto)

### Da Fare
- [x] Inizializzare repository Git e primo commit
- [ ] Installare MSVC Build Tools per abilitare pvlib/matplotlib completi
- [ ] Configurare Windows Service per esecuzione continua (script `setup_windows_service.ps1` pronto)
- [ ] Verificare fisicamente Stringa 2 dell'Inverter 8
- [x] Migliorare acquisizione meteo (DNI/DHI) per POA accurato
- [x] Filtro elevazione solare (>15°) per regressione kWp robusta

---

## File Creati

| File | Righe | Descrizione |
|------|-------|-------------|
| `config.yaml` | ~80 | Configurazione centralizzata |
| `.env` / `.env.example` | ~5 | Credenziali sensibili |
| `requirements.txt` | ~20 | Dipendenze pinned |
| `.gitignore` | ~15 | Esclusioni version control |
| `solarnet/__init__.py` | 3 | Package init v2.0.0 |
| `solarnet/config.py` | ~60 | Config loader (YAML + dotenv) |
| `solarnet/logger_setup.py` | ~40 | Rotating file handler |
| `solarnet/modbus_client.py` | ~350 | Modbus client + 80 registri |
| `solarnet/mqtt_service.py` | ~120 | MQTT broker + client + CCI |
| `solarnet/digital_twin.py` | ~110 | pvlib lazy + fallback |
| `solarnet/storage.py` | ~160 | SQLite/Excel/JSON I/O |
| `solarnet/alerts.py` | ~100 | WhatsApp + anomaly checks |
| `solarnet/analytics.py` | ~80 | pvanalytics batch + MPPT |
| `solarnet/cli.py` | ~280 | CLI orchestrator |
| `solarnet/api/main.py` | ~250 | FastAPI + WebSocket + HTML |
| `solarnet/resilience.py` | ~200 | Backoff, rotation, backup, health |
| `solarnet/forecast.py` | ~150 | ML forecast (Ridge) |
| `solarnet/self_consumption.py` | ~120 | Autoconsumo analysis |
| `solarnet/iec104.py` | ~100 | IEC 104 placeholder |
| `solar_performance.py` | ~500 | Standalone analyzer |
| `test_all_phases.py` | ~450 | Test suite 32 test |
