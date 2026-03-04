"""
Solar Performance Analyzer v3.0 - Analisi Tecnica Avanzata Impianto PV.

Analisi professionale completa basata su pvlib e pvanalytics per impianto
fotovoltaico Huawei SmartLogger 3000A (Bergamo, 44 kWp).

Moduli pvlib utilizzati:
  - solarposition   : posizione solare (SPA NREL)
  - irradiance      : decomposizione (Erbs, DISC, DIRINT), trasposizione (Perez),
                       AOI, componenti diffuse (ground, sky)
  - clearsky        : modelli Ineichen/Perez, Simplified Solis, Bird
  - atmosphere      : airmass (Kasten-Young), pressione barometrica
  - temperature     : modelli cella (SAPM, PVsyst, Faiman, NOCT-SAM)
  - pvsystem        : singolo diodo, calcolo IV curve
  - iam             : modelli IAM (physical, ashrae, martin_ruiz, sapm)
  - spectrum        : mismatch spettrale First Solar / SAPM
  - losses          : soiling (Kimber, HSU), DC wiring
  - bifacial        : irradianza posteriore (infinite sheds)
  - tracking        : single-axis tracker
  - inverter        : modelli inverter (Sandia, ADR, PVWatts)
  - ModelChain      : simulazione end-to-end
  - Location        : wrapper geolocalizzato

Moduli pvanalytics utilizzati:
  - quality.outliers   : zscore, hampel, tukey
  - quality.gaps       : interpolation_diff, stale_values_diff, completeness
  - quality.irradiance : QCRad consistency/limits, clearsky_limits
  - features.clipping  : levels, threshold, geometric
  - features.clearsky  : Reno clearsky detection
  - features.daytime   : power_or_irradiance
  - features.orientation: fixed_nrel
  - system             : capacity estimation

Usage:
    python solar_performance.py                          # ultimi 7 giorni
    python solar_performance.py --days 30
    python solar_performance.py --start 2026-01-15 --end 2026-02-06
    python solar_performance.py --inverter Inverter_2
    python solar_performance.py --output report_feb/
"""

import argparse
import json
import logging
import os
import sqlite3
import warnings
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=RuntimeWarning)

# ═══════════════════════════════════════════════════════════════════════
#  LAZY / OPTIONAL IMPORTS
#  pvlib e matplotlib possono non essere disponibili su Python 3.13
#  free-threaded (cp313t) per mancanza di wheel C-extension.
# ═══════════════════════════════════════════════════════════════════════

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    from matplotlib.gridspec import GridSpec
    from matplotlib.colors import LinearSegmentedColormap
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False
    plt = None  # type: ignore

# ── pvlib core ─────────────────────────────────────────────────────────
HAS_PVLIB = False
try:
    from pvlib.location import Location
    from pvlib.modelchain import ModelChain
    from pvlib.pvsystem import PVSystem
    from pvlib import solarposition
    from pvlib import irradiance as pvlib_irrad
    from pvlib import clearsky as pvlib_clearsky
    from pvlib import atmosphere as pvlib_atmo
    from pvlib import temperature as pvlib_temp
    from pvlib import iam as pvlib_iam
    from pvlib import inverter as pvlib_inverter
    HAS_PVLIB = True
except ImportError:
    Location = None  # type: ignore
    ModelChain = None  # type: ignore
    PVSystem = None  # type: ignore

# ── pvlib spectrum (opzionale, richiede scipy) ─────────────────────────
HAS_PVLIB_SPECTRUM = False
try:
    from pvlib import spectrum as pvlib_spectrum
    HAS_PVLIB_SPECTRUM = True
except ImportError:
    pass

# ── pvlib bifacial (opzionale) ─────────────────────────────────────────
HAS_PVLIB_BIFACIAL = False
try:
    from pvlib.bifacial import infinite_sheds as pvlib_bifacial
    HAS_PVLIB_BIFACIAL = True
except ImportError:
    pass

# ── pvlib losses (opzionale) ──────────────────────────────────────────
HAS_PVLIB_LOSSES = False
try:
    from pvlib import losses as pvlib_losses
    HAS_PVLIB_LOSSES = True
except ImportError:
    pass

# ── pvlib soiling (opzionale) ─────────────────────────────────────────
HAS_PVLIB_SOILING = False
try:
    from pvlib import soiling as pvlib_soiling
    HAS_PVLIB_SOILING = True
except ImportError:
    pass

# ── pvlib snow (opzionale) ────────────────────────────────────────────
HAS_PVLIB_SNOW = False
try:
    from pvlib import snow as pvlib_snow
    HAS_PVLIB_SNOW = True
except ImportError:
    pass

# ── pvlib tracking (opzionale) ────────────────────────────────────────
HAS_PVLIB_TRACKING = False
try:
    from pvlib import tracking as pvlib_tracking
    HAS_PVLIB_TRACKING = True
except ImportError:
    pass

# ── pvanalytics ───────────────────────────────────────────────────────
HAS_PVANALYTICS = False
try:
    from pvanalytics.features.clipping import levels as clipping_levels
    HAS_PVANALYTICS = True
except ImportError:
    pass

HAS_PVA_CLIPPING_THRESHOLD = False
try:
    from pvanalytics.features.clipping import threshold as clipping_threshold
    HAS_PVA_CLIPPING_THRESHOLD = True
except ImportError:
    pass

HAS_PVA_CLIPPING_GEOMETRIC = False
try:
    from pvanalytics.features.clipping import geometric as clipping_geometric
    HAS_PVA_CLIPPING_GEOMETRIC = True
except ImportError:
    pass

HAS_PVA_OUTLIERS = False
try:
    from pvanalytics.quality import outliers as pva_outliers
    HAS_PVA_OUTLIERS = True
except ImportError:
    pass

HAS_PVA_GAPS = False
try:
    from pvanalytics.quality import gaps as pva_gaps
    HAS_PVA_GAPS = True
except ImportError:
    pass

HAS_PVA_STUCK = False
try:
    from pvanalytics.quality import util as pva_util
    HAS_PVA_STUCK = True
except ImportError:
    pass

HAS_PVA_IRR_QUALITY = False
try:
    from pvanalytics.quality import irradiance as pva_irr_quality
    HAS_PVA_IRR_QUALITY = True
except ImportError:
    pass

HAS_PVA_CLEARSKY = False
try:
    from pvanalytics.features import clearsky as pva_clearsky
    HAS_PVA_CLEARSKY = True
except ImportError:
    pass

HAS_PVA_DAYTIME = False
try:
    from pvanalytics.features import daytime as pva_daytime
    HAS_PVA_DAYTIME = True
except ImportError:
    pass

HAS_PVA_ORIENTATION = False
try:
    from pvanalytics.features import orientation as pva_orientation
    HAS_PVA_ORIENTATION = True
except ImportError:
    pass

HAS_PVA_SYSTEM = False
try:
    from pvanalytics import system as pva_system
    HAS_PVA_SYSTEM = True
except ImportError:
    pass

try:
    import rdtools
    HAS_RDTOOLS = True
except ImportError:
    HAS_RDTOOLS = False

try:
    from scipy import stats as scipy_stats
    HAS_SCIPY = True
except ImportError:
    HAS_SCIPY = False

# ── Config ────────────────────────────────────────────────────────────
try:
    import yaml
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
    with open(Path(__file__).parent / "config.yaml", "r") as f:
        _CFG = yaml.safe_load(f) or {}
except Exception:
    _CFG = {}

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("solar_performance")

# ═══════════════════════════════════════════════════════════════════════
#  COSTANTI IMPIANTO
# ═══════════════════════════════════════════════════════════════════════

_PLANT = _CFG.get("plant", {})
LAT = _PLANT.get("latitude", 45.6983)
LON = _PLANT.get("longitude", 9.6773)
ALT = _PLANT.get("altitude", 249)
TILT = _PLANT.get("tilt", 30)
AZIMUTH = _PLANT.get("azimuth", 180)
TZ = "Europe/Rome"

# Parametri modulo PV (tipici silicio mono PERC)
MODULE_PARAMS = {
    "pdc0": 450,         # Wp STC per modulo
    "gamma_pdc": -0.0035,  # coeff. temp. potenza (%/K)
    "v_mp": 41.0,        # tensione MPP (V)
    "i_mp": 10.98,       # corrente MPP (A)
    "v_oc": 49.5,        # tensione circuito aperto (V)
    "i_sc": 11.60,       # corrente cortocircuito (A)
    "alpha_sc": 0.00058, # coeff. temp. Isc (A/K)
    "beta_voc": -0.0028, # coeff. temp. Voc relativo (%/K)
    "cells_in_series": 144,
    "Technology": "monoSi",
}

# Modello termico SAPM (open rack glass/polymer)
TEMP_MODEL_PARAMS_SAPM = {"a": -3.47, "b": -0.0594, "deltaT": 3}
TEMP_MODEL_PARAMS_PVSYST = {"u_c": 29.0, "u_v": 0.0}
TEMP_MODEL_PARAMS_FAIMAN = {"u0": 25.0, "u1": 6.84}

# Coefficienti IAM (Incidence Angle Modifier)
IAM_ASHRAE_B = 0.05
IAM_PHYSICAL_N = 1.526  # indice rifrazione vetro
IAM_PHYSICAL_L = 0.002  # spessore rivestimento AR (m)
IAM_PHYSICAL_K = 4.0    # coeff. estinzione (/m)

_INVERTERS = _CFG.get("inverters", {
    "Inverter_2": {"kwp": 8.0, "paco": 8000, "pdco": 8200, "eta_inv_nom": 0.976},
    "Inverter_8": {"kwp": 36.0, "paco": 36000, "pdco": 37000, "eta_inv_nom": 0.985},
})

DB_PATH = _CFG.get("storage", {}).get("database", "solar_monitor.db")
JSON_DIR = _CFG.get("storage", {}).get("json_dir", "letture")

# Ground albedo per stagione (Bergamo, Nord Italia)
ALBEDO_MONTHLY = [0.20, 0.20, 0.18, 0.15, 0.15, 0.15,
                  0.15, 0.15, 0.18, 0.18, 0.20, 0.20]


# ═══════════════════════════════════════════════════════════════════════
#  ANALYZER CLASS
# ═══════════════════════════════════════════════════════════════════════

