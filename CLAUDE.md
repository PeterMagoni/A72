# CLAUDE.md - Project Guide

## Project Overview

Solar energy monitoring system for Huawei SmartLogger 3000A photovoltaic installations. Polls inverters via Modbus TCP, aggregates telemetry, performs digital twin analysis (pvlib), advanced performance analysis with PR robusto, and sends alerts via WhatsApp.

**Location**: Bergamo, Italy (45.6983N, 9.6773E, 249m ASL)
**Hardware**: SmartLogger 3000A + SUN2000-8KTL (8kWp nom.) + SUN2000-36KTL (36kWp nom.)

## Architecture

- **Southbound**: Modbus TCP to 192.168.6.201:502
  - Device 10: SmartLogger (aggregated data)
  - Device 2: Inverter 1 (SUN2000-8KTL) — 2 stringhe attive su 8 (PV1, PV2)
  - Device 8: Inverter 2 (SUN2000-36KTL) — 5 stringhe attive su 8 (PV1,3,4,6,7); PV2,PV5,PV8 disconnesse
- **Northbound**: Embedded MQTT broker (localhost:1883)
  - Publishes to `corna_monitoring/telemetry/#`
  - Subscribes to `Selta/#` (CCI controller, SeltaFormat JSON)
- **Storage**: SQLite (`solar_monitor.db`), Excel, JSON snapshots in `letture/`
- **Weather**: Open-Meteo API (GHI_Irradiance, Ambient_Temp)
- **Alerts**: WhatsApp via CallMeBot API
- **MCP Server**: `unified_server.py` v4.0 in `../mcp-file-manager/` — multi-workspace, SQLite queries, robust encoding

## Key Files

| File | Purpose | Lines |
|------|---------|-------|
| `test_smartlogger.py` | Main monitoring app. Modbus polling, MQTT, digital twin, alerts | ~983 |
| `solar_performance.py` | Advanced analysis: pvlib, pvanalytics, PR robusto (30-step pipeline) | ~2900 |
| `test_all_phases.py` | Test suite (33 tests, 6 fasi) | ~470 |
| `corna_monitoring/` | Modular package: config, modbus, mqtt, storage, alerts, analytics, api, resilience | 14 modules |
| `corna_monitoring/api/main.py` | FastAPI dashboard with WebSocket, Chart.js | |
| `analyze_data.py` | Data analysis and chart generation from Excel exports | |
| `mqtt_logger.py` | MQTT message archiver (runs as daemon) | |
| `solar_monitor.db` | SQLite database (table: `power_logs`, ~50k records) | |
| `letture/` | JSON snapshots (~3000 JSONL files, all PV string data) | |
| `config.yaml` | Plant configuration (coordinates, Modbus, MQTT, inverters) | |
| `.env` | Secrets (CallMeBot API key, CCI credentials) | |
| `CHANGELOG_PR_ROBUST.md` | Detailed changelog of PR robusto implementation | |

## Running the Application

```bash
# Activate virtual environment first
.venv\Scripts\activate

# Single-shot poll
python test_smartlogger.py

# Continuous monitoring (recommended)
python test_smartlogger.py 192.168.6.201 10 "10,2,8" --loop --interval 30

# Full register discovery
python test_smartlogger.py 192.168.6.201 10 "10,2,8" --full

# Debug with raw Modbus frames
python test_smartlogger.py --trace --debug

# Performance analysis (30-step pipeline)
python solar_performance.py                          # ultimi 7 giorni
python solar_performance.py --days 30
python solar_performance.py --start 2026-01-15 --end 2026-02-06
python solar_performance.py --inverter Inverter_2

# Run test suite (33 tests)
python test_all_phases.py

# MQTT tools
python explore_mqtt.py       # topic discovery
python mqtt_logger.py        # archival daemon
python analyze_data.py       # Excel chart generation
```

## CLI Arguments (test_smartlogger.py)

- `host` - Target IP (default: 192.168.6.201)
- `device_id` - Primary device ID (default: 10)
- `device_ids` - Comma-separated IDs (e.g., "10,2,8")
- `--loop` - Continuous monitoring mode
- `--interval N` - Poll interval in seconds (default: 5)
- `--timeout N` - Request timeout (default: 1.2s)
- `--retries N` - Modbus retry count (default: 0)
- `--trace` - Print raw TX/RX hex dumps
- `--debug` - Enable pymodbus DEBUG logging
- `--full` - Poll address range 30000-41000
- `--excel FILE` - Excel output filename
- `--json FILE` - JSON output filename
- `--framer` - TCP/RTU framer selection

## solar_performance.py — Pipeline 30 Step

### Sezioni e metodi:

