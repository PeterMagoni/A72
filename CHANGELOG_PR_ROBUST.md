# Changelog — PR Robusto (Sessione 8 Feb 2026)

## Obiettivo

Calcolare Performance Ratio validi confrontando le stringhe PV tra loro per dedurre
l'irradianza reale, cross-referenziando con i dati meteo Open-Meteo ma senza basare
il PR unicamente su di essi.

**Problema risolto**: i kWp nominali (8 kWp Inv_2, 36 kWp Inv_8) non corrispondono
alla capacita realmente connessa/attiva. Il PR standard calcolato con kWp nominale
dava valori assurdi (72.5% e 126.1%).

## Modifiche a `solar_performance.py`

### Nuova Sezione 11B — PR Robusto (5 metodi, ~500 righe)

Inserita dopo Sezione 11 (PR standard IEC 61724), prima di Sezione 12 (pvanalytics).

#### 1. `compute_dc_from_strings()`
- Calcola P_DC reale = sum(V_i * I_i) per ogni stringa PV da dati JSON
- **Filtro sentinel Modbus**: I > 25A o V > 1200V trattati come 0 (invalidi)
  - Scoperto che PV5_Current di Inverter_8 riporta 655.34A (valore sentinel, stringa disconnessa)
- Popola `self.dc_strings_df` con: timestamp, device, p_dc_strings, n_active_strings

#### 2. `compute_kwp_effective()`
- Regressione robusta P_DC_strings vs GHI (2 iterazioni, outlier 3-sigma)
- Deriva kWp_effettivo = slope della regressione (kW a STC)
- Calcola R-squared per qualita del fit
- Popola `self.kwp_effective` = {device: {kwp_eff_kw, r_squared, slope, intercept, ...}}

#### 3. `calibrate_string_irradiance()`
- Per ogni stringa attiva: sensitivity = I_string / GHI [A/(W/m2)]
- Outlier removal con IQR (Inter-Quartile Range)
- Filtra valori sentinel (I > 25A) prima della calibrazione
- Permette di stimare GHI da corrente stringa senza dati meteo
- Popola `self.string_irradiance_cal` = {device: {PVx: {sensitivity, CV%, ...}}}

#### 4. `cross_validate_inverters()`
- Confronta rapporto P_DC tra inverter vs rapporto kWp_effective atteso
- Soglia 10% per classificazione GOOD/CHECK
- Popola `self.cross_validation` = {pair: {ratio_mean, expected, error%, consistency}}

#### 5. `compute_pr_robust()`
- PR = P_AC / (GHI/1000 * kWp_eff * 1000)
- Aggregazione giornaliera con PR energy-weighted
- Cross-check opzionale GHI meteo vs GHI dedotto dalle stringhe
- Confronto automatico con PR standard (log delta in pp)
- Popola `self.pr_robust` DataFrame con: pr_robust, kwp_eff, device, ...

### Altre modifiche in `solar_performance.py`

- **`__init__`**: aggiunti 5 container risultati (dc_strings_df, kwp_effective, string_irradiance_cal, cross_validation, pr_robust)
- **`run_all()`**: 25 step -> 30 step, inseriti i 5 metodi PR robusto dopo PR standard
- **`print_summary()`**: sezioni PR robusto, kWp effettivo, calibrazione stringhe, cross-validazione
- **`export_csv()`**: colonne pr_robust_mean, pr_robust_ew, kwp_effective, cross_val nel KPI CSV
- **Export JSON**: nuovo file `reports/pr_robust.json` con tutti i dati dettagliati
- **Fix GHI lookup**: aggiunto "GHI_Irradiance" alla lista nomi colonna (3 occorrenze)

## Modifiche a `test_all_phases.py`

- **Test aggiornato**: "SolarPerformanceAnalyzer v3: tutti i metodi (30 step)" — verifica 5 metodi + 5 container
- **Test aggiornato**: "Pipeline v3 completa (30 step)" — pipeline con PR robusto
- **Nuovo test**: "PR robusto: metodi individuali (DC, kWp, calibrazione, cross-val)"
  - Testa ogni metodo singolarmente con assertion su struttura e range valori
- **Risultato**: 33 PASS, 0 FAIL, 0 SKIP (era 32 PASS)

## Risultati sui dati reali (1-8 Feb 2026, Bergamo)

### Inverter_2 (SUN2000-8KTL)
| Metrica | Valore |
|---------|--------|
| Stringhe attive | 2 / 8 (PV1, PV2) |
| kWp effettivo | 5.21 kW (nominale 8.0, ratio 65%) |
| PR standard (kWp nom.) | 72.5% |
| **PR robusto (kWp eff.)** | **95.9%** |
| Calibrazione PV1 | sens=0.00582 A/(W/m2), CV=29% |
| Calibrazione PV2 | sens=0.00549 A/(W/m2), CV=25% |

### Inverter_8 (SUN2000-36KTL)
| Metrica | Valore |
|---------|--------|
| Stringhe attive | 5 / 8 (PV1,3,4,6,7) — PV2,PV5,PV8 disconnesse |
| kWp effettivo | 58.98 kW* (nominale 36.0) |
| PR standard (kWp nom.) | 126.1% (INVALIDO!) |
| **PR robusto (kWp eff.)** | **69.9%** |
| PV5 anomalia | 655.34A (sentinel Modbus, filtrato) |

*kWp sovrastimato perche GHI e orizzontale, non POA (in inverno a 45N i pannelli a 30 gradi ricevono ~1.5x il GHI orizzontale)

### Cross-validazione
| Coppia | Ratio DC | Atteso (kWp) | Errore | Verdict |
|--------|----------|-------------|--------|---------|
| Inv_2 vs Inv_8 | 0.1224 | 0.0883 | 38.5% | CHECK |

## Bug scoperti e corretti

1. **PV5_Current = 655.34A**: valore sentinel Modbus per stringa disconnessa. Senza filtro gonfiava P_DC di Inverter_8 a 475 kW (reale ~18 kW). Fix: filtro I > 25A -> 0.
2. **Colonna GHI**: nei dati weather JSON il parametro si chiama "GHI_Irradiance", non "GHI". Aggiunto al lookup.
3. **power_dc nel DB molto basso**: il campo power_dc nel SQLite contiene valori errati (~0W). I metodi PR robusto usano correttamente P_DC calcolato dalle stringhe (V*I) anziche il registro Modbus.

## Modifiche al server MCP (`unified_server.py`)

Il server MCP e stato riscritto da v3 a v4.0 (~1640 righe) con:
- Multi-workspace: pi_corna (primario) + FV_TOTAL_PROJECT
- Encoding robusto: UTF-8 -> latin1 -> cp1252 fallback
- Nuovi tool: query_sqlite, query_sqlite_schema, edit_file, file_info
- Auto-detect venv per progetto
- CMD force UTF-8 (chcp 65001)
- Subprocess binary decode con fallback
- Graceful degradation per psycopg2/duckdb

## Sviluppi futuri suggeriti

1. **POA invece di GHI**: usare pvlib per convertire GHI in irradianza sul piano dei pannelli (richiede wheel h5py per Python 3.13t)
2. **Salvataggio PV3-PV8 nel DB**: attualmente il SQLite salva solo pv1_i e pv2_i, le stringhe 3-8 vanno perse
3. **Sentinel Modbus nel polling**: filtrare 655.34A direttamente in test_smartlogger.py alla sorgente
4. **Migliorare R-squared**: filtrare condizioni nuvolose (GHI variabile) per regressione piu pulita
5. **PR trend temporale**: calcolo PR rolling 7/30 giorni per monitorare degradazione