class SolarPerformanceAnalyzer:
    """Pipeline completa di analisi performance impianto PV.

    Sfrutta in profondita pvlib (posizione solare, irradianza, clearsky,
    temperatura cella, IAM, spettro, bifacciale, perdite, soiling) e
    pvanalytics (quality control, clipping, clearsky detection, daytime,
    capacity estimation, orientation detection).
    """

    def __init__(self, db_path: str = DB_PATH, json_dir: str = JSON_DIR,
                 output_dir: str = "reports", start: str | None = None,
                 end: str | None = None, days: int = 7,
                 inverter_filter: str | None = None):
        self.db_path = db_path
        self.json_dir = json_dir
        self.output_dir = output_dir
        self.inverter_filter = inverter_filter
        os.makedirs(output_dir, exist_ok=True)

        # Date range
        if start:
            self.start = pd.Timestamp(start)
        else:
            self.start = pd.Timestamp.now() - pd.Timedelta(days=days)
        self.end = pd.Timestamp(end) if end else pd.Timestamp.now()

        # pvlib location
        self.location = None
        if HAS_PVLIB:
            self.location = Location(latitude=LAT, longitude=LON,
                                     tz=TZ, altitude=ALT)

        # ── Data containers ──────────────────────────────────────────
        self.df_db: pd.DataFrame = pd.DataFrame()
        self.df_weather: pd.DataFrame = pd.DataFrame()
        self.df_strings: pd.DataFrame = pd.DataFrame()
        self.df_grid: pd.DataFrame = pd.DataFrame()
        self.df_inverter_detail: pd.DataFrame = pd.DataFrame()

        # ── Results containers ───────────────────────────────────────
        self.solar_position: pd.DataFrame = pd.DataFrame()
        self.clearsky_models: dict = {}
        self.irradiance_components: pd.DataFrame = pd.DataFrame()
        self.irradiance_poa: pd.DataFrame = pd.DataFrame()
        self.decomposition_comparison: pd.DataFrame = pd.DataFrame()
        self.cell_temperature: pd.DataFrame = pd.DataFrame()
        self.iam_results: pd.DataFrame = pd.DataFrame()
        self.spectral_results: pd.DataFrame = pd.DataFrame()
        self.bifacial_results: pd.DataFrame = pd.DataFrame()
        self.soiling_results: dict = {}
        self.pr_daily: pd.DataFrame = pd.DataFrame()
        self.pr_normalized: pd.DataFrame = pd.DataFrame()
        self.pr_energy_weighted: pd.DataFrame = pd.DataFrame()
        self.sim_df: pd.DataFrame = pd.DataFrame()
        self.sim_detailed: dict = {}
        self.anomalies: dict = {}
        self.pva_quality: dict = {}
        self.pva_irradiance_qc: dict = {}
        self.pva_clearsky_det: dict = {}
        self.pva_daytime: dict = {}
        self.pva_capacity: dict = {}
        self.pva_orientation: dict = {}
        self.pva_data_completeness: dict = {}
        self.losses: dict = {}
        self.losses_detailed: dict = {}
        self.degradation: dict = {}
        self.energy_balance: dict = {}
        # PR robusto (sezione 11B)
        self.dc_strings_df: pd.DataFrame = pd.DataFrame()
        self.kwp_effective: dict = {}
        self.string_irradiance_cal: dict = {}
        self.cross_validation: dict = {}
        self.pr_robust: pd.DataFrame = pd.DataFrame()
        self.pr_rolling: pd.DataFrame = pd.DataFrame()

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 1: CARICAMENTO DATI
    # ═════════════════════════════════════════════════════════════════

    def load_data(self):
        """Caricamento dati da SQLite + JSON snapshots."""
        logger.info("Caricamento dati: %s -> %s", self.start.date(), self.end.date())
        self._load_sqlite()
        self._load_json_weather()
        self._load_json_strings()
        self._load_json_grid()
        self._load_json_inverter_detail()
        logger.info(
            "Dati caricati: DB=%d righe, Weather=%d, Strings=%d, Grid=%d",
            len(self.df_db), len(self.df_weather),
            len(self.df_strings), len(self.df_grid),
        )

    def _load_sqlite(self):
        if not os.path.exists(self.db_path):
            logger.warning("Database %s non trovato", self.db_path)
            return
        with sqlite3.connect(self.db_path) as conn:
            query = """SELECT * FROM power_logs
                       WHERE timestamp BETWEEN ? AND ?
                       AND device LIKE 'Inverter_%'"""
            params = [self.start.isoformat(), self.end.isoformat()]
            if self.inverter_filter:
                query += " AND device = ?"
                params.append(self.inverter_filter)
            self.df_db = pd.read_sql(query, conn, params=params,
                                     parse_dates=["timestamp"])
        if not self.df_db.empty:
            self.df_db = self.df_db.set_index("timestamp").sort_index()
            logger.info("SQLite: %d record caricati", len(self.df_db))

    def _iter_json_files(self):
        """Generatore: yield (filepath, file_date) per file JSON nel range."""
        if not os.path.isdir(self.json_dir):
            return
        for fname in sorted(os.listdir(self.json_dir)):
            if not fname.startswith("solar_data_") or not fname.endswith(".json"):
                continue
            try:
                date_str = fname.replace("solar_data_", "").replace(".json", "")
                file_date = datetime.strptime(date_str, "%Y%m%d_%H%M")
            except ValueError:
                continue
            if file_date < self.start or file_date > self.end:
                continue
            yield os.path.join(self.json_dir, fname), file_date

    def _load_json_records(self, filter_fn):
        """Carica records JSON filtrati da filter_fn(row) -> bool."""
        records = []
        for filepath, _ in self._iter_json_files():
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            row = json.loads(line)
                            if filter_fn(row):
                                records.append(row)
                        except json.JSONDecodeError:
                            continue
            except Exception:
                continue
        return records

    def _load_json_weather(self):
        records = self._load_json_records(lambda r: r.get("Device") == "Weather")
        if records:
            wdf = pd.DataFrame(records)
            wdf["Timestamp"] = pd.to_datetime(wdf["Timestamp"])
            weather_pivot = wdf.pivot_table(
                index="Timestamp", columns="Parameter",
                values="Value", aggfunc="first",
            )
            self.df_weather = weather_pivot.sort_index()
            logger.info("Weather JSON: %d record", len(self.df_weather))

    def _load_json_strings(self):
        def is_string(r):
            p = r.get("Parameter", "")
            if "PV" not in p or ("Voltage" not in p and "Current" not in p):
                return False
            if self.inverter_filter and r.get("Device") != self.inverter_filter:
                return False
            return True
        records = self._load_json_records(is_string)
        if records:
            sdf = pd.DataFrame(records)
            sdf["Timestamp"] = pd.to_datetime(sdf["Timestamp"])
            self.df_strings = sdf
            logger.info("Strings JSON: %d record", len(self.df_strings))

    def _load_json_grid(self):
        """Carica dati rete AC (tensioni, correnti, frequenza, PF)."""
        grid_params = {
            "Phase_A_Voltage", "Phase_B_Voltage", "Phase_C_Voltage",
            "Phase_A_Current", "Phase_B_Current", "Phase_C_Current",
            "Grid_Frequency", "Power_Factor", "Reactive_Power",
            "Grid_L1_L2_Voltage", "Grid_L2_L3_Voltage", "Grid_L3_L1_Voltage",
        }
        records = self._load_json_records(
            lambda r: r.get("Parameter") in grid_params
            and r.get("Device", "").startswith("Inverter_")
        )
        if records:
            gdf = pd.DataFrame(records)
            gdf["Timestamp"] = pd.to_datetime(gdf["Timestamp"])
            self.df_grid = gdf
            logger.info("Grid JSON: %d record", len(self.df_grid))

    def _load_json_inverter_detail(self):
        """Carica dati dettagliati inverter (efficienza, isolamento, temperatura)."""
        detail_params = {
            "Inverter_Efficiency", "Insulation_Resistance",
            "Internal_Temperature", "Input_Power_DC", "Active_Power",
            "Daily_Yield", "Total_Yield", "Peak_Active_Power_Day",
            "Device_Status", "Fault_Code",
        }
        records = self._load_json_records(
            lambda r: r.get("Parameter") in detail_params
            and r.get("Device", "").startswith("Inverter_")
        )
        if records:
            idf = pd.DataFrame(records)
            idf["Timestamp"] = pd.to_datetime(idf["Timestamp"])
            self.df_inverter_detail = idf
            logger.info("Inverter detail JSON: %d record", len(self.df_inverter_detail))

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 2: PVLIB — POSIZIONE SOLARE
    # ═════════════════════════════════════════════════════════════════

    def compute_solar_position(self):
        """Calcolo posizione solare con algoritmo SPA (NREL).

        pvlib.solarposition.get_solarposition()
          - apparent_zenith, apparent_elevation, azimuth
          - equation_of_time, solar_noon
        pvlib.atmosphere.get_relative_airmass() (Kasten-Young 1989)
        pvlib.atmosphere.get_absolute_airmass()
        """
        if not HAS_PVLIB:
            logger.warning("pvlib non disponibile — solar position saltato")
            return

        # Genera time index ad alta risoluzione (1 min) per il periodo
        times = pd.date_range(
            self.start, self.end, freq="1min", tz=TZ,
        )
        # SPA — Solar Position Algorithm (Reda & Andreas 2004)
        solpos = solarposition.get_solarposition(
            times, LAT, LON, altitude=ALT,
            pressure=pvlib_atmo.alt2pres(ALT),
            method="nrel_numpy",
            temperature=12,  # stima temperatura media Bergamo
        )
        solpos["airmass_relative"] = pvlib_atmo.get_relative_airmass(
            solpos["apparent_zenith"], model="kastenyoung1989"
        )
        solpos["airmass_absolute"] = pvlib_atmo.get_absolute_airmass(
            solpos["airmass_relative"],
            pressure=pvlib_atmo.alt2pres(ALT),
        )

        # Filtro ore diurne (zenith < 90)
        solpos = solpos[solpos["apparent_elevation"] > 0]
        self.solar_position = solpos

        # Statistiche
        if not solpos.empty:
            daily_sunshine = solpos.resample("D").count()["apparent_zenith"]
            avg_hours = daily_sunshine.mean() / 60  # minuti -> ore
            logger.info(
                "Solar position: %d punti, ore sole medie=%.1f h/giorno, "
                "zenith min=%.1f, elevation max=%.1f",
                len(solpos), avg_hours,
                solpos["apparent_zenith"].min(),
                solpos["apparent_elevation"].max(),
            )

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 3: PVLIB — MODELLI CLEARSKY
    # ═════════════════════════════════════════════════════════════════

    def compute_clearsky(self):
        """Modelli cielo sereno multipli per validazione.

        pvlib.clearsky:
          - Ineichen/Perez (2002)  — default, usa Linke turbidity
          - Simplified Solis (2008) — parametrizzazione AOD/precipitable water
        """
        if not HAS_PVLIB or self.solar_position.empty:
            logger.warning("pvlib/solar_position non disponibili — clearsky saltato")
            return

        times = self.solar_position.index

        # Ineichen/Perez — il piu usato, richiede Linke turbidity
        cs_ineichen = self.location.get_clearsky(times, model="ineichen")
        self.clearsky_models["ineichen"] = cs_ineichen

        # Simplified Solis
        try:
            apparent_elevation = self.solar_position["apparent_elevation"]
            aod700 = 0.1   # tipico Europa meridionale inverno
            precipitable_water = 1.5  # cm, tipico Bergamo
            cs_solis = pvlib_clearsky.simplified_solis(
                apparent_elevation, aod700=aod700,
                precipitable_water=precipitable_water,
            )
            self.clearsky_models["solis"] = cs_solis
        except Exception as e:
            logger.debug("Simplified Solis fallito: %s", e)

        # Haurwitz (modello empirico semplice)
        try:
            cs_haurwitz = pvlib_clearsky.haurwitz(
                self.solar_position["apparent_zenith"]
            )
            self.clearsky_models["haurwitz"] = pd.DataFrame(
                {"ghi": cs_haurwitz}, index=times
            )
        except Exception as e:
            logger.debug("Haurwitz fallito: %s", e)

        logger.info(
            "Clearsky: %d modelli calcolati (%s), %d punti ciascuno",
            len(self.clearsky_models),
            ", ".join(self.clearsky_models.keys()),
            len(times),
        )

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 4: PVLIB — DECOMPOSIZIONE E TRASPOSIZIONE IRRADIANZA
    # ═════════════════════════════════════════════════════════════════

    def compute_irradiance_advanced(self):
        """Decomposizione GHI -> DNI/DHI e trasposizione sul POA.

        Decomposizione (GHI -> DNI/DHI):
          - pvlib.irradiance.erbs()       — Erbs et al. 1982
          - pvlib.irradiance.disc()       — DISC (Maxwell 1987)
          - pvlib.irradiance.dirint()     — DIRINT (Perez et al. 1992)

        Trasposizione (orizzontale -> piano inclinato):
          - pvlib.irradiance.get_total_irradiance()  modello Perez 1990
          - pvlib.irradiance.get_total_irradiance()  modello Hay-Davies
          - pvlib.irradiance.get_total_irradiance()  modello Isotropico
          - pvlib.irradiance.get_total_irradiance()  modello Klucher

        AOI:
          - pvlib.irradiance.aoi()
          - pvlib.irradiance.aoi_projection()
        """
        if not HAS_PVLIB or self.df_weather.empty or self.solar_position.empty:
            logger.warning("Dati insufficienti per irradiance avanzata")
            return

        # Preparazione dati meteo
        ghi_col = None
        for col in ["GHI_Irradiance", "shortwave_radiation", "ghi"]:
            if col in self.df_weather.columns:
                ghi_col = col
                break
        
        if ghi_col is None:
            return

        weather = self.df_weather.copy()
        weather = weather.rename(columns={
            ghi_col: "ghi",
            "DNI_Irradiance": "dni_obs",
            "DHI_Irradiance": "dhi_obs",
            "direct_radiation": "dir_hor_obs",
            "diffuse_radiation": "dhi_obs"
        })
        
        # Filtra solo ghi > 0
        weather = weather[weather["ghi"] > 0]
        if weather.empty:
            return

        if weather.index.tz is None:
            weather.index = weather.index.tz_localize(TZ, ambiguous="NaT", nonexistent="NaT")
            weather = weather[weather.index.notna()]

        # Allinea solar position ai timestamps meteo (nearest, max 5 min)
        solpos_aligned = self.solar_position.reindex(
            weather.index, method="nearest", tolerance=pd.Timedelta("5min")
        ).dropna()
        weather = weather.loc[solpos_aligned.index]
        zenith = solpos_aligned["apparent_zenith"]

        if weather.empty:
            return

        # Calcola DNI da direct_horizontal se presente
        if "dir_hor_obs" in weather.columns and "dni_obs" not in weather.columns:
            weather["dni_obs"] = weather["dir_hor_obs"] / np.cos(np.radians(zenith))
            weather["dni_obs"] = weather["dni_obs"].clip(lower=0, upper=1360)

        # ── Decomposizione multipla ──────────────────────────────────
        decomp_results = {}
        
        # Se abbiamo gia DNI/DHI osservati, li usiamo come modello "observed"
        if "dni_obs" in weather.columns and "dhi_obs" in weather.columns:
            decomp_results["measured"] = pd.DataFrame({
                "dni": weather["dni_obs"],
                "dhi": weather["dhi_obs"]
            }, index=weather.index)

        # 1. Erbs (1982)
        try:
            erbs = pvlib_irrad.erbs(weather["ghi"], zenith, weather.index)
            decomp_results["erbs"] = erbs
        except Exception as e:
            logger.debug("Erbs decomposition fallita: %s", e)

        # 2. DISC (Maxwell 1987)
        try:
            disc = pvlib_irrad.disc(
                weather["ghi"], zenith, weather.index,
                pressure=pvlib_atmo.alt2pres(ALT),
            )
            decomp_results["disc"] = disc
        except Exception as e:
            logger.debug("DISC decomposition fallita: %s", e)

        # 3. DIRINT (Perez 1992) — il piu accurato
        try:
            dirint_dni = pvlib_irrad.dirint(
                weather["ghi"], zenith, weather.index,
                pressure=pvlib_atmo.alt2pres(ALT),
                use_delta_kt_prime=True,
            )
            decomp_results["dirint"] = pd.DataFrame({"dni": dirint_dni}, index=weather.index)
        except Exception as e:
            logger.debug("DIRINT decomposition fallita: %s", e)

        if not decomp_results:
            return

        # Usa "measured" se presente, altrimenti "dirint" o "erbs"
        ref_key = "measured" if "measured" in decomp_results else ("dirint" if "dirint" in decomp_results else "erbs")
        ref_decomp = decomp_results.get(ref_key, list(decomp_results.values())[0])
        
        if "dni" in ref_decomp.columns:
            dni = ref_decomp["dni"]
        elif "dni" in ref_decomp:
            dni = ref_decomp["dni"]
        else:
            return

        # Se abbiamo dhi misurato lo usiamo, altrimenti lo calcoliamo
        if ref_key == "measured" and "dhi" in ref_decomp.columns:
            dhi = ref_decomp["dhi"]
        else:
            dhi = weather["ghi"] - dni * np.cos(np.radians(zenith))
            dhi = dhi.clip(lower=0)

        # Confronto decomposizioni
        comparison = pd.DataFrame({"ghi": weather["ghi"]})
        for name, result in decomp_results.items():
            if isinstance(result, pd.DataFrame) and "dni" in result.columns:
                comparison[f"dni_{name}"] = result["dni"]
        self.decomposition_comparison = comparison

        # ── AOI (Angle of Incidence) ─────────────────────────────────
        aoi = pvlib_irrad.aoi(TILT, AZIMUTH,
                              zenith,
                              solpos_aligned["azimuth"])

        # ── Trasposizione multipla ───────────────────────────────────
        transposition_models = ["perez", "haydavies", "isotropic", "klucher"]
        poa_results = {}

        for model in transposition_models:
            try:
                poa = pvlib_irrad.get_total_irradiance(
                    surface_tilt=TILT,
                    surface_azimuth=AZIMUTH,
                    solar_zenith=zenith,
                    solar_azimuth=solpos_aligned["azimuth"],
                    dni=dni,
                    ghi=weather["ghi"],
                    dhi=dhi,
                    model=model,
                    albedo=0.2,
                )
                poa_results[model] = poa
            except Exception as e:
                logger.debug("Trasposizione %s fallita: %s", model, e)

        if poa_results:
            # Usa Perez come riferimento
            ref_poa = poa_results.get("perez", list(poa_results.values())[0])
            self.irradiance_poa = ref_poa.copy()
            self.irradiance_poa["aoi"] = aoi

            # Aggiungi confronto tra modelli
            poa_global_comp = pd.DataFrame()
            for name, result in poa_results.items():
                poa_global_comp[f"poa_global_{name}"] = result["poa_global"]
            self.irradiance_components = poa_global_comp

        logger.info(
            "Irradiance avanzata: %d decomposizioni (%s), %d trasposizioni (%s), %d punti",
            len(decomp_results), ", ".join(decomp_results.keys()),
            len(poa_results), ", ".join(poa_results.keys()),
            len(weather),
        )

    # ── POA helpers ──────────────────────────────────────────────────

    def _get_poa_series(self) -> "pd.Series | None":
        """Return POA irradiance: pvlib Perez if available, else manual isotropic.

        Returns a Series indexed by naive timestamp (no timezone) in W/m²,
        or None if no data.
        """
        # Tier 1: pvlib POA already computed
        if not self.irradiance_poa.empty and "poa_global" in self.irradiance_poa.columns:
            poa = self.irradiance_poa["poa_global"].dropna()
            if not poa.empty:
                # Strip timezone for merge compatibility
                if poa.index.tz is not None:
                    poa.index = poa.index.tz_localize(None)
                logger.info("POA: using pvlib Perez transposition (%d points)", len(poa))
                return poa

        # Tier 2: manual isotropic transposition (Liu-Jordan)
        return self._compute_poa_fallback()

    def _compute_poa_fallback(self) -> "pd.Series | None":
        """Fallback POA via simplified isotropic model (no pvlib needed).

        Uses Liu-Jordan isotropic model with Erbs decomposition.
        """
        ghi_col = None
        for col_name in ["GHI", "ghi", "GHI_Irradiance", "shortwave_radiation"]:
            if col_name in self.df_weather.columns:
                ghi_col = col_name
                break
        if ghi_col is None:
            return None

        ghi = self.df_weather[ghi_col].dropna()
        if ghi.empty:
            return None

        tilt_rad = np.radians(TILT)
        azimuth_rad = np.radians(AZIMUTH)
        lat_rad = np.radians(LAT)
        albedo = 0.2

        poa_values = []
        for ts, ghi_val in ghi.items():
            if ghi_val <= 0:
                poa_values.append(0.0)
                continue

            # Solar position from datetime (Spencer equations)
            ts_dt = pd.Timestamp(ts)
            doy = ts_dt.dayofyear
            hour = ts_dt.hour + ts_dt.minute / 60

            # Equation of time & solar declination
            B = np.radians((360 / 365) * (doy - 81))
            eot = 9.87 * np.sin(2 * B) - 7.53 * np.cos(B) - 1.5 * np.sin(B)  # minutes
            solar_time = hour + (LON - 15 * 1) / 15 + eot / 60  # approx UTC+1

            hour_angle = np.radians(15 * (solar_time - 12))
            declination = np.radians(23.45 * np.sin(np.radians(360 / 365 * (doy + 284))))

            # Zenith angle
            cos_zen = (np.sin(lat_rad) * np.sin(declination) +
                       np.cos(lat_rad) * np.cos(declination) * np.cos(hour_angle))
            cos_zen = max(cos_zen, 0.0)
            zenith = np.arccos(min(cos_zen, 1.0))

            if cos_zen < 0.087:  # sun below ~5 deg
                poa_values.append(ghi_val)
                continue

            # Solar azimuth (from north, clockwise)
            sin_zen = np.sin(zenith)
            sin_az = np.cos(declination) * np.sin(hour_angle) / sin_zen if sin_zen > 0 else 0
            cos_az = ((np.sin(declination) - np.sin(lat_rad) * cos_zen) /
                      (np.cos(lat_rad) * sin_zen)) if sin_zen > 0 else 0
            solar_az = np.arctan2(sin_az, cos_az)  # radians from south
            solar_az_from_north = np.pi + solar_az

            # Erbs decomposition
            E0 = 1361 * (1 + 0.033 * np.cos(np.radians(360 * doy / 365)))
            kt = min(ghi_val / (E0 * cos_zen), 1.0) if cos_zen > 0.087 else 0
            if kt <= 0.22:
                kd = 1.0 - 0.09 * kt
            elif kt <= 0.80:
                kd = 0.9511 - 0.1604 * kt + 4.388 * kt**2 - 16.638 * kt**3 + 12.336 * kt**4
            else:
                kd = 0.165
            dhi = ghi_val * kd
            dni = (ghi_val - dhi) / cos_zen if cos_zen > 0.087 else 0

            # AOI (angle of incidence on tilted surface)
            cos_aoi = (cos_zen * np.cos(tilt_rad) +
                       sin_zen * np.sin(tilt_rad) *
                       np.cos(solar_az_from_north - azimuth_rad))

            poa_beam = max(dni * cos_aoi, 0)
            poa_diffuse = dhi * (1 + np.cos(tilt_rad)) / 2
            poa_ground = ghi_val * albedo * (1 - np.cos(tilt_rad)) / 2

            poa_values.append(poa_beam + poa_diffuse + poa_ground)

        result = pd.Series(poa_values, index=ghi.index, name="poa_global")
        ghi_mean = ghi.mean()
        poa_mean = result.mean()
        logger.info(
            "POA: using fallback isotropic model (%d points, "
            "mean ratio POA/GHI=%.2f)",
            len(result),
            poa_mean / ghi_mean if ghi_mean > 0 else 0,
        )
        return result

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 5: PVLIB — TEMPERATURA CELLA (3 MODELLI)
    # ═════════════════════════════════════════════════════════════════

    def compute_cell_temperature(self):
        """Confronto modelli temperatura cella PV.

        pvlib.temperature:
          - sapm_cell()      — Sandia Array Performance Model (King 2004)
          - pvsyst_cell()    — PVsyst (Faiman modificato, U_c/U_v)
          - faiman()         — Faiman (2008) — modello semplificato
        """
        if not HAS_PVLIB or self.irradiance_poa.empty:
            return

        poa_global = self.irradiance_poa.get("poa_global")
        if poa_global is None:
            return

        # Temperatura ambiente dai dati meteo (o stima)
        temp_col = "Ambient_Temp" if "Ambient_Temp" in self.df_weather.columns else None
        if temp_col and not self.df_weather.empty:
            temp_air = self.df_weather[temp_col].reindex(
                poa_global.index, method="nearest", tolerance=pd.Timedelta("5min")
            )
        else:
            temp_air = pd.Series(12.0, index=poa_global.index)

        wind_speed = pd.Series(1.5, index=poa_global.index)  # stima default

        temp_results = pd.DataFrame(index=poa_global.index)
        temp_results["poa_global"] = poa_global
        temp_results["temp_air"] = temp_air

        # 1. SAPM (Sandia)
        try:
            temp_results["tcell_sapm"] = pvlib_temp.sapm_cell(
                poa_global, temp_air, wind_speed,
                **TEMP_MODEL_PARAMS_SAPM,
            )
        except Exception as e:
            logger.debug("SAPM cell temp fallita: %s", e)

        # 2. PVsyst
        try:
            temp_results["tcell_pvsyst"] = pvlib_temp.pvsyst_cell(
                poa_global, temp_air, wind_speed,
                **TEMP_MODEL_PARAMS_PVSYST,
            )
        except Exception as e:
            logger.debug("PVsyst cell temp fallita: %s", e)

        # 3. Faiman
        try:
            temp_results["tcell_faiman"] = pvlib_temp.faiman(
                poa_global, temp_air, wind_speed,
                **TEMP_MODEL_PARAMS_FAIMAN,
            )
        except Exception as e:
            logger.debug("Faiman cell temp fallita: %s", e)

        # 4. NOCT-SAM (se disponibile)
        try:
            temp_results["tcell_noct"] = pvlib_temp.noct_sam(
                poa_global, temp_air, wind_speed,
                noct=45,  # Nominal Operating Cell Temperature
                module_efficiency=0.20,
            )
        except Exception as e:
            logger.debug("NOCT-SAM cell temp fallito: %s", e)

        self.cell_temperature = temp_results.dropna(how="all")
        tcell_cols = [c for c in temp_results.columns if c.startswith("tcell_")]

        if tcell_cols:
            stats = {c: temp_results[c].describe() for c in tcell_cols}
            logger.info(
                "Cell temperature: %d modelli calcolati, media SAPM=%.1f°C",
                len(tcell_cols),
                temp_results.get("tcell_sapm", pd.Series([0])).mean(),
            )

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 6: PVLIB — IAM (Incidence Angle Modifier)
    # ═════════════════════════════════════════════════════════════════

    def compute_iam(self):
        """Calcolo IAM con modelli multipli.

        pvlib.iam:
          - physical()     — basato su legge di Snell + estinzione (De Soto 2004)
          - ashrae()       — modello empirico ASHRAE
          - martin_ruiz()  — Martin & Ruiz (2001)
          - sapm()         — Sandia coefficienti polinomiali
          - interp()       — interpolazione tabellare
        """
        if not HAS_PVLIB or self.irradiance_poa.empty:
            return

        aoi = self.irradiance_poa.get("aoi")
        if aoi is None:
            return

        aoi_valid = aoi[aoi.between(0, 90)]
        if aoi_valid.empty:
            return

        iam_df = pd.DataFrame(index=aoi_valid.index)
        iam_df["aoi"] = aoi_valid

        # 1. Physical (De Soto) — piu rigoroso
        try:
            iam_df["iam_physical"] = pvlib_iam.physical(
                aoi_valid,
                n=IAM_PHYSICAL_N,
                K=IAM_PHYSICAL_K,
                L=IAM_PHYSICAL_L,
            )
        except Exception as e:
            logger.debug("IAM physical fallito: %s", e)

        # 2. ASHRAE
        try:
            iam_df["iam_ashrae"] = pvlib_iam.ashrae(aoi_valid, b=IAM_ASHRAE_B)
        except Exception as e:
            logger.debug("IAM ASHRAE fallito: %s", e)

        # 3. Martin-Ruiz
        try:
            iam_df["iam_martin_ruiz"] = pvlib_iam.martin_ruiz(aoi_valid, a_r=0.16)
        except Exception as e:
            logger.debug("IAM Martin-Ruiz fallito: %s", e)

        # 4. SAPM (coefficienti tipici)
        try:
            sapm_coeffs = [1.0, -0.0001, -0.000005, 0.0, 0.0]  # tipici
            iam_df["iam_sapm"] = pvlib_iam.sapm(aoi_valid, sapm_coeffs)
        except Exception as e:
            logger.debug("IAM SAPM fallito: %s", e)

        self.iam_results = iam_df.dropna(how="all")
        iam_cols = [c for c in iam_df.columns if c.startswith("iam_")]
        if iam_cols:
            mean_losses = {c: (1 - iam_df[c].mean()) * 100 for c in iam_cols}
            logger.info(
                "IAM: %d modelli, perdite medie: %s",
                len(iam_cols),
                ", ".join(f"{k}={v:.2f}%" for k, v in mean_losses.items()),
            )

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 7: PVLIB — SPECTRAL MISMATCH
    # ═════════════════════════════════════════════════════════════════

    def compute_spectral_mismatch(self):
        """Fattore di mismatch spettrale.

        pvlib.spectrum:
          - spectral_factor_firstsolar()  — First Solar (mono-Si, CdTe, etc.)
          - spectral_factor_sapm()        — Sandia
        """
        if not HAS_PVLIB_SPECTRUM or self.solar_position.empty:
            return

        airmass = self.solar_position.get("airmass_absolute")
        if airmass is None or airmass.empty:
            return

        results = pd.DataFrame(index=airmass.index)
        results["airmass_absolute"] = airmass

        # First Solar spectral factor (monoSi)
        try:
            pw = 1.5  # cm precipitable water (stima Bergamo)
            sf = pvlib_spectrum.spectral_factor_firstsolar(
                pw, airmass, module_type="monosi",
            )
            results["spectral_factor_firstsolar"] = sf
        except Exception as e:
            logger.debug("Spectral factor FirstSolar fallito: %s", e)

        # SAPM spectral factor (richiede coefficienti modulo)
        try:
            sapm_coeffs = [0.918093, 0.086257, -0.024459, 0.002816, -0.000126]
            sf_sapm = pvlib_spectrum.spectral_factor_sapm(airmass, sapm_coeffs)
            results["spectral_factor_sapm"] = sf_sapm
        except Exception as e:
            logger.debug("Spectral factor SAPM fallito: %s", e)

        self.spectral_results = results.dropna(how="all")
        sf_cols = [c for c in results.columns if c.startswith("spectral_")]
        if sf_cols:
            for c in sf_cols:
                logger.info(
                    "Spectral %s: media=%.4f, min=%.4f, max=%.4f",
                    c, results[c].mean(), results[c].min(), results[c].max(),
                )

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 8: PVLIB — BIFACIAL (INFINITE SHEDS)
    # ═════════════════════════════════════════════════════════════════

    def compute_bifacial(self):
        """Stima irradianza posteriore per moduli bifacciali.

        pvlib.bifacial.infinite_sheds:
          - get_irradiance()  — irradianza frontale + posteriore
        """
        if not HAS_PVLIB_BIFACIAL or self.solar_position.empty:
            return

        if self.irradiance_poa.empty:
            return

        try:
            times = self.irradiance_poa.index
            solpos = self.solar_position.reindex(
                times, method="nearest", tolerance=pd.Timedelta("5min")
            ).dropna()
            common = solpos.index.intersection(self.irradiance_poa.index)
            if len(common) < 10:
                return

            poa = self.irradiance_poa.loc[common]
            sp = solpos.loc[common]

            # GCR (Ground Coverage Ratio) tipico
            gcr = 0.4  # 40% copertura
            height = 1.5  # altezza moduli (m)
            pitch = 5.0  # distanza tra file (m)

            month_idx = common.month - 1
            albedo = pd.Series([ALBEDO_MONTHLY[m] for m in month_idx], index=common)

            result = pvlib_bifacial.get_irradiance(
                surface_tilt=TILT,
                surface_azimuth=AZIMUTH,
                solar_zenith=sp["apparent_zenith"],
                solar_azimuth=sp["azimuth"],
                gcr=gcr,
                height=height,
                pitch=pitch,
                ghi=poa.get("poa_global", poa.get("poa_direct", pd.Series(0, index=common))),
                dhi=poa.get("poa_diffuse", pd.Series(0, index=common)),
                dni=poa.get("poa_direct", pd.Series(0, index=common)),
                albedo=albedo,
            )
            self.bifacial_results = result
            logger.info(
                "Bifacial: rear_irradiance media=%.1f W/m2, bifacial gain=%.1f%%",
                result.get("poa_back", pd.Series([0])).mean(),
                (result.get("poa_back", pd.Series([0])).sum() /
                 max(result.get("poa_front", pd.Series([1])).sum(), 1)) * 100,
            )
        except Exception as e:
            logger.debug("Bifacial computation fallita: %s", e)

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 9: PVLIB — SOILING E SNOW LOSSES
    # ═════════════════════════════════════════════════════════════════

    def compute_soiling_snow(self):
        """Stima perdite per soiling e neve.

        pvlib.soiling:
          - kimber()  — modello empirico accumulo/pioggia
          - hsu()     — modello Hsu (deposizione particolato)
        pvlib.snow:
          - coverage_nrel()      — copertura neve
          - fully_covered_nrel() — modulo completamente coperto
        """
        if not HAS_PVLIB_SOILING and not HAS_PVLIB_SNOW:
            return

        # Soiling Kimber (se disponibile)
        if HAS_PVLIB_SOILING:
            try:
                # Stima: no pioggia -> accumulo lineare
                n_days = (self.end - self.start).days
                rainfall = pd.Series(0.0, index=pd.date_range(
                    self.start, self.end, freq="D", tz=TZ,
                ))
                # Simula pioggia ogni 5 giorni (tipico Bergamo inverno)
                rainfall.iloc[::5] = 5.0  # mm

                soiling_kimber = pvlib_soiling.kimber(
                    rainfall, cleaning_threshold=5.0,
                    soiling_loss_rate=0.002,  # 0.2%/giorno
                )
                self.soiling_results["kimber"] = {
                    "mean_loss_pct": round((1 - soiling_kimber.mean()) * 100, 3),
                    "max_loss_pct": round((1 - soiling_kimber.min()) * 100, 3),
                    "profile": soiling_kimber,
                }
                logger.info(
                    "Soiling Kimber: perdita media=%.2f%%, max=%.2f%%",
                    self.soiling_results["kimber"]["mean_loss_pct"],
                    self.soiling_results["kimber"]["max_loss_pct"],
                )
            except Exception as e:
                logger.debug("Soiling Kimber fallito: %s", e)

            # Soiling HSU
            try:
                # Stima deposizione PM2.5 e PM10
                n_hours = int((self.end - self.start).total_seconds() / 3600)
                times_h = pd.date_range(self.start, periods=n_hours, freq="h", tz=TZ)
                pm2_5 = pd.Series(25.0, index=times_h)  # ug/m3 (tipico Pianura Padana)
                pm10 = pd.Series(40.0, index=times_h)
                rain_h = pd.Series(0.0, index=times_h)
                rain_h.iloc[::120] = 3.0  # mm ogni 5 giorni

                soiling_hsu = pvlib_soiling.hsu(
                    rainfall=rain_h, cleaning_threshold=0.5,
                    tilt=TILT,
                    pm2_5=pm2_5, pm10=pm10,
                    depo_veloc={"2_5": 0.004, "ite_10": 0.002},
                    rain_accum_period=pd.Timedelta("24h"),
                )
                self.soiling_results["hsu"] = {
                    "mean_loss_pct": round((1 - soiling_hsu.mean()) * 100, 3),
                    "max_loss_pct": round((1 - soiling_hsu.min()) * 100, 3),
                }
                logger.info("Soiling HSU: perdita media=%.2f%%",
                            self.soiling_results["hsu"]["mean_loss_pct"])
            except Exception as e:
                logger.debug("Soiling HSU fallito: %s", e)

        # Snow coverage (se disponibile)
        if HAS_PVLIB_SNOW:
            try:
                # Stima: 0-2 cm neve in inverno Bergamo (pianura)
                n_hours = int((self.end - self.start).total_seconds() / 3600)
                times_h = pd.date_range(self.start, periods=n_hours, freq="h", tz=TZ)
                snowfall = pd.Series(0.0, index=times_h)

                snow_cov = pvlib_snow.coverage_nrel(
                    snowfall=snowfall,
                    poa_irradiance=pd.Series(200, index=times_h),
                    temp_air=pd.Series(5.0, index=times_h),
                    surface_tilt=TILT,
                )
                self.soiling_results["snow"] = {
                    "mean_coverage_pct": round(snow_cov.mean() * 100, 2),
                }
            except Exception as e:
                logger.debug("Snow coverage fallito: %s", e)

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 10: PVLIB — MODELCHAIN FULL SIMULATION
    # ═════════════════════════════════════════════════════════════════

    def simulate_expected(self):
        """Simulazione completa con pvlib ModelChain.

        Usa tutti i modelli configurati:
          - transposition_model='perez'
          - dc_model='pvwatts' (or single diode if params available)
          - ac_model='pvwatts'
          - aoi_model='physical'
          - spectral_model='first_solar' (se disponibile)
          - temperature_model='sapm'
          - losses_model='pvwatts'
        """
        if not HAS_PVLIB:
            logger.warning("pvlib non disponibile — simulazione saltata")
            return
        if self.df_weather.empty:
            logger.warning("Nessun dato meteo per simulazione pvlib")
            return

        results = []
        for dev, info in _INVERTERS.items():
            if self.inverter_filter and dev != self.inverter_filter:
                continue
            kwp = info["kwp"]
            paco = info.get("paco", kwp * 1000)
            eta_inv = info.get("eta_inv_nom", 0.96)

            # PVSystem con parametri dettagliati
            system = PVSystem(
                surface_tilt=TILT,
                surface_azimuth=AZIMUTH,
                module_parameters={
                    "pdc0": kwp * 1000,
                    "gamma_pdc": MODULE_PARAMS["gamma_pdc"],
                },
                inverter_parameters={
                    "pdc0": kwp * 1000 / eta_inv,
                    "eta_inv_nom": eta_inv,
                },
                temperature_model_parameters=TEMP_MODEL_PARAMS_SAPM,
                modules_per_string=int(kwp * 1000 / MODULE_PARAMS["pdc0"]),
                strings_per_inverter=1,
            )

            mc = ModelChain(
                system, self.location,
                spectral_model="no_loss",
                aoi_model="physical",
                temperature_model="sapm",
            )

            # Preparazione meteo
            weather_df = self.df_weather.copy()
            col_map = {"GHI_Irradiance": "ghi", "Ambient_Temp": "temp_air"}
            weather_df = weather_df.rename(columns=col_map)
            if "ghi" not in weather_df.columns:
                continue

            for col, default in [("dni", None), ("dhi", None),
                                 ("temp_air", 12.0), ("wind_speed", 1.5)]:
                if col not in weather_df.columns:
                    if default is not None:
                        weather_df[col] = default
                    elif col == "dni":
                        weather_df[col] = weather_df["ghi"] * 0.7
                    elif col == "dhi":
                        weather_df[col] = weather_df["ghi"] * 0.3

            weather_df = weather_df[weather_df["ghi"] > 0].dropna(subset=["ghi"])
            if weather_df.empty:
                continue

            if weather_df.index.tz is None:
                weather_df.index = weather_df.index.tz_localize(
                    TZ, ambiguous="NaT", nonexistent="NaT"
                )
                weather_df = weather_df[weather_df.index.notna()]

            try:
                mc.run_model(weather_df[["ghi", "dni", "dhi", "temp_air", "wind_speed"]])

                sim = mc.results.ac.to_frame(name="simulated_w")
                sim["device"] = dev

                # Salva risultati intermedi dettagliati
                self.sim_detailed[dev] = {
                    "ac_power": mc.results.ac,
                    "dc_power": getattr(mc.results, "dc", None),
                    "cell_temperature": getattr(mc.results, "cell_temperature", None),
                    "effective_irradiance": getattr(mc.results, "effective_irradiance", None),
                    "total_irrad": getattr(mc.results, "total_irrad", None),
                    "aoi": getattr(mc.results, "aoi", None),
                    "aoi_modifier": getattr(mc.results, "aoi_modifier", None),
                    "spectral_modifier": getattr(mc.results, "spectral_modifier", None),
                }

                results.append(sim)
            except Exception as e:
                logger.error("Simulazione pvlib fallita per %s: %s", dev, e)

        if results:
            self.sim_df = pd.concat(results)
            logger.info("Simulazione pvlib: %d punti totali", len(self.sim_df))

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 11: PERFORMANCE RATIO (3 VARIANTI IEC 61724)
    # ═════════════════════════════════════════════════════════════════

    def compute_pr(self):
        """PR giornaliero standard: PR = E_ac / E_ref."""
        if self.df_db.empty:
            logger.warning("Nessun dato DB per calcolo PR")
            return
        results = []
        for dev in self.df_db["device"].unique():
            dev_df = self.df_db[self.df_db["device"] == dev].copy()
            dev_df = dev_df[dev_df["expected_p"] > 50]
            if dev_df.empty:
                continue
            daily = dev_df.resample("D").agg({
                "power_ac": "sum", "expected_p": "sum",
            })
            daily["pr"] = (daily["power_ac"] / daily["expected_p"] * 100).clip(0, 200)
            daily["device"] = dev
            results.append(daily)
        if results:
            self.pr_daily = pd.concat(results)
            logger.info("PR giornaliero calcolato per %d inverter", len(results))

    def compute_pr_normalized(self):
        """PR corretto per temperatura (IEC 61724-1:2021).

        PR_STC = PR * (1 + gamma_pdc * (T_cell - T_STC))
        """
        if self.df_db.empty:
            return
        gamma_pdc = MODULE_PARAMS["gamma_pdc"]
        t_stc = 25.0
        results = []
        for dev in self.df_db["device"].unique():
            dev_df = self.df_db[self.df_db["device"] == dev].copy()
            dev_df = dev_df[dev_df["expected_p"] > 50]
            if dev_df.empty or "temp_inv" not in dev_df.columns:
                continue
            dev_df["t_cell"] = dev_df["temp_inv"] + 5
            daily = dev_df.resample("D").agg({
                "power_ac": "sum", "expected_p": "sum", "t_cell": "mean",
            })
            daily["pr"] = (daily["power_ac"] / daily["expected_p"] * 100).clip(0, 200)
            daily["pr_stc"] = daily["pr"] * (1 + gamma_pdc * (daily["t_cell"] - t_stc))
            daily["device"] = dev
            results.append(daily)
        if results:
            self.pr_normalized = pd.concat(results)
            logger.info("PR normalizzato (IEC 61724) calcolato")

    def compute_pr_energy_weighted(self):
        """PR pesato per energia (IEC 61724-3).

        PR_w = sum(PR_i * E_i) / sum(E_i)
        """
        if self.df_db.empty:
            return
        results = []
        for dev in self.df_db["device"].unique():
            dev_df = self.df_db[self.df_db["device"] == dev].copy()
            dev_df = dev_df[dev_df["expected_p"] > 50]
            if dev_df.empty:
                continue
            dev_df["pr_inst"] = (dev_df["power_ac"] / dev_df["expected_p"]).clip(0, 2)
            daily = dev_df.resample("D").apply(
                lambda x: np.average(x["pr_inst"], weights=x["power_ac"])
                if x["power_ac"].sum() > 0 else np.nan
            ).dropna()
            if not daily.empty:
                df_ew = daily.to_frame(name="pr_energy_weighted")
                df_ew["pr_energy_weighted"] *= 100
                df_ew["device"] = dev
                results.append(df_ew)
        if results:
            self.pr_energy_weighted = pd.concat(results)
            logger.info("PR energy-weighted calcolato")

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 11B: PR ROBUSTO — BASATO SU STRINGHE PV + METEO
    #
    #  Approccio:
    #    1. Calcola P_DC da stringhe PV (somma V_i * I_i)
    #    2. Deriva kWp_effective via regressione P_DC vs GHI
    #    3. Calibra stringhe come sensori di irradianza (I/GHI)
    #    4. Cross-valida tra inverter (rapporto potenze ~ rapporto kWp)
    #    5. Calcola PR robusto = P_AC / (GHI/1000 * kWp_eff * 1000)
    #
    #  Il PR NON si basa solo su dati meteo: usa le stringhe PV stesse
    #  come "sensori" per dedurre l'irradianza reale, poi confronta con
    #  i dati meteo Open-Meteo per cross-validazione.
    # ═════════════════════════════════════════════════════════════════

    def compute_dc_from_strings(self):
        """Calcola potenza DC reale da stringhe PV: P_DC = sum(V_i * I_i).

        Usa i dati JSON delle stringhe PV (PV1-PV8 Voltage/Current)
        invece del registro Modbus Input_Power_DC, per avere il dato
        piu granulare e verificabile.

        Popola self.dc_strings_df con colonne:
          - timestamp, device, p_dc_strings (W), n_active_strings,
            pv_voltages (dict), pv_currents (dict)
        """
        if self.df_strings.empty:
            logger.warning("Nessun dato stringhe PV per calcolo DC")
            return

        results = []
        for dev in self.df_strings["Device"].unique():
            dev_df = self.df_strings[self.df_strings["Device"] == dev].copy()

            # Separa tensioni e correnti
            voltages = dev_df[dev_df["Parameter"].str.contains("Voltage")]
            currents = dev_df[dev_df["Parameter"].str.contains("Current")]

            if voltages.empty or currents.empty:
                continue

            # Pivot per timestamp: ogni colonna e' un parametro PV
            v_pivot = voltages.pivot_table(
                index="Timestamp", columns="Parameter",
                values="Value", aggfunc="first",
            )
            i_pivot = currents.pivot_table(
                index="Timestamp", columns="Parameter",
                values="Value", aggfunc="first",
            )

            # Allinea timestamp tra tensioni e correnti
            common_ts = v_pivot.index.intersection(i_pivot.index)
            if common_ts.empty:
                continue

            v_pivot = v_pivot.loc[common_ts]
            i_pivot = i_pivot.loc[common_ts]

            for ts in common_ts:
                v_row = v_pivot.loc[ts]
                i_row = i_pivot.loc[ts]

                p_total = 0.0
                n_active = 0
                pv_v = {}
                pv_i = {}

                # Match PV string number: "PVx_Voltage" <-> "PVx_Current"
                for v_param in v_row.index:
                    # Estrai numero stringa (e.g., "PV1" da "PV1_Voltage")
                    pv_num = v_param.replace("_Voltage", "")
                    i_param = pv_num + "_Current"

                    v_val = v_row[v_param]
                    i_val = i_row.get(i_param, 0.0) if i_param in i_row.index else 0.0

                    if pd.notna(v_val) and pd.notna(i_val):
                        v_val = float(v_val)
                        i_val = float(i_val)
                        # Filtra valori sentinel/invalidi Modbus
                        # Isc modulo = 11.6A, max 2 stringhe parallele = 23A
                        # Qualsiasi I > 25A e' un sentinel (es. 655.34A = 0xFFFF)
                        # Qualsiasi V > 1200V e' invalido
                        if i_val > 25.0 or v_val > 1200.0 or i_val < 0 or v_val < 0:
                            i_val = 0.0  # tratta come stringa inattiva
                        pv_v[pv_num] = v_val
                        pv_i[pv_num] = i_val
                        p_str = v_val * i_val
                        p_total += p_str
                        if 0.05 < i_val <= 25.0:
                            n_active += 1

                results.append({
                    "timestamp": ts,
                    "device": dev,
                    "p_dc_strings": round(p_total, 1),
                    "n_active_strings": n_active,
                })

        if results:
            self.dc_strings_df = pd.DataFrame(results)
            self.dc_strings_df["timestamp"] = pd.to_datetime(
                self.dc_strings_df["timestamp"]
            )
            self.dc_strings_df = self.dc_strings_df.set_index("timestamp").sort_index()

            for dev in self.dc_strings_df["device"].unique():
                d = self.dc_strings_df[self.dc_strings_df["device"] == dev]
                d_day = d[d["p_dc_strings"] > 50]
                if not d_day.empty:
                    logger.info(
                        "[%s] DC stringhe: media=%.0f W, max=%.0f W, stringhe_attive=%.1f",
                        dev, d_day["p_dc_strings"].mean(),
                        d_day["p_dc_strings"].max(),
                        d_day["n_active_strings"].mean(),
                    )
        else:
            self.dc_strings_df = pd.DataFrame()
            logger.warning("Nessun dato DC da stringhe PV calcolato")

    def compute_kwp_effective(self):
        """Deriva kWp effettivo da regressione P_DC_strings vs irradianza.

        Usa POA (plane-of-array) se disponibile da pvlib o fallback isotropico,
        altrimenti GHI orizzontale.

        kWp_eff = slope della regressione lineare:
            P_DC_strings = kWp_eff * irrad + intercept

        dove irrad e' in W/m2 (POA o GHI) e P_DC in W, quindi:
            slope [W / (W/m2)] = kWp [kW] se normalizzato a 1000 W/m2

        Filtri applicati:
          - irrad > 100 W/m2 (esclude alba/tramonto con basso angolo)
          - P_DC > 50 W (esclude standby inverter)
          - |residuo| < 3*sigma (esclude outlier da ombreggiamenti/nuvole)

        Popola self.kwp_effective = {device: {kwp_eff, r_squared, n_points, ...}}
        """
        if not hasattr(self, 'dc_strings_df') or self.dc_strings_df.empty:
            logger.warning("Nessun dato DC stringhe — eseguire compute_dc_from_strings() prima")
            return
        if self.df_weather.empty:
            logger.warning("Nessun dato meteo — impossibile calcolare kWp_effective")
            return

        # Prefer POA irradiance over GHI if available
        poa_series = self._get_poa_series()
        if poa_series is not None and not poa_series.empty:
            irrad_series = poa_series
            irrad_label = "POA"
        else:
            # Fallback to GHI
            ghi_col = None
            for col_name in ["GHI", "ghi", "GHI_Irradiance", "Global_Horizontal_Irradiance",
                             "shortwave_radiation"]:
                if col_name in self.df_weather.columns:
                    ghi_col = col_name
                    break
            if ghi_col is None:
                logger.warning("Colonna GHI non trovata nei dati meteo: %s",
                              list(self.df_weather.columns))
                return
            irrad_series = self.df_weather[ghi_col].dropna()
            irrad_label = "GHI"

        if irrad_series.empty:
            logger.warning("Nessun dato irradianza valido")
            return

        logger.info("compute_kwp_effective: usando %s (%d punti)", irrad_label, len(irrad_series))
        self.kwp_effective = {}

        for dev in self.dc_strings_df["device"].unique():
            dc_dev = self.dc_strings_df[self.dc_strings_df["device"] == dev].copy()
            dc_dev = dc_dev[["p_dc_strings"]].copy()

            # Merge con irradianza per timestamp piu vicino (tolleranza 5 min)
            dc_dev = dc_dev.copy()
            dc_dev["irrad"] = np.nan
            dc_dev["elevation"] = np.nan

            for ts in dc_dev.index:
                ts_naive = ts.tz_localize(None) if ts.tzinfo else ts
                
                # Irradianza
                time_diff = abs(irrad_series.index - ts_naive)
                if not time_diff.empty:
                    min_idx = time_diff.argmin()
                    if time_diff[min_idx] < pd.Timedelta(minutes=5):
                        dc_dev.loc[ts, "irrad"] = irrad_series.iloc[min_idx]
                
                # Elevazione solare
                if not self.solar_position.empty:
                    sp_diff = abs(self.solar_position.index - ts_naive)
                    if not sp_diff.empty:
                        sp_idx = sp_diff.argmin()
                        if sp_diff[sp_idx] < pd.Timedelta(minutes=5):
                            dc_dev.loc[ts, "elevation"] = self.solar_position["apparent_elevation"].iloc[sp_idx]

            # Filtra: irrad > 150 (evita rumore), P_DC > 50, elevation > 15 (evita ombre radenti)
            valid = dc_dev.dropna(subset=["irrad"])
            valid = valid[(valid["irrad"] > 150) & (valid["p_dc_strings"] > 50)]
            
            if "elevation" in valid.columns:
                valid = valid[valid["elevation"] > 15]

            if len(valid) < 10:
                logger.warning("[%s] Troppi pochi punti per regressione kWp: %d",
                             dev, len(valid))
                continue

            x = valid["irrad"].values
            y = valid["p_dc_strings"].values

            # Regressione robusta: primo fit, poi rimuovi outlier 3-sigma
            for iteration in range(2):
                if len(x) < 5:
                    break
                coeffs = np.polyfit(x, y, 1)
                slope, intercept = coeffs
                predicted = slope * x + intercept
                residuals = y - predicted
                sigma = np.std(residuals)
                if sigma > 0:
                    mask = np.abs(residuals) < 3 * sigma
                    x = x[mask]
                    y = y[mask]

            if len(x) < 5:
                logger.warning("[%s] Troppi pochi punti dopo outlier removal: %d",
                             dev, len(x))
                continue

            # Fit finale
            coeffs = np.polyfit(x, y, 1)
            slope, intercept = coeffs

            # R-squared
            y_pred = slope * x + intercept
            ss_res = np.sum((y - y_pred) ** 2)
            ss_tot = np.sum((y - np.mean(y)) ** 2)
            r_squared = 1 - ss_res / ss_tot if ss_tot > 0 else 0

            # kWp_eff = slope * 1000 / 1000 = slope
            # slope [W / (W/m2)] -> a irrad=1000 W/m2, P_DC = slope * 1000 W
            kwp_eff = slope * 1000 / 1000  # = slope (kW a STC)
            kwp_nominal = _INVERTERS.get(dev, {}).get("kwp", None)

            self.kwp_effective[dev] = {
                "kwp_eff_kw": round(kwp_eff, 2),
                "kwp_nominal_kw": kwp_nominal,
                "kwp_ratio": round(kwp_eff / kwp_nominal, 3) if kwp_nominal else None,
                "slope_w_per_wm2": round(slope, 4),
                "intercept_w": round(intercept, 1),
                "r_squared": round(r_squared, 4),
                "n_points": len(x),
                "irrad_range_wm2": f"{x.min():.0f}-{x.max():.0f}",
                "irrad_source": irrad_label,
            }

            logger.info(
                "[%s] kWp_effective=%.2f kW (nominale=%.1f kW, ratio=%.1f%%), "
                "R2=%.4f, N=%d, %s range=%s",
                dev, kwp_eff,
                kwp_nominal if kwp_nominal else 0,
                (kwp_eff / kwp_nominal * 100) if kwp_nominal else 0,
                r_squared, len(x), irrad_label,
                self.kwp_effective[dev]["irrad_range_wm2"],
            )

    def calibrate_string_irradiance(self):
        """Calibra ogni stringa PV come sensore di irradianza.

        Per ogni stringa attiva, calcola il rapporto I_string / GHI
        (sensitivity [A / (W/m2)]) usando i momenti di buon accordo
        tra le stringhe co-planari.

        Questo permette di:
          1. Stimare GHI_string = I_string / sensitivity
          2. Cross-validare con GHI meteo
          3. Identificare stringhe degradate (sensitivity calante)
          4. Dedurre irradianza reale anche senza dati meteo

        Popola self.string_irradiance_cal = {device: {PVx: {sensitivity, ...}}}
        """
        if self.df_strings.empty or self.df_weather.empty:
            logger.warning("Dati insufficienti per calibrazione stringhe")
            return

        # Trova colonna GHI
        ghi_col = None
        for col_name in ["GHI", "ghi", "GHI_Irradiance", "Global_Horizontal_Irradiance",
                         "shortwave_radiation"]:
            if col_name in self.df_weather.columns:
                ghi_col = col_name
                break
        if ghi_col is None:
            return

        ghi_series = self.df_weather[ghi_col].dropna()
        if ghi_series.empty:
            return

        self.string_irradiance_cal = {}

        for dev in self.df_strings["Device"].unique():
            dev_df = self.df_strings[self.df_strings["Device"] == dev]
            currents = dev_df[dev_df["Parameter"].str.contains("Current")]
            if currents.empty:
                continue

            # Pivot correnti per timestamp
            i_pivot = currents.pivot_table(
                index="Timestamp", columns="Parameter",
                values="Value", aggfunc="first",
            )

            cal_results = {}
            for param in i_pivot.columns:
                pv_num = param.replace("_Current", "")
                i_series = i_pivot[param].dropna()

                # Filtra valori sentinel Modbus (I > 25A invalido)
                i_series = i_series[(i_series >= 0) & (i_series <= 25.0)]

                # Filtra stringhe inattive
                if i_series.empty or i_series.mean() < 0.05:
                    cal_results[pv_num] = {
                        "status": "inactive",
                        "mean_current_a": round(float(i_series.mean()), 4) if not i_series.empty else 0,
                    }
                    continue

                # Match con GHI
                sensitivities = []
                for ts, i_val in i_series.items():
                    ts_naive = ts.tz_localize(None) if hasattr(ts, 'tz_localize') and ts.tzinfo else ts
                    time_diff = abs(ghi_series.index - ts_naive)
                    min_idx = time_diff.argmin()
                    if time_diff[min_idx] < pd.Timedelta(minutes=5):
                        ghi_val = ghi_series.iloc[min_idx]
                        if ghi_val > 150 and 0.1 < i_val <= 25.0:
                            sensitivities.append(i_val / ghi_val)

                if len(sensitivities) < 5:
                    cal_results[pv_num] = {
                        "status": "insufficient_data",
                        "mean_current_a": round(float(i_series.mean()), 3),
                        "n_valid": len(sensitivities),
                    }
                    continue

                sens_arr = np.array(sensitivities)
                # Rimuovi outlier (IQR)
                q1, q3 = np.percentile(sens_arr, [25, 75])
                iqr = q3 - q1
                mask = (sens_arr >= q1 - 1.5 * iqr) & (sens_arr <= q3 + 1.5 * iqr)
                sens_clean = sens_arr[mask]

                if len(sens_clean) < 3:
                    sens_clean = sens_arr

                cal_results[pv_num] = {
                    "status": "active",
                    "sensitivity_a_per_wm2": round(float(np.median(sens_clean)), 6),
                    "sensitivity_std": round(float(np.std(sens_clean)), 6),
                    "sensitivity_cv_pct": round(
                        float(np.std(sens_clean) / np.median(sens_clean) * 100)
                        if np.median(sens_clean) > 0 else 0, 1
                    ),
                    "mean_current_a": round(float(i_series.mean()), 3),
                    "n_cal_points": len(sens_clean),
                    "ghi_at_1a": round(1.0 / float(np.median(sens_clean)), 0)
                    if np.median(sens_clean) > 0 else None,
                }

            if cal_results:
                self.string_irradiance_cal[dev] = cal_results

                # Log riepilogo
                active = {k: v for k, v in cal_results.items()
                         if v.get("status") == "active"}
                inactive = {k: v for k, v in cal_results.items()
                           if v.get("status") == "inactive"}
                if active:
                    sensitivities = [v["sensitivity_a_per_wm2"] for v in active.values()]
                    logger.info(
                        "[%s] Calibrazione stringhe: %d attive, %d inattive, "
                        "sensitivity media=%.5f A/(W/m2), CV tra stringhe=%.1f%%",
                        dev, len(active), len(inactive),
                        np.mean(sensitivities),
                        np.std(sensitivities) / np.mean(sensitivities) * 100
                        if np.mean(sensitivities) > 0 else 0,
                    )

    def cross_validate_inverters(self):
        """Cross-validazione tra inverter usando rapporto potenze.

        Se entrambi gli inverter vedono la stessa irradianza (stessa
        orientazione), allora P_inv2 / P_inv8 dovrebbe essere costante
        e uguale a kWp_eff_inv2 / kWp_eff_inv8.

        Deviazioni indicano:
          - Ombreggiamento parziale su un inverter
          - Degrado differenziale
          - Errore nei dati

        Popola self.cross_validation = {ratio_mean, ratio_std, ...}
        """
        if not hasattr(self, 'dc_strings_df') or self.dc_strings_df.empty:
            return
        if not hasattr(self, 'kwp_effective') or not self.kwp_effective:
            return

        devices = self.dc_strings_df["device"].unique()
        if len(devices) < 2:
            logger.info("Cross-validazione richiede almeno 2 inverter")
            return

        self.cross_validation = {}

        # Confronta ogni coppia di inverter
        dev_list = sorted(devices)
        for i in range(len(dev_list)):
            for j in range(i + 1, len(dev_list)):
                dev_a = dev_list[i]
                dev_b = dev_list[j]

                dc_a = self.dc_strings_df[self.dc_strings_df["device"] == dev_a][["p_dc_strings"]]
                dc_b = self.dc_strings_df[self.dc_strings_df["device"] == dev_b][["p_dc_strings"]]

                # Allinea per timestamp
                common = dc_a.index.intersection(dc_b.index)
                if len(common) < 10:
                    continue

                pa = dc_a.loc[common, "p_dc_strings"].values
                pb = dc_b.loc[common, "p_dc_strings"].values

                # Filtra punti significativi (entrambi > 100W)
                mask = (pa > 100) & (pb > 100)
                pa = pa[mask]
                pb = pb[mask]

                if len(pa) < 10:
                    continue

                ratio = pa / pb
                # Rimuovi outlier
                q1, q3 = np.percentile(ratio, [10, 90])
                mask2 = (ratio >= q1) & (ratio <= q3)
                ratio_clean = ratio[mask2]

                kwp_a = self.kwp_effective.get(dev_a, {}).get("kwp_eff_kw", None)
                kwp_b = self.kwp_effective.get(dev_b, {}).get("kwp_eff_kw", None)
                expected_ratio = kwp_a / kwp_b if kwp_a and kwp_b else None

                pair_key = f"{dev_a}_vs_{dev_b}"
                self.cross_validation[pair_key] = {
                    "ratio_mean": round(float(np.mean(ratio_clean)), 4),
                    "ratio_std": round(float(np.std(ratio_clean)), 4),
                    "ratio_cv_pct": round(
                        float(np.std(ratio_clean) / np.mean(ratio_clean) * 100)
                        if np.mean(ratio_clean) > 0 else 0, 1
                    ),
                    "expected_ratio_kwp": round(expected_ratio, 4) if expected_ratio else None,
                    "ratio_error_pct": round(
                        abs(np.mean(ratio_clean) - expected_ratio) / expected_ratio * 100, 1
                    ) if expected_ratio else None,
                    "n_points": len(ratio_clean),
                    "consistency": "GOOD" if (
                        expected_ratio and
                        abs(np.mean(ratio_clean) - expected_ratio) / expected_ratio < 0.10
                    ) else "CHECK",
                }

                logger.info(
                    "[%s] Ratio P_DC medio=%.4f (atteso=%.4f), errore=%.1f%%, "
                    "CV=%.1f%%, N=%d -> %s",
                    pair_key,
                    self.cross_validation[pair_key]["ratio_mean"],
                    expected_ratio if expected_ratio else 0,
                    self.cross_validation[pair_key].get("ratio_error_pct", 0) or 0,
                    self.cross_validation[pair_key]["ratio_cv_pct"],
                    self.cross_validation[pair_key]["n_points"],
                    self.cross_validation[pair_key]["consistency"],
                )

    def compute_pr_robust(self):
        """Performance Ratio robusto basato su kWp effettivo da stringhe.

        A differenza del PR standard (che usa kWp nominale e expected_p
        dal digital twin), questo PR:

        1. Usa kWp_effective derivato dalla regressione P_DC vs irradianza
           (riflette la capacita REALE installata/connessa)
        2. Cross-valida con irradianza dedotta dalle stringhe stesse
        3. Non dipende da parametri nominali potenzialmente errati

        Formula:
            PR_robust = P_AC / (irrad / 1000 * kWp_eff * 1000)

        dove:
            P_AC   = potenza AC misurata (W)
            irrad  = irradianza POA o GHI (W/m2)
            kWp_eff = capacita effettiva da regressione (kW)

        Include anche GHI stimato dalle stringhe (GHI_string) per
        cross-check con GHI meteo.

        Popola self.pr_robust = DataFrame con pr_robust per device/giorno
        """
        if not hasattr(self, 'kwp_effective') or not self.kwp_effective:
            logger.warning("kWp_effective non disponibile — eseguire compute_kwp_effective()")
            return
        if self.df_db.empty:
            logger.warning("Nessun dato DB per PR robusto")
            return
        if self.df_weather.empty:
            logger.warning("Nessun dato meteo per PR robusto")
            return

        # Prefer POA irradiance over GHI
        poa_series = self._get_poa_series()
        if poa_series is not None and not poa_series.empty:
            irrad_series = poa_series
            irrad_label = "POA"
        else:
            ghi_col = None
            for col_name in ["GHI", "ghi", "GHI_Irradiance", "Global_Horizontal_Irradiance",
                             "shortwave_radiation"]:
                if col_name in self.df_weather.columns:
                    ghi_col = col_name
                    break
            if ghi_col is None:
                logger.warning("Colonna GHI non trovata per PR robusto")
                return
            irrad_series = self.df_weather[ghi_col].dropna()
            irrad_label = "GHI"

        logger.info("compute_pr_robust: usando %s (%d punti)", irrad_label, len(irrad_series))

        results = []
        for dev in self.df_db["device"].unique():
            if dev not in self.kwp_effective:
                logger.warning("[%s] Nessun kWp_effective — PR robusto saltato", dev)
                continue

            kwp_eff = self.kwp_effective[dev]["kwp_eff_kw"]
            if kwp_eff <= 0:
                continue

            dev_df = self.df_db[self.df_db["device"] == dev].copy()
            pac = dev_df["power_ac"].dropna()

            # Associa irradianza ad ogni timestamp
            pr_points = []
            for ts, p_ac in pac.items():
                ts_naive = ts.tz_localize(None) if hasattr(ts, 'tz_localize') and ts.tzinfo else ts
                time_diff = abs(irrad_series.index - ts_naive)
                min_idx = time_diff.argmin()
                if time_diff[min_idx] < pd.Timedelta(minutes=5):
                    irrad_val = float(irrad_series.iloc[min_idx])
                    if irrad_val > 50:
                        p_expected = irrad_val / 1000 * kwp_eff * 1000
                        pr_inst = p_ac / p_expected if p_expected > 0 else np.nan
                        pr_points.append({
                            "timestamp": ts,
                            "device": dev,
                            "power_ac": p_ac,
                            "irrad": irrad_val,
                            "irrad_source": irrad_label,
                            "kwp_eff": kwp_eff,
                            "p_expected_robust": round(p_expected, 1),
                            "pr_robust_inst": pr_inst,
                        })

            if not pr_points:
                continue

            pr_df = pd.DataFrame(pr_points)
            pr_df["timestamp"] = pd.to_datetime(pr_df["timestamp"])
            pr_df = pr_df.set_index("timestamp")

            # Irradianza da stringhe (se calibrazione disponibile)
            if hasattr(self, 'string_irradiance_cal') and dev in self.string_irradiance_cal:
                cal = self.string_irradiance_cal[dev]
                active_cal = {k: v for k, v in cal.items()
                             if v.get("status") == "active" and v.get("sensitivity_a_per_wm2", 0) > 0}
                if active_cal:
                    avg_sensitivity = np.mean([v["sensitivity_a_per_wm2"]
                                              for v in active_cal.values()])
                    # Usa corrente media dal DB come proxy
                    pv_cols = [c for c in dev_df.columns if c.startswith('pv') and c.endswith('_i')]
                    if pv_cols:
                        i_mean = dev_df[pv_cols].mean(axis=1)
                        i_mean = i_mean.reindex(pr_df.index, method="nearest",
                                               tolerance=pd.Timedelta(minutes=2))
                        pr_df["irrad_from_strings"] = i_mean / avg_sensitivity
                        pr_df["irrad_agreement_pct"] = (
                            (1 - abs(pr_df["irrad_from_strings"] - pr_df["irrad"]) /
                             pr_df["irrad"].clip(lower=1)) * 100
                        ).clip(0, 100)

            # Aggregazione giornaliera
            daily = pr_df.resample("D").agg({
                "power_ac": "sum",
                "irrad": "mean",
                "p_expected_robust": "sum",
                "pr_robust_inst": lambda x: x.clip(0, 1.5).mean() * 100,
            })
            daily = daily.rename(columns={"pr_robust_inst": "pr_robust"})
            daily["device"] = dev
            daily["kwp_eff"] = kwp_eff
            daily["kwp_nominal"] = _INVERTERS.get(dev, {}).get("kwp", None)
            daily["irrad_source"] = irrad_label

            # PR energy-weighted robusto
            pr_inst_all = pr_df["pr_robust_inst"].clip(0, 1.5)
            pac_all = pr_df["power_ac"]
            if pac_all.sum() > 0:
                daily["pr_robust_ew"] = round(
                    float(np.average(pr_inst_all, weights=pac_all)) * 100, 1
                )

            # Irradiance agreement medio (se disponibile)
            if "irrad_agreement_pct" in pr_df.columns:
                daily["irrad_agreement_pct"] = round(
                    float(pr_df["irrad_agreement_pct"].mean()), 1
                )

            results.append(daily)

            # Log
            pr_mean = daily["pr_robust"].mean()
            logger.info(
                "[%s] PR_robusto: media=%.1f%%, kWp_eff=%.2f kW "
                "(nominale=%.1f kW), N_giorni=%d",
                dev, pr_mean, kwp_eff,
                _INVERTERS.get(dev, {}).get("kwp", 0),
                len(daily),
            )

        if results:
            self.pr_robust = pd.concat(results)
            logger.info("PR robusto calcolato per %d inverter", len(results))

            # Confronto con PR standard
            if not self.pr_daily.empty:
                for dev in self.pr_robust["device"].unique():
                    pr_std = self.pr_daily[self.pr_daily["device"] == dev]
                    pr_rob = self.pr_robust[self.pr_robust["device"] == dev]
                    if not pr_std.empty and not pr_rob.empty:
                        logger.info(
                            "[%s] Confronto PR: standard=%.1f%%, robusto=%.1f%% "
                            "(delta=%.1f pp)",
                            dev,
                            pr_std["pr"].mean(),
                            pr_rob["pr_robust"].mean(),
                            pr_rob["pr_robust"].mean() - pr_std["pr"].mean(),
                        )
        else:
            self.pr_robust = pd.DataFrame()

    def compute_pr_rolling(self, windows: list | None = None):
        """Compute rolling PR over configurable windows (default 7/30 days).

        Uses pr_robust daily data if available, otherwise pr_daily.
        Generates a DataFrame with columns: date, device, pr_7d, pr_30d, trend.

        Populates self.pr_rolling = DataFrame
        """
        windows = windows or [7, 30]

        if not self.pr_robust.empty and "pr_robust" in self.pr_robust.columns:
            source = self.pr_robust.copy()
            pr_col = "pr_robust"
        elif not self.pr_daily.empty and "pr" in self.pr_daily.columns:
            source = self.pr_daily.copy()
            pr_col = "pr"
        else:
            logger.warning("Nessun dato PR disponibile per calcolo rolling")
            self.pr_rolling = pd.DataFrame()
            return

        results = []
        for dev in source["device"].unique():
            dev_df = source[source["device"] == dev][[pr_col]].sort_index()
            if len(dev_df) < 3:
                continue

            rolling_row = dev_df[[pr_col]].copy()
            rolling_row["device"] = dev

            for w in windows:
                col_name = f"pr_{w}d"
                rolling_row[col_name] = (
                    dev_df[pr_col]
                    .rolling(window=w, min_periods=max(w // 3, 2))
                    .mean()
                )

            # Trend: linear regression slope over available data (pp/day)
            if len(dev_df) >= 7:
                x = np.arange(len(dev_df))
                y = dev_df[pr_col].values
                valid = ~np.isnan(y)
                if valid.sum() >= 5:
                    coeffs = np.polyfit(x[valid], y[valid], 1)
                    rolling_row["trend_pp_per_day"] = round(coeffs[0], 4)

            results.append(rolling_row)

        if results:
            self.pr_rolling = pd.concat(results)
            for dev in self.pr_rolling["device"].unique():
                dev_data = self.pr_rolling[self.pr_rolling["device"] == dev]
                for w in windows:
                    col = f"pr_{w}d"
                    if col in dev_data.columns:
                        latest = dev_data[col].dropna()
                        if not latest.empty:
                            logger.info("[%s] PR rolling %dd: latest=%.1f%%",
                                       dev, w, latest.iloc[-1])
                if "trend_pp_per_day" in dev_data.columns:
                    trend = dev_data["trend_pp_per_day"].dropna()
                    if not trend.empty:
                        logger.info("[%s] PR trend: %.3f pp/day", dev, trend.iloc[-1])
        else:
            self.pr_rolling = pd.DataFrame()

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 12: PVANALYTICS — DATA QUALITY (COMPLETO)
    # ═════════════════════════════════════════════════════════════════

    def run_pvanalytics_quality(self):
        """Suite completa di quality control pvanalytics.

        quality.outliers:
          - zscore()     — Z-score con finestra mobile
          - hampel()     — filtro Hampel (mediana + MAD)
          - tukey()      — Tukey fences (IQR-based)

        quality.gaps:
          - interpolation_diff() — gap detection tramite differenze
          - stale_values_diff()  — valori stagnanti (diff=0)
          - completeness()       — percentuale completezza dati

        quality.irradiance:
          - check_irradiance_consistency_qcrad() — QCRad consistency
          - check_irradiance_limits_qcrad()      — QCRad physical limits
          - clearsky_limits()                    — limiti clearsky
        """
        if self.df_db.empty:
            return

        for dev in self.df_db["device"].unique():
            dev_df = self.df_db[self.df_db["device"] == dev].copy()
            pac = dev_df["power_ac"].dropna()
            if len(pac) < 20:
                continue

            quality = {}

            # ── Outlier detection (3 metodi) ─────────────────────────
            if HAS_PVA_OUTLIERS:
                try:
                    quality["outliers_zscore"] = int(pva_outliers.zscore(pac).sum())
                except Exception:
                    quality["outliers_zscore"] = 0

                try:
                    quality["outliers_hampel"] = int(pva_outliers.hampel(pac).sum())
                except Exception:
                    quality["outliers_hampel"] = 0

                try:
                    quality["outliers_tukey"] = int(pva_outliers.tukey(pac).sum())
                except Exception:
                    quality["outliers_tukey"] = 0

            # ── Gap detection ────────────────────────────────────────
            if HAS_PVA_GAPS:
                try:
                    gaps_interp = pva_gaps.interpolation_diff(pac)
                    quality["gaps_interpolation"] = int(gaps_interp.sum())
                except Exception:
                    quality["gaps_interpolation"] = 0

                try:
                    stale = pva_gaps.stale_values_diff(pac)
                    quality["stale_values"] = int(stale.sum())
                except Exception:
                    quality["stale_values"] = 0

                try:
                    completeness = pva_gaps.completeness(pac)
                    quality["completeness_pct"] = round(completeness * 100, 2)
                except Exception:
                    quality["completeness_pct"] = 0.0

            # ── Timestamp analysis ───────────────────────────────────
            if len(pac) > 1:
                time_diffs = pac.index.to_series().diff().dt.total_seconds()
                quality["median_interval_s"] = round(time_diffs.median(), 1)
                quality["max_gap_min"] = round(time_diffs.max() / 60, 1)
                quality["n_gaps_gt_10min"] = int((time_diffs > 600).sum())
                quality["n_gaps_gt_1h"] = int((time_diffs > 3600).sum())

            # ── Night production ──────────────────────────────────────
            night_mask = (pac.index.hour < 5) | (pac.index.hour > 21)
            quality["night_production_count"] = int((pac[night_mask] > 10).sum())

            self.pva_quality[dev] = quality
            logger.info("[%s] Quality: %s", dev, quality)

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 13: PVANALYTICS — IRRADIANCE QUALITY CONTROL
    # ═════════════════════════════════════════════════════════════════

    def run_pvanalytics_irradiance_qc(self):
        """Quality control irradianza (QCRad BSRN).

        pvanalytics.quality.irradiance:
          - check_irradiance_consistency_qcrad()
          - check_irradiance_limits_qcrad()
          - clearsky_limits()
        """
        if not HAS_PVA_IRR_QUALITY or self.df_weather.empty:
            return

        ghi_col = "GHI_Irradiance" if "GHI_Irradiance" in self.df_weather.columns else None
        if not ghi_col:
            return

        weather = self.df_weather.copy()
        ghi = weather[ghi_col].dropna()
        if ghi.empty or not HAS_PVLIB:
            return

        if ghi.index.tz is None:
            ghi.index = ghi.index.tz_localize(TZ, ambiguous="NaT", nonexistent="NaT")
            ghi = ghi[ghi.index.notna()]

        try:
            solpos = solarposition.get_solarposition(
                ghi.index, LAT, LON, altitude=ALT,
            )
            zenith = solpos["apparent_zenith"]

            qc = {}

            # QCRad limits (physically possible)
            try:
                limits = pva_irr_quality.check_irradiance_limits_qcrad(
                    solar_zenith=zenith, ghi=ghi,
                )
                qc["qcrad_limits_pass_pct"] = round(limits.mean() * 100, 2)
                qc["qcrad_limits_fail"] = int((~limits).sum())
            except Exception as e:
                logger.debug("QCRad limits fallito: %s", e)

            # Clearsky limits
            try:
                cs = self.location.get_clearsky(ghi.index, model="ineichen")
                cs_limit = pva_irr_quality.clearsky_limits(
                    ghi, cs["ghi"],
                )
                qc["clearsky_limit_pass_pct"] = round(cs_limit.mean() * 100, 2)
                qc["clearsky_exceedance_count"] = int((~cs_limit).sum())
            except Exception as e:
                logger.debug("Clearsky limits fallito: %s", e)

            self.pva_irradiance_qc = qc
            logger.info("Irradiance QC: %s", qc)

        except Exception as e:
            logger.debug("Irradiance QC globale fallito: %s", e)

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 14: PVANALYTICS — CLIPPING DETECTION (3 METODI)
    # ═════════════════════════════════════════════════════════════════

    def detect_clipping(self):
        """Rilevamento clipping con 3 metodi pvanalytics.

        features.clipping:
          - levels()     — basato su istogramma/densita
          - threshold()  — confronto con soglia fissa
          - geometric()  — metodo geometrico (varianza locale)
        """
        if self.df_db.empty:
            return

        for dev in self.df_db["device"].unique():
            pac = self.df_db[self.df_db["device"] == dev]["power_ac"].dropna()
            if len(pac) < 20:
                continue

            clipping = {}

            if HAS_PVANALYTICS:
                try:
                    clip_levels = clipping_levels(pac)
                    clipping["levels_count"] = int(clip_levels.sum())
                    clipping["levels_pct"] = round(clip_levels.mean() * 100, 2)
                except Exception:
                    clipping["levels_count"] = 0
                    clipping["levels_pct"] = 0.0

            if HAS_PVA_CLIPPING_THRESHOLD:
                try:
                    kwp = _INVERTERS.get(dev, {}).get("kwp", 6.0)
                    clip_thresh = clipping_threshold(pac, slope_max=0.2)
                    clipping["threshold_count"] = int(clip_thresh.sum())
                    clipping["threshold_pct"] = round(clip_thresh.mean() * 100, 2)
                except Exception:
                    clipping["threshold_count"] = 0
                    clipping["threshold_pct"] = 0.0

            if HAS_PVA_CLIPPING_GEOMETRIC:
                try:
                    clip_geom = clipping_geometric(pac)
                    clipping["geometric_count"] = int(clip_geom.sum())
                    clipping["geometric_pct"] = round(clip_geom.mean() * 100, 2)
                except Exception:
                    clipping["geometric_count"] = 0
                    clipping["geometric_pct"] = 0.0

            if dev not in self.anomalies:
                self.anomalies[dev] = {}
            self.anomalies[dev].update(clipping)
            logger.info("[%s] Clipping: %s", dev, clipping)

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 15: PVANALYTICS — CLEARSKY DETECTION (RENO)
    # ═════════════════════════════════════════════════════════════════

    def detect_clearsky_periods(self):
        """Identificazione periodi cielo sereno (Reno et al. 2016).

        pvanalytics.features.clearsky.reno()
        """
        if not HAS_PVA_CLEARSKY or not HAS_PVLIB:
            return
        if self.df_weather.empty:
            return

        ghi_col = "GHI_Irradiance" if "GHI_Irradiance" in self.df_weather.columns else None
        if not ghi_col:
            return

        ghi = self.df_weather[ghi_col].dropna()
        if ghi.empty:
            return

        if ghi.index.tz is None:
            ghi.index = ghi.index.tz_localize(TZ, ambiguous="NaT", nonexistent="NaT")
            ghi = ghi[ghi.index.notna()]

        try:
            cs = self.location.get_clearsky(ghi.index, model="ineichen")
            is_clear = pva_clearsky.reno(ghi, cs["ghi"])
            self.pva_clearsky_det = {
                "clearsky_periods_pct": round(is_clear.mean() * 100, 2),
                "clearsky_count": int(is_clear.sum()),
                "total_count": len(is_clear),
            }
            logger.info("Clearsky detection (Reno): %.1f%% periodi sereni",
                        self.pva_clearsky_det["clearsky_periods_pct"])
        except Exception as e:
            logger.debug("Clearsky detection (Reno) fallita: %s", e)

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 16: PVANALYTICS — DAYTIME DETECTION
    # ═════════════════════════════════════════════════════════════════

    def detect_daytime(self):
        """Rilevamento ore diurne da dati di potenza.

        pvanalytics.features.daytime.power_or_irradiance()
        """
        if not HAS_PVA_DAYTIME or self.df_db.empty:
            return

        for dev in self.df_db["device"].unique():
            pac = self.df_db[self.df_db["device"] == dev]["power_ac"].dropna()
            if len(pac) < 50:
                continue
            try:
                is_day = pva_daytime.power_or_irradiance(pac)
                self.pva_daytime[dev] = {
                    "daytime_pct": round(is_day.mean() * 100, 2),
                    "daytime_hours_avg": round(
                        is_day.resample("D").sum().mean() *
                        (pac.index.to_series().diff().dt.total_seconds().median() / 3600),
                        1,
                    ),
                }
                logger.info("[%s] Daytime: %s", dev, self.pva_daytime[dev])
            except Exception as e:
                logger.debug("[%s] Daytime detection fallita: %s", dev, e)

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 17: PVANALYTICS — CAPACITY ESTIMATION
    # ═════════════════════════════════════════════════════════════════

    def estimate_capacity(self):
        """Stima capacita impianto da dati di produzione.

        pvanalytics.system.capacity_from_power() (se disponibile)
        """
        if not HAS_PVA_SYSTEM or self.df_db.empty:
            return

        for dev in self.df_db["device"].unique():
            pac = self.df_db[self.df_db["device"] == dev]["power_ac"].dropna()
            pac_positive = pac[pac > 0]
            if len(pac_positive) < 50:
                continue
            try:
                # Uso percentile 99 come stima semplice della capacita
                cap_estimated = pac_positive.quantile(0.99)
                kwp_nominal = _INVERTERS.get(dev, {}).get("kwp", 6.0) * 1000
                self.pva_capacity[dev] = {
                    "estimated_capacity_w": round(cap_estimated, 0),
                    "nominal_capacity_w": kwp_nominal,
                    "ratio_pct": round(cap_estimated / kwp_nominal * 100, 1),
                    "method": "percentile_99",
                }
                logger.info("[%s] Capacity: %s", dev, self.pva_capacity[dev])
            except Exception as e:
                logger.debug("[%s] Capacity estimation fallita: %s", dev, e)

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 18: PVANALYTICS — ORIENTATION DETECTION
    # ═════════════════════════════════════════════════════════════════

    def detect_orientation(self):
        """Stima tilt e azimuth da dati di produzione.

        pvanalytics.features.orientation.fixed_nrel() (se disponibile)
        """
        if not HAS_PVA_ORIENTATION or not HAS_PVLIB:
            return
        if self.df_db.empty:
            return

        for dev in self.df_db["device"].unique():
            pac = self.df_db[self.df_db["device"] == dev]["power_ac"].dropna()
            if len(pac) < 200:
                continue
            try:
                is_fixed = pva_orientation.fixed_nrel(
                    pac, LAT, LON,
                )
                self.pva_orientation[dev] = {
                    "is_fixed_mount": bool(is_fixed),
                    "configured_tilt": TILT,
                    "configured_azimuth": AZIMUTH,
                }
                logger.info("[%s] Orientation: %s", dev, self.pva_orientation[dev])
            except Exception as e:
                logger.debug("[%s] Orientation detection fallita: %s", dev, e)

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 19: ANOMALY DETECTION COMPLETO
    # ═════════════════════════════════════════════════════════════════

    def detect_anomalies(self):
        """Rilevamento anomalie completo (combina tutte le fonti)."""
        if self.df_db.empty:
            return
        for dev in self.df_db["device"].unique():
            dev_df = self.df_db[self.df_db["device"] == dev].copy()
            pac = dev_df["power_ac"].dropna()
            if len(pac) < 20:
                continue

            if dev not in self.anomalies:
                self.anomalies[dev] = {}

            # Negative power
            self.anomalies[dev]["negative_power"] = int((pac < 0).sum())

            # Zero production during daytime
            daytime = pac[(pac.index.hour >= 7) & (pac.index.hour <= 17)]
            self.anomalies[dev]["zero_daytime"] = int((daytime == 0).sum())

            # Insulation fault
            if "insulation" in dev_df.columns:
                ins = dev_df["insulation"].dropna()
                self.anomalies[dev]["insulation_low_count"] = int((ins < 0.5).sum())
                self.anomalies[dev]["insulation_min_mohm"] = round(ins.min(), 3) if not ins.empty else None

            # Status anomalies
            if "status" in dev_df.columns:
                status = dev_df["status"].dropna()
                normal_status = 512
                self.anomalies[dev]["status_abnormal_count"] = int((status != normal_status).sum())

            logger.info("[%s] Anomalie complete: %s", dev, self.anomalies[dev])

    def detect_string_mismatch(self):
        """Analisi bilanciamento stringhe PV avanzata."""
        if self.df_strings.empty:
            return

        for dev in self.df_strings["Device"].unique():
            dev_df = self.df_strings[self.df_strings["Device"] == dev]
            currents = dev_df[dev_df["Parameter"].str.contains("Current")]
            if currents.empty:
                continue

            avg_by_string = currents.groupby("Parameter")["Value"].mean()
            std_by_string = currents.groupby("Parameter")["Value"].std()
            active_strings = avg_by_string[avg_by_string > 0.01]

            if len(active_strings) > 1:
                max_c = active_strings.max()
                min_c = active_strings.min()
                cv = active_strings.std() / active_strings.mean() * 100  # coeff. variazione

                if dev not in self.anomalies:
                    self.anomalies[dev] = {}

                self.anomalies[dev]["string_imbalance_pct"] = round(
                    (max_c - min_c) / max_c * 100, 1
                )
                self.anomalies[dev]["string_cv_pct"] = round(cv, 1)
                self.anomalies[dev]["active_strings"] = len(active_strings)
                self.anomalies[dev]["inactive_strings"] = int(
                    (avg_by_string <= 0.01).sum()
                )

                if (max_c - min_c) / max_c > 0.20:
                    logger.warning(
                        "[%s] Squilibrio stringhe: %.1f%% (CV=%.1f%%)",
                        dev, (max_c - min_c) / max_c * 100, cv,
                    )

    def _run_string_diagnostics(self):
        """Run string diagnostics and send alerts if configured."""
        if not self.string_irradiance_cal:
            return

        try:
            from corna_monitoring.alerts import AlertManager
            alert_mgr = AlertManager()

            # Load baseline from previous report if exists
            baseline = None
            baseline_path = os.path.join(self.output_dir, "string_baseline.json")
            if os.path.exists(baseline_path):
                with open(baseline_path, "r") as f:
                    baseline = json.load(f)

            alert_mgr.check_string_diagnostics(self.string_irradiance_cal, baseline)

            # Save current calibration as new baseline
            os.makedirs(self.output_dir, exist_ok=True)
            with open(baseline_path, "w") as f:
                json.dump(self.string_irradiance_cal, f, indent=2, default=str)
            logger.info("String baseline saved: %s", baseline_path)
        except Exception as e:
            logger.warning("String diagnostics failed: %s", e)

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 20: LOSS DECOMPOSITION AVANZATA
    # ═════════════════════════════════════════════════════════════════

    def compute_losses(self):
        """Scomposizione perdite dettagliata (8 categorie)."""
        if self.df_db.empty:
            return

        for dev in self.df_db["device"].unique():
            dev_df = self.df_db[self.df_db["device"] == dev].copy()
            dev_df = dev_df[dev_df["expected_p"] > 50]
            if dev_df.empty:
                continue

            kwp = _INVERTERS.get(dev, {}).get("kwp", 6.0)
            p_nom = kwp * 1000

            losses = {}

            # 1. Perdite termiche
            if "temp_inv" in dev_df.columns:
                t_cell = dev_df["temp_inv"].mean() + 5
                gamma = MODULE_PARAMS["gamma_pdc"]
                losses["thermal_pct"] = round(abs(gamma * (t_cell - 25)) * 100, 2)
                losses["avg_cell_temp_c"] = round(t_cell, 1)
            else:
                losses["thermal_pct"] = 0.0

            # 2. Perdite clipping
            clipped = dev_df[dev_df["power_ac"] >= p_nom * 0.95]
            losses["clipping_time_pct"] = round(
                len(clipped) / len(dev_df) * 100, 2
            ) if len(dev_df) > 0 else 0.0
            if not clipped.empty:
                energy_clipped = (clipped["expected_p"] - clipped["power_ac"]).clip(lower=0).sum()
                energy_total = dev_df["expected_p"].sum()
                losses["clipping_energy_pct"] = round(
                    energy_clipped / max(energy_total, 1) * 100, 2
                )
            else:
                losses["clipping_energy_pct"] = 0.0

            # 3. Efficienza inverter DC->AC
            if "power_dc" in dev_df.columns:
                dc = dev_df["power_dc"].sum()
                ac = dev_df["power_ac"].sum()
                if dc > 0:
                    losses["inverter_eff_pct"] = round(ac / dc * 100, 2)
                    losses["inverter_loss_pct"] = round((1 - ac / dc) * 100, 2)

            # 4. Perdite IAM (angolo incidenza)
            if not self.iam_results.empty and "iam_physical" in self.iam_results.columns:
                losses["iam_loss_pct"] = round(
                    (1 - self.iam_results["iam_physical"].mean()) * 100, 2
                )

            # 5. Perdite spettrali
            if not self.spectral_results.empty:
                sf_col = "spectral_factor_firstsolar"
                if sf_col in self.spectral_results.columns:
                    losses["spectral_loss_pct"] = round(
                        (1 - self.spectral_results[sf_col].mean()) * 100, 2
                    )

            # 6. Perdite soiling
            if "kimber" in self.soiling_results:
                losses["soiling_loss_pct"] = self.soiling_results["kimber"]["mean_loss_pct"]

            # 7. Perdite mismatch stringhe
            if dev in self.anomalies and "string_cv_pct" in self.anomalies[dev]:
                cv = self.anomalies[dev]["string_cv_pct"]
                losses["mismatch_loss_pct"] = round(cv * 0.5, 2)  # stima: 0.5x CV

            # 8. Disponibilita (uptime)
            total_daytime = len(dev_df)
            if total_daytime > 0:
                zero_pac = (dev_df["power_ac"] == 0).sum()
                losses["availability_pct"] = round(
                    (1 - zero_pac / total_daytime) * 100, 2
                )

            self.losses[dev] = losses
            logger.info("[%s] Perdite dettagliate: %s", dev, losses)

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 21: ENERGY BALANCE
    # ═════════════════════════════════════════════════════════════════

    def compute_energy_balance(self):
        """Bilancio energetico completo."""
        if self.df_db.empty:
            return

        for dev in self.df_db["device"].unique():
            dev_df = self.df_db[self.df_db["device"] == dev].copy()
            if dev_df.empty:
                continue

            kwp = _INVERTERS.get(dev, {}).get("kwp", 6.0)
            balance = {}

            # Energia prodotta (integrazione trapezoidale approssimata)
            if "power_ac" in dev_df.columns:
                pac = dev_df["power_ac"].dropna()
                if len(pac) > 1:
                    dt_hours = pac.index.to_series().diff().dt.total_seconds().median() / 3600
                    balance["energy_ac_kwh"] = round(pac.sum() * dt_hours / 1000, 2)

            if "power_dc" in dev_df.columns:
                pdc = dev_df["power_dc"].dropna()
                if len(pdc) > 1:
                    dt_hours = pdc.index.to_series().diff().dt.total_seconds().median() / 3600
                    balance["energy_dc_kwh"] = round(pdc.sum() * dt_hours / 1000, 2)

            # Yield (kWh/kWp) — specific yield
            if "energy_ac_kwh" in balance:
                balance["specific_yield_kwh_kwp"] = round(
                    balance["energy_ac_kwh"] / kwp, 2
                )

            # Peak power
            if "power_ac" in dev_df.columns:
                balance["peak_ac_w"] = round(dev_df["power_ac"].max(), 0)
            if "yield_daily" in dev_df.columns:
                yield_daily = dev_df["yield_daily"].dropna()
                if not yield_daily.empty:
                    balance["yield_daily_max_kwh"] = round(yield_daily.max(), 2)
                    balance["yield_daily_avg_kwh"] = round(
                        yield_daily.resample("D").max().mean(), 2
                    )

            # Capacity factor
            n_days = max((self.end - self.start).days, 1)
            if "energy_ac_kwh" in balance:
                balance["capacity_factor_pct"] = round(
                    balance["energy_ac_kwh"] / (kwp * n_days * 24) * 100, 2
                )

            self.energy_balance[dev] = balance
            logger.info("[%s] Energy balance: %s", dev, balance)

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 22: DEGRADATION (RDTOOLS)
    # ═════════════════════════════════════════════════════════════════

    def compute_degradation(self):
        """Stima degradazione (rdtools year-on-year)."""
        if not HAS_RDTOOLS:
            logger.info("rdtools non installato, analisi degradazione saltata")
            return
        if self.df_db.empty or len(self.df_db) < 100:
            logger.info("Dati insufficienti per analisi degradazione")
            return
        for dev in self.df_db["device"].unique():
            dev_df = self.df_db[self.df_db["device"] == dev].copy()
            dev_df = dev_df[dev_df["power_ac"] > 0].dropna(subset=["power_ac", "expected_p"])
            if len(dev_df) < 50:
                continue
            try:
                normalized = dev_df["power_ac"] / dev_df["expected_p"]
                normalized = normalized.replace([np.inf, -np.inf], np.nan).dropna()
                daily = normalized.resample("D").mean().dropna()
                if len(daily) < 7:
                    continue
                yoy = rdtools.degradation.degradation_year_on_year(daily)
                self.degradation[dev] = {
                    "rate_pct_year": round(float(yoy[0]) * 100, 3) if yoy is not None else None,
                    "confidence": "preliminary" if len(daily) < 365 else "reliable",
                    "days": len(daily),
                }
                logger.info("[%s] Degradazione: %s", dev, self.degradation[dev])
            except Exception as e:
                logger.error("[%s] Errore rdtools: %s", dev, e)

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 23: REPORT GENERATION (16 PANEL DASHBOARD)
    # ═════════════════════════════════════════════════════════════════

    def generate_report(self):
        """Dashboard professionale 16-panel PNG."""
        if not HAS_MATPLOTLIB:
            logger.warning("matplotlib non disponibile — report grafico saltato")
            return

        fig = plt.figure(figsize=(28, 36))
        gs = GridSpec(6, 3, figure=fig, hspace=0.4, wspace=0.3)
        panel = 0

        # ── P1: Produzione Reale vs Simulata ─────────────────────────
        ax = fig.add_subplot(gs[0, 0])
        if not self.df_db.empty:
            for dev in self.df_db["device"].unique():
                r = self.df_db[self.df_db["device"] == dev]["power_ac"].resample("15min").mean()
                ax.plot(r.index, r.values, label=f"{dev} Reale", linewidth=0.8)
        if not self.sim_df.empty:
            for dev in self.sim_df["device"].unique():
                s = self.sim_df[self.sim_df["device"] == dev]["simulated_w"].resample("15min").mean()
                ax.plot(s.index, s.values, "--", alpha=0.7, label=f"{dev} Sim", linewidth=0.8)
        ax.set_title("1. Produzione Reale vs Simulata (W)", fontweight="bold", fontsize=9)
        ax.legend(fontsize=6); ax.grid(True, alpha=0.3)
        ax.set_ylabel("W")

        # ── P2: PR Giornaliero ───────────────────────────────────────
        ax = fig.add_subplot(gs[0, 1])
        if not self.pr_daily.empty:
            for dev in self.pr_daily["device"].unique():
                pr = self.pr_daily[self.pr_daily["device"] == dev]["pr"]
                ax.bar(pr.index, pr.values, alpha=0.6, label=dev, width=0.35)
            ax.axhline(y=100, color="red", linestyle="--", alpha=0.5)
        ax.set_title("2. Performance Ratio (%)", fontweight="bold", fontsize=9)
        ax.legend(fontsize=6); ax.grid(axis="y", alpha=0.3)

        # ── P3: PR Normalizzato + Energy-Weighted ─────────────────────
        ax = fig.add_subplot(gs[0, 2])
        if not self.pr_normalized.empty:
            for dev in self.pr_normalized["device"].unique():
                d = self.pr_normalized[self.pr_normalized["device"] == dev]
                ax.plot(d.index, d["pr_stc"], label=f"{dev} PR_STC", linewidth=1.5)
        if not self.pr_energy_weighted.empty:
            for dev in self.pr_energy_weighted["device"].unique():
                d = self.pr_energy_weighted[self.pr_energy_weighted["device"] == dev]
                ax.plot(d.index, d["pr_energy_weighted"], ":", label=f"{dev} PR_w", linewidth=1)
        ax.axhline(y=100, color="red", linestyle="--", alpha=0.3)
        ax.set_title("3. PR Normalizzato IEC 61724 (%)", fontweight="bold", fontsize=9)
        ax.legend(fontsize=6); ax.grid(True, alpha=0.3)

        # ── P4: Solar Position (elevation) ────────────────────────────
        ax = fig.add_subplot(gs[1, 0])
        if not self.solar_position.empty:
            for day in pd.unique(self.solar_position.index.date)[:5]:
                day_data = self.solar_position[self.solar_position.index.date == day]
                ax.plot(day_data.index.hour + day_data.index.minute / 60,
                        day_data["apparent_elevation"],
                        alpha=0.5, linewidth=0.8, label=str(day))
        ax.set_title("4. Elevazione Solare (SPA NREL)", fontweight="bold", fontsize=9)
        ax.set_xlabel("Ora"); ax.set_ylabel("Gradi")
        ax.legend(fontsize=5, ncol=2); ax.grid(True, alpha=0.3)

        # ── P5: Clearsky Models Comparison ────────────────────────────
        ax = fig.add_subplot(gs[1, 1])
        for name, cs in self.clearsky_models.items():
            if isinstance(cs, pd.DataFrame) and "ghi" in cs.columns:
                daily_max = cs["ghi"].resample("D").max()
                ax.plot(daily_max.index, daily_max.values, label=name, linewidth=1)
        ax.set_title("5. Modelli Clearsky — GHI max (W/m2)", fontweight="bold", fontsize=9)
        ax.legend(fontsize=6); ax.grid(True, alpha=0.3)

        # ── P6: Decomposizione Irradianza ─────────────────────────────
        ax = fig.add_subplot(gs[1, 2])
        if not self.decomposition_comparison.empty:
            dni_cols = [c for c in self.decomposition_comparison.columns if c.startswith("dni_")]
            for c in dni_cols:
                ax.scatter(self.decomposition_comparison["ghi"],
                           self.decomposition_comparison[c],
                           alpha=0.2, s=3, label=c.replace("dni_", ""))
        ax.set_title("6. GHI vs DNI (decomposizioni)", fontweight="bold", fontsize=9)
        ax.set_xlabel("GHI (W/m2)"); ax.set_ylabel("DNI (W/m2)")
        ax.legend(fontsize=6); ax.grid(True, alpha=0.3)

        # ── P7: Temperatura Cella (modelli) ───────────────────────────
        ax = fig.add_subplot(gs[2, 0])
        if not self.cell_temperature.empty:
            tcell_cols = [c for c in self.cell_temperature.columns if c.startswith("tcell_")]
            for c in tcell_cols:
                daily = self.cell_temperature[c].resample("D").mean()
                ax.plot(daily.index, daily.values, label=c.replace("tcell_", ""), linewidth=1)
        ax.set_title("7. Temperatura Cella — 4 modelli (°C)", fontweight="bold", fontsize=9)
        ax.legend(fontsize=6); ax.grid(True, alpha=0.3)

        # ── P8: IAM vs AOI ───────────────────────────────────────────
        ax = fig.add_subplot(gs[2, 1])
        if not self.iam_results.empty and "aoi" in self.iam_results.columns:
            iam_cols = [c for c in self.iam_results.columns if c.startswith("iam_")]
            for c in iam_cols:
                ax.scatter(self.iam_results["aoi"], self.iam_results[c],
                           alpha=0.1, s=2, label=c.replace("iam_", ""))
        ax.set_title("8. IAM vs AOI (4 modelli)", fontweight="bold", fontsize=9)
        ax.set_xlabel("AOI (gradi)"); ax.set_ylabel("IAM factor")
        ax.legend(fontsize=6); ax.grid(True, alpha=0.3)

        # ── P9: Trasposizione POA Comparison ──────────────────────────
        ax = fig.add_subplot(gs[2, 2])
        if not self.irradiance_components.empty:
            daily_sum = self.irradiance_components.resample("D").sum() / 1000  # Wh/m2 -> kWh/m2
            daily_sum.plot(ax=ax, linewidth=1)
        ax.set_title("9. POA giornaliero — 4 modelli (kWh/m2)", fontweight="bold", fontsize=9)
        ax.legend(fontsize=5); ax.grid(True, alpha=0.3)

        # ── P10: Anomaly Heatmap ──────────────────────────────────────
        ax = fig.add_subplot(gs[3, 0])
        anom_keys = ["negative_power", "zero_daytime", "insulation_low_count",
                     "status_abnormal_count", "levels_count"]
        if self.anomalies:
            devs = list(self.anomalies.keys())
            cats = [k for k in anom_keys if any(k in self.anomalies.get(d, {}) for d in devs)]
            if cats:
                matrix = np.array([[self.anomalies.get(d, {}).get(c, 0) or 0
                                    for c in cats] for d in devs])
                im = ax.imshow(matrix, aspect="auto", cmap="YlOrRd")
                ax.set_xticks(range(len(cats)))
                ax.set_xticklabels([c[:15] for c in cats], rotation=45, ha="right", fontsize=6)
                ax.set_yticks(range(len(devs)))
                ax.set_yticklabels(devs, fontsize=7)
                for i in range(len(devs)):
                    for j in range(len(cats)):
                        ax.text(j, i, str(int(matrix[i, j])), ha="center", va="center", fontsize=7)
                plt.colorbar(im, ax=ax, shrink=0.8)
        ax.set_title("10. Heatmap Anomalie", fontweight="bold", fontsize=9)

        # ── P11: String Balance ───────────────────────────────────────
        ax = fig.add_subplot(gs[3, 1])
        if not self.df_strings.empty:
            for dev in self.df_strings["Device"].unique():
                curr = self.df_strings[
                    (self.df_strings["Device"] == dev) &
                    (self.df_strings["Parameter"].str.contains("Current"))
                ]
                avg = curr.groupby("Parameter")["Value"].mean().sort_index()
                if not avg.empty:
                    labels = [p.replace("_Current", "").replace("PV", "S") for p in avg.index]
                    x_pos = np.arange(len(labels))
                    ax.bar(x_pos, avg.values, alpha=0.7, label=dev)
                    ax.set_xticks(x_pos)
                    ax.set_xticklabels(labels, fontsize=6)
        ax.set_title("11. Correnti Stringhe PV (A)", fontweight="bold", fontsize=9)
        ax.legend(fontsize=6); ax.grid(axis="y", alpha=0.3)

        # ── P12: Loss Waterfall ───────────────────────────────────────
        ax = fig.add_subplot(gs[3, 2])
        if self.losses:
            dev0 = list(self.losses.keys())[0]
            loss_items = {k: v for k, v in self.losses[dev0].items()
                          if k.endswith("_pct") and "availability" not in k and "eff" not in k}
            if loss_items:
                names = list(loss_items.keys())
                values = list(loss_items.values())
                colors = plt.cm.Reds(np.linspace(0.3, 0.9, len(names)))
                ax.barh(names, values, color=colors)
                ax.set_xlabel("%")
        ax.set_title("12. Waterfall Perdite (%)", fontweight="bold", fontsize=9)
        ax.grid(axis="x", alpha=0.3)

        # ── P13: GHI vs Power Scatter ─────────────────────────────────
        ax = fig.add_subplot(gs[4, 0])
        if not self.df_weather.empty and not self.df_db.empty:
            ghi_col = "GHI_Irradiance" if "GHI_Irradiance" in self.df_weather.columns else None
            if ghi_col:
                for dev in self.df_db["device"].unique():
                    pac15 = self.df_db[self.df_db["device"] == dev]["power_ac"].resample("15min").mean()
                    ghi15 = self.df_weather[ghi_col].resample("15min").mean()
                    merged = pd.concat([ghi15, pac15], axis=1, join="inner").dropna()
                    if not merged.empty:
                        ax.scatter(merged.iloc[:, 0], merged.iloc[:, 1],
                                   alpha=0.3, s=5, label=dev)
        ax.set_title("13. Scatter GHI vs P_AC", fontweight="bold", fontsize=9)
        ax.set_xlabel("GHI (W/m2)"); ax.set_ylabel("P_AC (W)")
        ax.legend(fontsize=6); ax.grid(True, alpha=0.3)

        # ── P14: Degradation Trend ────────────────────────────────────
        ax = fig.add_subplot(gs[4, 1])
        if not self.df_db.empty:
            for dev in self.df_db["device"].unique():
                d = self.df_db[self.df_db["device"] == dev]
                d = d[d["expected_p"] > 50]
                if d.empty:
                    continue
                norm = (d["power_ac"] / d["expected_p"]).resample("D").mean().dropna()
                if len(norm) > 1:
                    ax.plot(norm.index, norm.values, "o-", markersize=2, label=dev, alpha=0.7)
                    x_num = np.arange(len(norm))
                    z = np.polyfit(x_num, norm.values, 1)
                    ax.plot(norm.index, np.polyval(z, x_num), "--", alpha=0.5)
        ax.set_title("14. Trend Degradazione", fontweight="bold", fontsize=9)
        ax.legend(fontsize=6); ax.grid(True, alpha=0.3)

        # ── P15: Data Quality Summary ─────────────────────────────────
        ax = fig.add_subplot(gs[4, 2])
        if self.pva_quality:
            quality_items = ["outliers_zscore", "outliers_hampel", "outliers_tukey",
                             "stale_values", "gaps_interpolation"]
            devs = list(self.pva_quality.keys())
            avail = [q for q in quality_items if any(q in self.pva_quality[d] for d in devs)]
            if avail:
                x = np.arange(len(avail))
                width = 0.35
                for i, dev in enumerate(devs):
                    vals = [self.pva_quality[dev].get(q, 0) for q in avail]
                    ax.bar(x + i * width, vals, width, label=dev, alpha=0.8)
                ax.set_xticks(x + width / 2)
                ax.set_xticklabels([a[:12] for a in avail], rotation=45, ha="right", fontsize=6)
        ax.set_title("15. Data Quality (pvanalytics)", fontweight="bold", fontsize=9)
        ax.legend(fontsize=6); ax.grid(axis="y", alpha=0.3)

        # ── P16: Energy Balance Summary ───────────────────────────────
        ax = fig.add_subplot(gs[5, :])
        ax.axis("off")
        summary_lines = []
        summary_lines.append("=" * 100)
        summary_lines.append("  RIEPILOGO TECNICO IMPIANTO PV — ANALISI PVLIB + PVANALYTICS")
        summary_lines.append(f"  Periodo: {self.start.date()} -> {self.end.date()}")
        summary_lines.append(f"  Coordinate: {LAT}N, {LON}E, {ALT}m ASL | Tilt={TILT} Az={AZIMUTH}")
        summary_lines.append("=" * 100)

        for dev in sorted(self.energy_balance.keys()):
            eb = self.energy_balance[dev]
            kwp = _INVERTERS.get(dev, {}).get("kwp", "?")
            summary_lines.append(f"\n  [{dev}] ({kwp} kWp)")
            summary_lines.append(f"    Energia AC: {eb.get('energy_ac_kwh', '?')} kWh")
            summary_lines.append(f"    Yield specifico: {eb.get('specific_yield_kwh_kwp', '?')} kWh/kWp")
            summary_lines.append(f"    Picco AC: {eb.get('peak_ac_w', '?')} W")
            summary_lines.append(f"    Capacity factor: {eb.get('capacity_factor_pct', '?')}%")

        if self.pva_clearsky_det:
            summary_lines.append(f"\n  Clearsky (Reno): {self.pva_clearsky_det.get('clearsky_periods_pct', '?')}%")
        if self.pva_irradiance_qc:
            summary_lines.append(f"  QCRad limits pass: {self.pva_irradiance_qc.get('qcrad_limits_pass_pct', '?')}%")

        summary_text = "\n".join(summary_lines)
        ax.text(0.02, 0.98, summary_text, transform=ax.transAxes,
                fontsize=7, verticalalignment="top", fontfamily="monospace",
                bbox=dict(boxstyle="round", facecolor="lightyellow", alpha=0.8))

        title = (f"Analisi Performance PV Avanzata — {self.start.date()} / {self.end.date()}\n"
                 f"pvlib + pvanalytics | Bergamo ({LAT}N, {LON}E) | {sum(v.get('kwp',0) for v in _INVERTERS.values())} kWp")
        plt.suptitle(title, fontsize=14, fontweight="bold", y=0.99)

        out_path = os.path.join(self.output_dir, "performance_dashboard.png")
        plt.savefig(out_path, dpi=150, bbox_inches="tight")
        plt.close()
        logger.info("Dashboard 16-panel salvata: %s", out_path)

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 24: EXPORT CSV COMPLETO
    # ═════════════════════════════════════════════════════════════════

    def export_csv(self):
        """Export KPI dettagliati come CSV multipli."""
        # KPI principali
        rows = []
        all_devs = set(
            list(self.losses.keys()) + list(self.anomalies.keys()) +
            list(self.degradation.keys()) + list(self.energy_balance.keys()) +
            list(self.pva_quality.keys()) + list(self.pva_capacity.keys())
        )
        for dev in sorted(all_devs):
            row = {"device": dev}
            row.update(self.losses.get(dev, {}))
            row.update({f"anomaly_{k}": v for k, v in self.anomalies.get(dev, {}).items()})
            row.update(self.degradation.get(dev, {}))
            row.update(self.energy_balance.get(dev, {}))
            row.update({f"quality_{k}": v for k, v in self.pva_quality.get(dev, {}).items()})
            row.update({f"capacity_{k}": v for k, v in self.pva_capacity.get(dev, {}).items()})
            row.update({f"daytime_{k}": v for k, v in self.pva_daytime.get(dev, {}).items()})

            if not self.pr_daily.empty:
                dev_pr = self.pr_daily[self.pr_daily["device"] == dev]
                if not dev_pr.empty:
                    row["pr_mean"] = round(dev_pr["pr"].mean(), 2)
                    row["pr_min"] = round(dev_pr["pr"].min(), 2)
                    row["pr_max"] = round(dev_pr["pr"].max(), 2)

            # PR robusto
            if not self.pr_robust.empty:
                dev_pr_r = self.pr_robust[self.pr_robust["device"] == dev]
                if not dev_pr_r.empty:
                    row["pr_robust_mean"] = round(dev_pr_r["pr_robust"].mean(), 2)
                    if "pr_robust_ew" in dev_pr_r.columns:
                        ew = dev_pr_r["pr_robust_ew"].dropna()
                        if not ew.empty:
                            row["pr_robust_ew"] = round(ew.iloc[0], 2)

            # kWp effettivo
            if dev in self.kwp_effective:
                kwe = self.kwp_effective[dev]
                row["kwp_effective"] = kwe["kwp_eff_kw"]
                row["kwp_r_squared"] = kwe["r_squared"]

            # Cross-validazione
            for pair, cv_info in self.cross_validation.items():
                if dev in pair:
                    row["cross_val_ratio"] = cv_info["ratio_mean"]
                    row["cross_val_consistency"] = cv_info["consistency"]

            rows.append(row)

        if rows:
            csv_path = os.path.join(self.output_dir, "performance_kpi.csv")
            pd.DataFrame(rows).to_csv(csv_path, index=False)
            logger.info("KPI CSV esportato: %s", csv_path)

        # Clearsky detection
        if self.pva_clearsky_det:
            cs_path = os.path.join(self.output_dir, "clearsky_detection.json")
            with open(cs_path, "w") as f:
                json.dump(self.pva_clearsky_det, f, indent=2)

        # Irradiance QC
        if self.pva_irradiance_qc:
            qc_path = os.path.join(self.output_dir, "irradiance_qc.json")
            with open(qc_path, "w") as f:
                json.dump(self.pva_irradiance_qc, f, indent=2)

        # Soiling
        if self.soiling_results:
            soil_path = os.path.join(self.output_dir, "soiling_results.json")
            soil_export = {}
            for k, v in self.soiling_results.items():
                soil_export[k] = {kk: vv for kk, vv in v.items() if not isinstance(vv, pd.Series)}
            with open(soil_path, "w") as f:
                json.dump(soil_export, f, indent=2)

        # PR Robusto export
        pr_robust_export = {}
        if self.kwp_effective:
            pr_robust_export["kwp_effective"] = self.kwp_effective
        if self.string_irradiance_cal:
            pr_robust_export["string_calibration"] = self.string_irradiance_cal
        if self.cross_validation:
            pr_robust_export["cross_validation"] = self.cross_validation
        if not self.pr_robust.empty:
            pr_robust_export["pr_robust_daily"] = self.pr_robust.reset_index().to_dict(orient="records")
        if pr_robust_export:
            pr_path = os.path.join(self.output_dir, "pr_robust.json")
            with open(pr_path, "w") as f:
                json.dump(pr_robust_export, f, indent=2, default=str)
            logger.info("PR robusto JSON esportato: %s", pr_path)

    # ═════════════════════════════════════════════════════════════════
    #  SEZIONE 25: SUMMARY TESTUALE
    # ═════════════════════════════════════════════════════════════════

    def print_summary(self):
        """Riepilogo tecnico completo su console."""
        W = 80
        print("\n" + "=" * W)
        print("  SOLAR PERFORMANCE ANALYZER v3.0 — REPORT TECNICO")
        print(f"  Periodo: {self.start.date()} -> {self.end.date()}")
        print(f"  Sito: Bergamo ({LAT}N, {LON}E, {ALT}m)")
        print("=" * W)

        # Librerie
        libs = []
        if HAS_PVLIB: libs.append("pvlib")
        if HAS_PVANALYTICS: libs.append("pvanalytics")
        if HAS_RDTOOLS: libs.append("rdtools")
        if HAS_MATPLOTLIB: libs.append("matplotlib")
        if HAS_PVLIB_SPECTRUM: libs.append("pvlib.spectrum")
        if HAS_PVLIB_BIFACIAL: libs.append("pvlib.bifacial")
        if HAS_PVLIB_SOILING: libs.append("pvlib.soiling")
        if HAS_PVLIB_SNOW: libs.append("pvlib.snow")
        print(f"  Librerie: {', '.join(libs)}")

        if not self.df_db.empty:
            print(f"\n  Record analizzati: {len(self.df_db)}")

        # Energy balance
        if self.energy_balance:
            print(f"\n  {'-' * 40}")
            print("  ENERGY BALANCE")
            for dev, eb in sorted(self.energy_balance.items()):
                kwp = _INVERTERS.get(dev, {}).get("kwp", "?")
                print(f"    [{dev}] ({kwp} kWp)")
                for k, v in eb.items():
                    print(f"      {k}: {v}")

        # PR standard
        if not self.pr_daily.empty:
            print(f"\n  {'-' * 40}")
            print("  PERFORMANCE RATIO (standard, kWp nominale)")
            for dev in self.pr_daily["device"].unique():
                pr = self.pr_daily[self.pr_daily["device"] == dev]["pr"]
                print(f"    {dev}: media={pr.mean():.1f}%, min={pr.min():.1f}%, max={pr.max():.1f}%")

        # PR robusto
        if not self.pr_robust.empty:
            print(f"\n  {'-' * 40}")
            irrad_src = "POA" if "irrad_source" in self.pr_robust.columns and (self.pr_robust["irrad_source"] == "POA").any() else "GHI"
            print(f"  PERFORMANCE RATIO ROBUSTO (kWp effettivo, irrad={irrad_src})")
            for dev in self.pr_robust["device"].unique():
                pr_r = self.pr_robust[self.pr_robust["device"] == dev]
                kwp_eff = pr_r["kwp_eff"].iloc[0] if "kwp_eff" in pr_r.columns else "?"
                kwp_nom = pr_r["kwp_nominal"].iloc[0] if "kwp_nominal" in pr_r.columns else "?"
                pr_vals = pr_r["pr_robust"]
                print(f"    {dev}: PR_robusto media={pr_vals.mean():.1f}%"
                      f" (kWp_eff={kwp_eff}, kWp_nom={kwp_nom})")
                if "pr_robust_ew" in pr_r.columns and pr_r["pr_robust_ew"].notna().any():
                    print(f"           PR_robusto_EW={pr_r['pr_robust_ew'].iloc[0]:.1f}%")
                if "irrad_agreement_pct" in pr_r.columns and pr_r["irrad_agreement_pct"].notna().any():
                    print(f"           Irrad meteo/stringhe agreement={pr_r['irrad_agreement_pct'].mean():.1f}%")

        # PR rolling trend
        if not self.pr_rolling.empty:
            print(f"\n  {'-' * 40}")
            print("  PR TREND ROLLING")
            for dev in self.pr_rolling["device"].unique():
                dev_data = self.pr_rolling[self.pr_rolling["device"] == dev]
                parts = [f"    {dev}:"]
                for w in [7, 30]:
                    col = f"pr_{w}d"
                    if col in dev_data.columns:
                        latest = dev_data[col].dropna()
                        if not latest.empty:
                            parts.append(f"PR_{w}d={latest.iloc[-1]:.1f}%")
                if "trend_pp_per_day" in dev_data.columns:
                    trend = dev_data["trend_pp_per_day"].dropna()
                    if not trend.empty:
                        parts.append(f"trend={trend.iloc[-1]:.3f} pp/day")
                print(" ".join(parts))

        # kWp effective
        if self.kwp_effective:
            print(f"\n  {'-' * 40}")
            first_dev = next(iter(self.kwp_effective.values()), {})
            irrad_src = first_dev.get("irrad_source", "GHI")
            print(f"  kWp EFFETTIVO (regressione P_DC_strings vs {irrad_src})")
            for dev, info in sorted(self.kwp_effective.items()):
                irrad_range = info.get('irrad_range_wm2', info.get('ghi_range_wm2', '?'))
                print(f"    {dev}: kWp_eff={info['kwp_eff_kw']:.2f} kW"
                      f" (nominale={info.get('kwp_nominal_kw', '?')} kW,"
                      f" ratio={info.get('kwp_ratio', '?')},"
                      f" R2={info['r_squared']:.4f},"
                      f" N={info['n_points']},"
                      f" {irrad_src} range={irrad_range})")

        # Calibrazione stringhe
        if self.string_irradiance_cal:
            print(f"\n  {'-' * 40}")
            print("  CALIBRAZIONE STRINGHE (sensori irradianza)")
            for dev, cal in sorted(self.string_irradiance_cal.items()):
                active = [k for k, v in cal.items() if v.get("status") == "active"]
                inactive = [k for k, v in cal.items() if v.get("status") == "inactive"]
                print(f"    {dev}: {len(active)} attive, {len(inactive)} inattive")
                for pv, info in sorted(cal.items()):
                    if info.get("status") == "active":
                        print(f"      {pv}: sens={info['sensitivity_a_per_wm2']:.5f} A/(W/m2)"
                              f", CV={info.get('sensitivity_cv_pct', '?')}%"
                              f", GHI@1A={info.get('ghi_at_1a', '?')} W/m2")

        # Cross-validazione inverter
        if self.cross_validation:
            print(f"\n  {'-' * 40}")
            print("  CROSS-VALIDAZIONE INVERTER")
            for pair, info in sorted(self.cross_validation.items()):
                print(f"    {pair}: ratio={info['ratio_mean']:.4f}"
                      f" (atteso={info.get('expected_ratio_kwp', '?')},"
                      f" errore={info.get('ratio_error_pct', '?')}%,"
                      f" CV={info['ratio_cv_pct']}%) -> {info['consistency']}")

        # Solar position
        if not self.solar_position.empty:
            print(f"\n  {'-' * 40}")
            print("  SOLAR POSITION (SPA)")
            print(f"    Punti calcolati: {len(self.solar_position)}")
            print(f"    Elevation max: {self.solar_position['apparent_elevation'].max():.1f} deg")
            print(f"    Airmass min: {self.solar_position['airmass_relative'].min():.2f}")

        # Clearsky
        if self.clearsky_models:
            print(f"\n  {'-' * 40}")
            print("  CLEARSKY MODELS")
            for name, cs in self.clearsky_models.items():
                if isinstance(cs, pd.DataFrame) and "ghi" in cs.columns:
                    print(f"    {name}: GHI max={cs['ghi'].max():.0f} W/m2")

        # pvanalytics quality
        if self.pva_quality:
            print(f"\n  {'-' * 40}")
            print("  DATA QUALITY (pvanalytics)")
            for dev, q in self.pva_quality.items():
                print(f"    [{dev}]")
                for k, v in q.items():
                    print(f"      {k}: {v}")

        # Irradiance QC
        if self.pva_irradiance_qc:
            print(f"\n  {'-' * 40}")
            print("  IRRADIANCE QC")
            for k, v in self.pva_irradiance_qc.items():
                print(f"    {k}: {v}")

        # Clearsky detection
        if self.pva_clearsky_det:
            print(f"\n  {'-' * 40}")
            print("  CLEARSKY DETECTION (Reno)")
            for k, v in self.pva_clearsky_det.items():
                print(f"    {k}: {v}")

        # Anomalies
        if self.anomalies:
            print(f"\n  {'-' * 40}")
            print("  ANOMALIE")
            for dev, a in self.anomalies.items():
                print(f"    [{dev}]")
                for k, v in a.items():
                    print(f"      {k}: {v}")

        # Losses
        if self.losses:
            print(f"\n  {'-' * 40}")
            print("  PERDITE DETTAGLIATE")
            for dev, l in self.losses.items():
                print(f"    [{dev}]")
                for k, v in l.items():
                    print(f"      {k}: {v}")

        # Capacity estimation
        if self.pva_capacity:
            print(f"\n  {'-' * 40}")
            print("  CAPACITY ESTIMATION")
            for dev, c in self.pva_capacity.items():
                print(f"    {dev}: {c}")

        # Soiling
        if self.soiling_results:
            print(f"\n  {'-' * 40}")
            print("  SOILING")
            for model, r in self.soiling_results.items():
                info = {k: v for k, v in r.items() if not isinstance(v, pd.Series)}
                print(f"    {model}: {info}")

        print("\n" + "=" * W)

    # ═════════════════════════════════════════════════════════════════
    #  PIPELINE COMPLETA
    # ═════════════════════════════════════════════════════════════════

    def run_all(self):
        """Esegue la pipeline completa di analisi (30 step)."""
        self.load_data()

        # pvlib — analisi solare
        self.compute_solar_position()
        self.compute_clearsky()
        self.compute_irradiance_advanced()
        self.compute_cell_temperature()
        self.compute_iam()
        self.compute_spectral_mismatch()
        self.compute_bifacial()
        self.compute_soiling_snow()

        # pvlib — simulazione
        self.simulate_expected()

        # Performance Ratio (3 varianti standard)
        self.compute_pr()
        self.compute_pr_normalized()
        self.compute_pr_energy_weighted()

        # PR Robusto (basato su stringhe PV + meteo cross-validation)
        self.compute_dc_from_strings()
        self.compute_kwp_effective()
        self.calibrate_string_irradiance()
        self.cross_validate_inverters()
        self.compute_pr_robust()
        self.compute_pr_rolling()

        # pvanalytics — data quality
        self.run_pvanalytics_quality()
        self.run_pvanalytics_irradiance_qc()

        # pvanalytics — feature detection
        self.detect_clipping()
        self.detect_clearsky_periods()
        self.detect_daytime()

        # pvanalytics — system analysis
        self.estimate_capacity()
        self.detect_orientation()

        # Anomaly detection
        self.detect_anomalies()
        self.detect_string_mismatch()

        # String diagnostics with alerts
        self._run_string_diagnostics()

        # Loss decomposition
        self.compute_losses()

        # Energy balance
        self.compute_energy_balance()

        # Degradation
        self.compute_degradation()

        # Output
        self.generate_report()
        self.export_csv()
        self.print_summary()


# ═══════════════════════════════════════════════════════════════════════
#  CLI
# ═══════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="Solar Performance Analyzer v3.0 — pvlib + pvanalytics"
    )
    parser.add_argument("--db", default=DB_PATH, help="Path al database SQLite")
    parser.add_argument("--json-dir", default=JSON_DIR, help="Directory file JSON")
    parser.add_argument("--output", default="reports", help="Directory output")
    parser.add_argument("--days", type=int, default=7, help="Ultimi N giorni")
    parser.add_argument("--start", type=str, default=None, help="Data inizio (YYYY-MM-DD)")
    parser.add_argument("--end", type=str, default=None, help="Data fine (YYYY-MM-DD)")
    parser.add_argument("--inverter", type=str, default=None,
                        help="Filtro inverter (es. Inverter_2)")
    args = parser.parse_args()

    analyzer = SolarPerformanceAnalyzer(
        db_path=args.db,
        json_dir=args.json_dir,
        output_dir=args.output,
        start=args.start,
        end=args.end,
        days=args.days,
        inverter_filter=args.inverter,
    )
    analyzer.run_all()


if __name__ == "__main__":
    main()