| Sez. | Step | Metodo | Descrizione |
|------|------|--------|-------------|
| 1 | 1 | `load_data()` | SQLite + JSON (weather, strings, grid, inverter detail) |
| 2 | 2 | `compute_solar_position()` | SPA NREL, airmass Kasten-Young |
| 3 | 3 | `compute_clearsky()` | Ineichen/Perez, Simplified Solis, Bird |
| 4 | 4 | `compute_irradiance_advanced()` | Decomposizione Erbs/DISC/DIRINT, trasposizione Perez |
| 5 | 5 | `compute_cell_temperature()` | SAPM, PVsyst, Faiman, NOCT-SAM |
| 6 | 6 | `compute_iam()` | Physical, ASHRAE, Martin-Ruiz, SAPM |
| 7 | 7 | `compute_spectral_mismatch()` | First Solar, SAPM |
| 8 | 8 | `compute_bifacial()` | Infinite sheds |
| 9 | 9 | `compute_soiling_snow()` | Kimber, HSU |
| 10 | 10 | `simulate_expected()` | ModelChain end-to-end |
| 11 | 11-13 | `compute_pr()` / `_normalized()` / `_energy_weighted()` | PR standard IEC 61724 (3 varianti) |
| **11B** | **14-18** | **PR Robusto** | **Basato su stringhe PV + meteo cross-validation** |
| | 14 | `compute_dc_from_strings()` | P_DC = sum(V_i * I_i), filtro sentinel |
| | 15 | `compute_kwp_effective()` | Regressione P_DC vs GHI, kWp effettivo |
| | 16 | `calibrate_string_irradiance()` | Stringhe come sensori irradianza |
| | 17 | `cross_validate_inverters()` | Rapporto potenze vs rapporto kWp |
| | 18 | `compute_pr_robust()` | PR = P_AC / (GHI/1000 * kWp_eff * 1000) |
| 12 | 19-20 | `run_pvanalytics_quality()` / `_irradiance_qc()` | Data quality pvanalytics |
| 13 | 21-23 | Clipping, clearsky, daytime detection | Feature detection pvanalytics |
| 14 | 24-25 | Capacity estimation, orientation | System analysis pvanalytics |
| 15 | 26-27 | `detect_anomalies()` / `detect_string_mismatch()` | Anomaly detection |
| 16 | 28 | `compute_losses()` | Loss decomposition (8 categorie) |
| 17 | 29 | `compute_energy_balance()` | Bilancio energetico |
| 18 | 30 | `compute_degradation()` | rdtools year-on-year |
| Output | | `generate_report()` / `export_csv()` / `print_summary()` | Dashboard PNG + CSV + JSON |

### Output files (in `reports/`):

- `performance_dashboard.png` — 16-panel dashboard (richiede matplotlib)
- `performance_kpi.csv` — KPI per inverter (PR, perdite, anomalie, kWp_eff)
- `pr_robust.json` — Dati dettagliati PR robusto (kWp_eff, calibrazione, cross-val)
- `clearsky_detection.json`, `irradiance_qc.json`, `soiling_results.json`

## Key Dependencies

- `pymodbus` - Modbus TCP client
- `paho-mqtt` / `amqtt` - MQTT client + embedded broker
- `pvlib` - PV system modeling / digital twin (degraded mode su Python 3.13t)
- `pvanalytics` - Solar data quality analysis
- `pandas` / `openpyxl` - Data manipulation & Excel export
- `numpy` / `scipy` - Numerical computation, regression
- `matplotlib` - Chart generation (mancante su 3.13t, kiwisolver wheel assente)
- `requests` - HTTP (weather API, WhatsApp)
- `fastapi` / `uvicorn` - Dashboard web API
- `pyyaml` / `python-dotenv` - Configuration

## Database Schema

```sql
CREATE TABLE power_logs (
    timestamp DATETIME,
    device TEXT,        -- "Logger_10", "Inverter_2", "Inverter_8", "Weather", "System", "CCI_*"
    power_ac REAL,      -- Watts
    power_dc REAL,      -- Watts (ATTENZIONE: valori spesso 0, usare DC da stringhe JSON)
    temp_inv REAL,      -- Celsius
    status REAL,        -- Status code (512 = normal)
    yield_daily REAL,   -- kWh
    expected_p REAL,    -- Theoretical power from digital twin (W)
    insulation REAL,    -- MO
    pv1_i REAL,         -- PV string 1 current (A)
    pv2_i REAL,         -- PV string 2 current (A)
    PRIMARY KEY (timestamp, device)
);
-- NOTA: solo pv1_i e pv2_i salvati. PV3-PV8 disponibili solo nei file JSON in letture/
-- ~50,553 records totali, ~25k per inverter
```

## JSON Snapshot Format (letture/)

File JSONL, nome: `solar_data_YYYYMMDD_HHMM.json`, un record per riga:
```json
{"Timestamp": "2026-02-05T12:30:04", "Device": "Inverter_8", "Address": 32016, "Parameter": "PV1_Voltage", "Value": 698.0, "Unit": "V"}
{"Timestamp": "2026-02-05T12:30:04", "Device": "Inverter_8", "Address": 32017, "Parameter": "PV1_Current", "Value": 5.62, "Unit": "A"}
```

### Parametri importanti nei JSON:
- `PV1_Voltage`..`PV8_Voltage` — Tensione per stringa (V)
- `PV1_Current`..`PV8_Current` — Corrente per stringa (A)
- `GHI_Irradiance` — Irradianza globale orizzontale (W/m2), Device="Weather"
- `Ambient_Temp` — Temperatura ambiente (C), Device="Weather"
- `Input_Power_DC`, `Active_Power`, `Daily_Yield`, etc. — Device="Inverter_X"

## MPPT Layout (SUN2000-36KTL, Inverter_8)

| MPPT | Stringa A | Stringa B | Stato |
|------|-----------|-----------|-------|
| MPPT1 | PV1 (attiva, ~5.6A) | PV2 (disconnessa, 0A) | Parziale |
| MPPT2 | PV3 (attiva, ~2.6A) | PV4 (attiva, ~5.5A) | OK |
| MPPT3 | PV5 (disconnessa, sentinel 655A!) | PV6 (attiva, ~5.6A) | Parziale |
| MPPT4 | PV7 (attiva, ~5.8A) | PV8 (disconnessa, 0A) | Parziale |

Le stringhe nello stesso MPPT condividono la stessa tensione.
**PV5 riporta 655.34A = valore sentinel Modbus (stringa disconnessa).**

## Modbus Register Conventions

- **Address format**: physical address = 30000 + offset + 1
- **Aggregated registers** (ID 10): 40000-41000 range (system totals)
- **Inverter registers** (ID 2, 8): 32000-33000 range (per-device)
  - 32016-32031: PV string voltages/currents (PV1-PV8)
- **Big-endian decoding**: 32-bit values use 2 consecutive addresses (MSB first)
- **Sentinel values**: 0xFFFF (U16), 0x7FFF (I16), 0x80000000 (I32) = invalid/missing
  - PV5_Current = 655.34A e un sentinel noto (stringa disconnessa su Inv_8)
- **Scaling**: gain factor per register (e.g., /1000 for kW, /100 for kWh, /10 for temperature)

## Alert Thresholds

- **String imbalance**: >20% current difference between PV strings
- **Insulation resistance**: <0.5 MO (ground fault risk)
- **Performance ratio anomaly**: >140% (indicates metadata/calculation error)
- **Sentinel current**: >25A (indicates invalid Modbus reading for PV string)

## Known Issues & Data Quality

1. **kWp nominali errati**: i kWp dichiarati (8/36 kWp) non corrispondono alla capacita realmente connessa. Usare `kwp_effective` dal PR robusto.
2. **power_dc nel DB quasi sempre 0**: il campo power_dc nel SQLite e inaffidabile. Usare P_DC calcolato dalle stringhe (V*I) dai JSON.
3. **PV5 sentinel**: Inverter_8 PV5_Current riporta 655.34A (valore Modbus invalido). Filtrato in solar_performance.py (I > 25A -> 0).
4. **GHI orizzontale vs POA**: i dati meteo Open-Meteo forniscono GHI sul piano orizzontale, non POA (Piano dei pannelli). In inverno a 45N con tilt 30, POA >> GHI (~1.5x). Questo gonfia il kWp_effective da regressione.
5. **pvlib degraded mode**: Python 3.13 free-threaded (cp313t) manca wheel h5py/kiwisolver. pvlib e matplotlib non funzionano completamente.
6. **3 stringhe disconnesse** su Inv_8: PV2, PV5, PV8 riportano 0A (o sentinel). Da investigare causa fisica.

## Test Suite

```bash
python test_all_phases.py
# 33 PASS, 0 FAIL, 0 SKIP
```

| Fase | N Test | Descrizione |
|------|--------|-------------|
| 1 | 4 | Igiene codice (config.yaml, .env, requirements.txt, .gitignore) |
| 2 | 10 | Modularizzazione (package corna_monitoring/, 14 moduli) |
| 3 | 4 | Analisi avanzata (solar_performance.py, 30 step + PR robusto) |
| 4 | 4 | Dashboard web (FastAPI, WebSocket, Chart.js) |
| 5 | 4 | Affidabilita (resilience, backoff, health monitor, backup) |
| 6 | 5 | Espansioni future (forecast, self-consumption, IEC 104) |
| **Tot** | **33** | |

## Development Notes

- Python 3.13.3 (free-threaded variant) with venv at `.venv/`
- No build system configured
- Not under version control
- Configuration: `config.yaml` + `.env` (was hardcoded, now externalized)
- Documentation in `istruzioni.txt` (Italian)
- PV array: 30 degrees tilt, 180 degrees azimuth (south-facing)
- MCP server: `../mcp-file-manager/unified_server.py` v4.0 (multi-workspace, SQLite, robust encoding)

## Sviluppi futuri

1. **POA da pvlib**: convertire GHI in irradianza POA per kWp_effective accurato (serve h5py per Python 3.13t)
2. **Salvare PV3-PV8 nel DB**: estendere schema power_logs con pv3_i..pv8_i
3. **Filtrare sentinel alla sorgente**: in test_smartlogger.py, filtrare I > 25A prima del salvataggio
4. **PR trend rolling**: calcolo PR su finestra mobile 7/30 giorni per monitorare degradazione nel tempo
5. **Diagnostica stringhe**: alert automatico per stringhe con sensitivity calante vs baseline
6. **Version control**: inizializzare git, strutturare .gitignore, primo commit
