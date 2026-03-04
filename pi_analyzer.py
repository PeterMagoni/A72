#!/usr/bin/env python3
"""
corna_monitoring Pi Analyzer — Analisi media per Raspberry Pi 3B+ (1GB RAM).

Legge i file JSON prodotti da pi_monitor.py e calcola:
  - P_DC dalle stringhe PV (V * I per ogni stringa)
  - POA irradianza (fallback Liu-Jordan, no pvlib)
  - kWp effettivo da regressione P_DC vs irradianza
  - PR robusto (Performance Ratio basato su kWp effettivo)
  - PR rolling (7/30 giorni) con trend
  - Diagnostica stringhe (imbalance, baseline sensitivity)
  - Alert WhatsApp per anomalie

Nessun pvlib, nessun scipy, nessun SQLite, nessun matplotlib.
Consumo RAM: ~100-200 MB (stream processing, mai tutti i JSON in RAM).

Uso:
    python pi_analyzer.py                    # ultimi 7 giorni
    python pi_analyzer.py --days 30          # ultimi 30 giorni
    python pi_analyzer.py --date 2026-02-09  # giorno specifico
    python pi_analyzer.py --alert            # abilita WhatsApp
"""

import argparse
import json
import logging
import math
import os
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv

# ── Config ──────────────────────────────────────────────────────────

load_dotenv()

_CFG_PATH = Path(__file__).parent / "config.yaml"
_CFG = {}
if _CFG_PATH.exists():
    with open(_CFG_PATH, encoding="utf-8") as f:
        _CFG = yaml.safe_load(f) or {}

_PLANT = _CFG.get("plant", {})
LAT = _PLANT.get("latitude", 45.6983)
LON = _PLANT.get("longitude", 9.6773)
TILT = _PLANT.get("tilt", 30)
AZIMUTH = _PLANT.get("azimuth", 180)

_INVERTERS = _CFG.get("inverters", {})
_THRESH = _CFG.get("thresholds", {})
SENTINEL_MAX = _THRESH.get("sentinel_current_max", 25.0)
STRING_IMBALANCE_PCT = _THRESH.get("string_imbalance", 0.20)
SENSITIVITY_DECLINE_PCT = _THRESH.get("string_sensitivity_decline_pct", 10.0)
SENSITIVITY_ZSCORE = _THRESH.get("string_sensitivity_zscore", 2.0)
MIN_GHI_DAYTIME = _THRESH.get("min_ghi_daytime", 50)

_STORAGE = _CFG.get("storage", {})
JSON_DIR = _STORAGE.get("json_dir", "letture")

WA_PHONE = os.environ.get("WA_PHONE", "")
WA_API_KEY = os.environ.get("WA_API_KEY", "")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("pi_analyzer")


# ── WhatsApp ────────────────────────────────────────────────────────

def send_whatsapp(text: str):
    if not WA_PHONE or not WA_API_KEY or "XXXXXX" in WA_API_KEY:
        return
    try:
        text_enc = requests.utils.quote(text)
        url = (f"https://api.callmebot.com/whatsapp.php?"
               f"phone={WA_PHONE}&text={text_enc}&apikey={WA_API_KEY}")
        requests.get(url, timeout=10)
        log.info("WhatsApp: %s", text[:60])
    except Exception as e:
        log.warning("WhatsApp error: %s", e)


# ── JSON Stream Reader ──────────────────────────────────────────────

def iter_json_files(days: int, target_date: str | None = None) -> list[Path]:
    """List JSON files for the given period, sorted by name."""
    json_dir = Path(JSON_DIR)
    if not json_dir.exists():
        log.warning("Directory JSON non trovata: %s", json_dir)
        return []

    if target_date:
        prefix = f"solar_data_{target_date.replace('-', '')}"
        files = sorted(json_dir.glob(f"{prefix}*.json"))
    else:
        cutoff = datetime.now() - timedelta(days=days)
        cutoff_str = cutoff.strftime("%Y%m%d")
        files = sorted(f for f in json_dir.glob("solar_data_*.json")
                        if f.stem >= f"solar_data_{cutoff_str}")

    return files


def stream_records(files: list[Path]):
    """Yield records from JSON files one by one (memory efficient)."""
    for fp in files:
        try:
            with open(fp, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        yield json.loads(line)
                    except json.JSONDecodeError:
                        pass
        except Exception as e:
            log.debug("Error reading %s: %s", fp.name, e)


# ── Data Aggregation (streaming) ────────────────────────────────────

class DataPoint:
    """Aggregated data for one timestamp + device."""
    __slots__ = [
        "timestamp", "device",
        "pv_v", "pv_i",  # dict: PV1..PV8
        "p_ac", "p_dc_modbus", "daily_yield",
        "temp_inv", "insulation", "status",
        "ghi", "temp_amb",
    ]

    def __init__(self, timestamp: str, device: str):
        self.timestamp = timestamp
        self.device = device
        self.pv_v = {}
        self.pv_i = {}
        self.p_ac = None
        self.p_dc_modbus = None
        self.daily_yield = None
        self.temp_inv = None
        self.insulation = None
        self.status = None
        self.ghi = None
        self.temp_amb = None


def aggregate_records(files: list[Path]) -> list[DataPoint]:
    """Stream JSON records and aggregate by (timestamp_minute, device).

    Groups records by minute to handle slight timestamp differences
    within the same polling cycle. Returns sorted list of DataPoints.
    """
    groups: dict[tuple[str, str], DataPoint] = {}

    for rec in stream_records(files):
        ts_raw = rec.get("Timestamp", "")
        dev = rec.get("Device", "")
        param = rec.get("Parameter", "")
        val = rec.get("Value")

        if not ts_raw or not dev or val is None:
            continue

        # Truncate to minute for grouping
        ts_min = ts_raw[:16]  # "2026-02-05T12:30"
        key = (ts_min, dev)

        if key not in groups:
            groups[key] = DataPoint(ts_min, dev)
        dp = groups[key]

        # Map parameters
        if param.startswith("PV") and param.endswith("_Voltage"):
            pv_num = param.replace("_Voltage", "")
            dp.pv_v[pv_num] = float(val)
        elif param.startswith("PV") and param.endswith("_Current"):
            pv_num = param.replace("_Current", "")
            current = float(val)
            # Sentinel filter
            if current > SENTINEL_MAX:
                current = 0.0
            dp.pv_i[pv_num] = current
        elif param == "Active_Power":
            dp.p_ac = float(val)
        elif param == "Input_Power_DC":
            dp.p_dc_modbus = float(val) * 1000  # kW -> W
        elif param == "Daily_Yield":
            dp.daily_yield = float(val)
        elif param == "Internal_Temperature":
            dp.temp_inv = float(val)
        elif param == "Insulation_Resistance":
            dp.insulation = float(val)
        elif param == "Device_Status":
            dp.status = float(val)
        elif param == "GHI_Irradiance":
            dp.ghi = float(val)
        elif param == "Ambient_Temp":
            dp.temp_amb = float(val)

    # Sort by timestamp
    points = sorted(groups.values(), key=lambda p: p.timestamp)
    log.info("Aggregati %d punti da %d file JSON", len(points), len(files))
    return points


# ── P_DC from Strings ───────────────────────────────────────────────

def compute_p_dc(dp: DataPoint) -> float:
    """Compute DC power from PV strings: P_DC = sum(V_i * I_i).

    Strings in the same MPPT share voltage, so each PV has its own V*I.
    """
    p_dc = 0.0
    for pv_key in dp.pv_i:
        v = dp.pv_v.get(pv_key, 0.0)
        i = dp.pv_i.get(pv_key, 0.0)
        if v > 0 and i > 0.1:
            p_dc += v * i
    return p_dc


# ── POA Irradiance (Liu-Jordan fallback, no pvlib) ──────────────────

def compute_poa(ghi: float, timestamp_str: str) -> float:
    """Convert GHI to POA using Liu-Jordan isotropic model.

    Uses Spencer equations for solar position, Erbs for decomposition.
    No external dependencies needed.
    """
    if ghi <= 0:
        return 0.0

    tilt_rad = math.radians(TILT)
    azimuth_rad = math.radians(AZIMUTH)
    lat_rad = math.radians(LAT)
    albedo = 0.2

    # Parse timestamp
    try:
        ts = datetime.fromisoformat(timestamp_str)
    except ValueError:
        return ghi  # fallback to GHI if parsing fails

    doy = ts.timetuple().tm_yday
    hour = ts.hour + ts.minute / 60.0

    # Equation of time & solar declination (Spencer)
    B = math.radians((360.0 / 365.0) * (doy - 81))
    eot = 9.87 * math.sin(2 * B) - 7.53 * math.cos(B) - 1.5 * math.sin(B)
    solar_time = hour + (LON - 15 * 1) / 15.0 + eot / 60.0  # UTC+1

    hour_angle = math.radians(15 * (solar_time - 12))
    declination = math.radians(23.45 * math.sin(math.radians(360.0 / 365.0 * (doy + 284))))

    # Zenith angle
    cos_zen = (math.sin(lat_rad) * math.sin(declination) +
               math.cos(lat_rad) * math.cos(declination) * math.cos(hour_angle))
    cos_zen = max(cos_zen, 0.0)

    if cos_zen < 0.087:  # sun below ~5 deg
        return ghi

    zenith = math.acos(min(cos_zen, 1.0))
    sin_zen = math.sin(zenith)

    # Solar azimuth (from south, positive west)
    if sin_zen > 0:
        sin_az = math.cos(declination) * math.sin(hour_angle) / sin_zen
        cos_az = ((math.sin(declination) - math.sin(lat_rad) * cos_zen) /
                  (math.cos(lat_rad) * sin_zen))
    else:
        sin_az = 0
        cos_az = 0
    solar_az = math.atan2(sin_az, cos_az)  # radians from south
    solar_az_from_north = math.pi + solar_az

    # Erbs decomposition: GHI -> DNI + DHI
    E0 = 1361 * (1 + 0.033 * math.cos(math.radians(360 * doy / 365)))
    kt = min(ghi / (E0 * cos_zen), 1.0) if cos_zen > 0.087 else 0

    if kt <= 0.22:
        kd = 1.0 - 0.09 * kt
    elif kt <= 0.80:
        kd = 0.9511 - 0.1604 * kt + 4.388 * kt**2 - 16.638 * kt**3 + 12.336 * kt**4
    else:
        kd = 0.165

    dhi = ghi * kd
    dni = (ghi - dhi) / cos_zen if cos_zen > 0.087 else 0

    # Angle of incidence on tilted surface
    cos_aoi = (cos_zen * math.cos(tilt_rad) +
               sin_zen * math.sin(tilt_rad) *
               math.cos(solar_az_from_north - azimuth_rad))

    poa_beam = max(dni * cos_aoi, 0)
    poa_diffuse = dhi * (1 + math.cos(tilt_rad)) / 2
    poa_ground = ghi * albedo * (1 - math.cos(tilt_rad)) / 2

    return poa_beam + poa_diffuse + poa_ground


# ── kWp Effective (linear regression, no numpy/scipy) ───────────────

def _linreg(x: list[float], y: list[float]) -> tuple[float, float, float]:
    """Simple linear regression: y = slope*x + intercept.

    Returns (slope, intercept, r_squared). Pure Python, no numpy.
    """
    n = len(x)
    if n < 2:
        return 0.0, 0.0, 0.0

    sum_x = sum(x)
    sum_y = sum(y)
    sum_xy = sum(xi * yi for xi, yi in zip(x, y))
    sum_x2 = sum(xi * xi for xi in x)

    denom = n * sum_x2 - sum_x * sum_x
    if abs(denom) < 1e-12:
        return 0.0, sum_y / n, 0.0

    slope = (n * sum_xy - sum_x * sum_y) / denom
    intercept = (sum_y - slope * sum_x) / n

    # R-squared
    y_mean = sum_y / n
    ss_tot = sum((yi - y_mean) ** 2 for yi in y)
    ss_res = sum((yi - (slope * xi + intercept)) ** 2 for xi, yi in zip(x, y))
    r_squared = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0

    return slope, intercept, r_squared


def compute_kwp_effective(data_points: list[DataPoint]) -> dict:
    """Derive effective kWp from regression P_DC_strings vs POA irradiance.

    Returns {device: {kwp_eff_kw, r_squared, n_points, ...}}
    """
    # Collect (irrad, p_dc) pairs per device
    dev_data: dict[str, list[tuple[float, float]]] = defaultdict(list)

    # Build weather lookup: {ts_min: ghi}
    weather_by_ts: dict[str, float] = {}
    for dp in data_points:
        if dp.device == "Weather" and dp.ghi is not None:
            weather_by_ts[dp.timestamp] = dp.ghi

    for dp in data_points:
        if not dp.device.startswith("Inverter"):
            continue

        p_dc = compute_p_dc(dp)
        if p_dc < 50:
            continue

        ghi = weather_by_ts.get(dp.timestamp)
        if ghi is None or ghi < 100:
            continue

        poa = compute_poa(ghi, dp.timestamp)
        if poa < 100:
            continue

        dev_data[dp.device].append((poa, p_dc))

    results = {}
    for dev, pairs in dev_data.items():
        if len(pairs) < 10:
            log.warning("[%s] Troppi pochi punti per kWp: %d", dev, len(pairs))
            continue

        x = [p[0] for p in pairs]
        y = [p[1] for p in pairs]

        # Robust regression: 2 iterations, remove 3-sigma outliers
        for _ in range(2):
            if len(x) < 5:
                break
            slope, intercept, _ = _linreg(x, y)
            residuals = [yi - (slope * xi + intercept) for xi, yi in zip(x, y)]
            mean_r = sum(residuals) / len(residuals)
            std_r = (sum((r - mean_r) ** 2 for r in residuals) / len(residuals)) ** 0.5
            if std_r > 0:
                mask = [abs(r - mean_r) < 3 * std_r for r in residuals]
                x = [xi for xi, m in zip(x, mask) if m]
                y = [yi for yi, m in zip(y, mask) if m]

        if len(x) < 5:
            log.warning("[%s] Troppi pochi punti dopo outlier removal", dev)
            continue

        slope, intercept, r_sq = _linreg(x, y)

        # slope [W / (W/m2)] -> at 1000 W/m2, P_DC = slope * 1000 W = slope kW
        kwp_eff = slope  # kW at STC
        kwp_nominal = _INVERTERS.get(dev, {}).get("kwp")

        results[dev] = {
            "kwp_eff_kw": round(kwp_eff, 2),
            "kwp_nominal_kw": kwp_nominal,
            "kwp_ratio": round(kwp_eff / kwp_nominal, 3) if kwp_nominal else None,
            "slope_w_per_wm2": round(slope, 4),
            "intercept_w": round(intercept, 1),
            "r_squared": round(r_sq, 4),
            "n_points": len(x),
            "irrad_source": "POA_fallback",
        }
        log.info("[%s] kWp_eff=%.2f kW (nom=%.1f, ratio=%.1f%%, R2=%.3f, n=%d)",
                 dev, kwp_eff,
                 kwp_nominal or 0,
                 (kwp_eff / kwp_nominal * 100) if kwp_nominal else 0,
                 r_sq, len(x))

    return results


# ── PR Robusto ──────────────────────────────────────────────────────

def compute_pr_robust(data_points: list[DataPoint],
                      kwp_effective: dict) -> dict:
    """Compute robust PR per device per day.

    PR_robust = P_AC / (POA / 1000 * kWp_eff * 1000)

    Returns {device: {days: [{date, pr, energy_kwh, irrad_mean}], pr_mean}}
    """
    weather_by_ts: dict[str, float] = {}
    for dp in data_points:
        if dp.device == "Weather" and dp.ghi is not None:
            weather_by_ts[dp.timestamp] = dp.ghi

    # Collect PR points per device per day
    dev_daily: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))

    for dp in data_points:
        if not dp.device.startswith("Inverter"):
            continue
        if dp.device not in kwp_effective:
            continue
        if dp.p_ac is None or dp.p_ac <= 0:
            continue

        ghi = weather_by_ts.get(dp.timestamp)
        if ghi is None or ghi < MIN_GHI_DAYTIME:
            continue

        poa = compute_poa(ghi, dp.timestamp)
        if poa < MIN_GHI_DAYTIME:
            continue

        kwp_eff = kwp_effective[dp.device]["kwp_eff_kw"]
        if kwp_eff <= 0:
            continue

        p_expected = poa / 1000 * kwp_eff * 1000  # W
        pr_inst = dp.p_ac / p_expected if p_expected > 0 else 0

        day = dp.timestamp[:10]  # "2026-02-05"
        dev_daily[dp.device][day].append({
            "p_ac": dp.p_ac,
            "poa": poa,
            "pr": pr_inst,
        })

    results = {}
    for dev, days in dev_daily.items():
        daily_results = []
        pr_values = []
        for date, points in sorted(days.items()):
            if len(points) < 3:
                continue
            energy_wh = sum(p["p_ac"] for p in points) * 30 / 3600  # 30s interval -> Wh
            energy_kwh = energy_wh / 1000
            irrad_mean = sum(p["poa"] for p in points) / len(points)
            pr_day = sum(p["pr"] for p in points) / len(points)
            # Clamp PR to reasonable range
            pr_day = max(0, min(pr_day, 1.5))
            daily_results.append({
                "date": date,
                "pr": round(pr_day, 4),
                "energy_kwh": round(energy_kwh, 2),
                "irrad_mean_wm2": round(irrad_mean, 1),
                "n_points": len(points),
            })
            pr_values.append(pr_day)

        if daily_results:
            pr_mean = sum(pr_values) / len(pr_values)
            results[dev] = {
                "days": daily_results,
                "pr_mean": round(pr_mean, 4),
                "n_days": len(daily_results),
                "kwp_eff_kw": kwp_effective[dev]["kwp_eff_kw"],
            }
            log.info("[%s] PR robusto medio=%.1f%% (%d giorni)",
                     dev, pr_mean * 100, len(daily_results))

    return results


# ── PR Rolling (7/30 giorni) ────────────────────────────────────────

def compute_pr_rolling(pr_robust: dict) -> dict:
    """Compute 7-day and 30-day rolling PR with linear trend.

    Returns {device: {pr_7d, pr_30d, trend_pp_day, trend_label}}
    """
    results = {}
    for dev, data in pr_robust.items():
        days = data.get("days", [])
        if len(days) < 2:
            continue

        # PR for last 7 and 30 days
        pr_values = [(d["date"], d["pr"]) for d in days]
        pr_values.sort(key=lambda x: x[0])

        last_date = pr_values[-1][0]
        cutoff_7 = (datetime.fromisoformat(last_date) - timedelta(days=7)).isoformat()[:10]
        cutoff_30 = (datetime.fromisoformat(last_date) - timedelta(days=30)).isoformat()[:10]

        pr_7d_vals = [p for d, p in pr_values if d >= cutoff_7]
        pr_30d_vals = [p for d, p in pr_values if d >= cutoff_30]

        pr_7d = sum(pr_7d_vals) / len(pr_7d_vals) if pr_7d_vals else None
        pr_30d = sum(pr_30d_vals) / len(pr_30d_vals) if pr_30d_vals else None

        # Linear trend (pp/day) over all available days
        if len(pr_values) >= 3:
            x = list(range(len(pr_values)))
            y = [p for _, p in pr_values]
            slope, _, _ = _linreg(x, y)
            trend_pp_day = slope * 100  # percentage points per day
        else:
            trend_pp_day = 0.0

        if abs(trend_pp_day) < 0.05:
            trend_label = "stabile"
        elif trend_pp_day > 0:
            trend_label = "miglioramento"
        else:
            trend_label = "degradazione"

        results[dev] = {
            "pr_7d": round(pr_7d * 100, 1) if pr_7d else None,
            "pr_30d": round(pr_30d * 100, 1) if pr_30d else None,
            "trend_pp_day": round(trend_pp_day, 3),
            "trend_label": trend_label,
            "n_days": len(pr_values),
        }
        log.info("[%s] PR rolling: 7d=%.1f%%, 30d=%s, trend=%+.3f pp/day (%s)",
                 dev,
                 pr_7d * 100 if pr_7d else 0,
                 f"{pr_30d*100:.1f}%" if pr_30d else "N/A",
                 trend_pp_day, trend_label)

    return results


# ── String Diagnostics ──────────────────────────────────────────────

def compute_string_diagnostics(data_points: list[DataPoint],
                               alerts_enabled: bool) -> dict:
    """Analyze PV string health: sensitivity, imbalance, inactive strings.

    For each active string, computes sensitivity = I / GHI (A per W/m2).
    Detects:
      - Inactive strings (always 0A)
      - Sensitivity decline vs baseline
      - Cross-string anomalies via z-score

    Returns {device: {PVn: {status, mean_current, sensitivity}}}
    """
    weather_by_ts: dict[str, float] = {}
    for dp in data_points:
        if dp.device == "Weather" and dp.ghi is not None:
            weather_by_ts[dp.timestamp] = dp.ghi

    # Collect per-string data
    dev_strings: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))

    for dp in data_points:
        if not dp.device.startswith("Inverter"):
            continue

        ghi = weather_by_ts.get(dp.timestamp)
        if ghi is None or ghi < 100:
            continue

        for pv_key, current in dp.pv_i.items():
            dev_strings[dp.device][pv_key].append({
                "current": current,
                "ghi": ghi,
            })

    results = {}
    for dev, strings in dev_strings.items():
        dev_result = {}
        active_sensitivities = []

        for pv_key in sorted(strings.keys()):
            points = strings[pv_key]
            currents = [p["current"] for p in points]
            mean_current = sum(currents) / len(currents) if currents else 0

            if mean_current < 0.1:
                dev_result[pv_key] = {
                    "status": "inactive",
                    "mean_current_a": 0.0,
                    "sensitivity_a_per_wm2": 0.0,
                    "n_points": len(points),
                }
                continue

            # Sensitivity: I / GHI for daytime points
            sensitivities = []
            for p in points:
                if p["current"] > 0.1 and p["ghi"] > 100:
                    sensitivities.append(p["current"] / p["ghi"])

            sens_mean = sum(sensitivities) / len(sensitivities) if sensitivities else 0

            dev_result[pv_key] = {
                "status": "active",
                "mean_current_a": round(mean_current, 2),
                "sensitivity_a_per_wm2": round(sens_mean, 6),
                "n_points": len(points),
            }
            active_sensitivities.append((pv_key, sens_mean))

        # Cross-string z-score anomaly detection
        if len(active_sensitivities) >= 2:
            sens_values = [s for _, s in active_sensitivities]
            sens_mean_all = sum(sens_values) / len(sens_values)
            sens_std = (sum((s - sens_mean_all) ** 2 for s in sens_values) / len(sens_values)) ** 0.5

            if sens_std > 0:
                for pv_key, sens in active_sensitivities:
                    z = (sens - sens_mean_all) / sens_std
                    dev_result[pv_key]["z_score"] = round(z, 2)
                    if abs(z) > SENSITIVITY_ZSCORE:
                        msg = (f"Anomalia stringa ({dev}): {pv_key} z-score={z:.1f} "
                               f"(sens={sens:.6f} vs media={sens_mean_all:.6f})")
                        log.warning(msg)
                        if alerts_enabled:
                            send_whatsapp(msg)

        # Report inactive strings
        inactive = [k for k, v in dev_result.items() if v["status"] == "inactive"]
        if inactive:
            msg = f"Info ({dev}): {len(inactive)} stringhe inattive: {', '.join(sorted(inactive))}"
            log.info(msg)

        results[dev] = dev_result

    # Load and compare with baseline
    baseline_path = Path("reports") / "string_baseline.json"
    if baseline_path.exists():
        try:
            with open(baseline_path, "r", encoding="utf-8") as f:
                baseline = json.load(f)

            for dev, strings in results.items():
                if dev not in baseline:
                    continue
                base_dev = baseline[dev]
                for pv_key, info in strings.items():
                    if info["status"] != "active":
                        continue
                    if pv_key not in base_dev:
                        continue
                    base_info = base_dev[pv_key]
                    if base_info.get("status") != "active":
                        continue
                    sens_now = info.get("sensitivity_a_per_wm2", 0)
                    sens_base = base_info.get("sensitivity_a_per_wm2", 0)
                    if sens_base > 0:
                        decline = (1 - sens_now / sens_base) * 100
                        info["decline_vs_baseline_pct"] = round(decline, 1)
                        if decline > SENSITIVITY_DECLINE_PCT:
                            msg = (f"Degradazione ({dev}): {pv_key} sensitivity "
                                   f"calata {decline:.1f}% vs baseline")
                            log.warning(msg)
                            if alerts_enabled:
                                send_whatsapp(msg)
        except Exception as e:
            log.debug("Errore lettura baseline: %s", e)

    # Save current as new baseline
    try:
        os.makedirs("reports", exist_ok=True)
        with open(baseline_path, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2)
    except Exception as e:
        log.debug("Errore salvataggio baseline: %s", e)

    return results


# ── Daily Energy Summary ────────────────────────────────────────────

def compute_daily_energy(data_points: list[DataPoint]) -> dict:
    """Compute daily energy production from power readings.

    Returns {device: {date: {energy_kwh, peak_power_w, hours_active}}}
    """
    dev_daily: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))

    for dp in data_points:
        if not dp.device.startswith("Inverter"):
            continue
        if dp.p_ac is not None and dp.p_ac > 0:
            day = dp.timestamp[:10]
            dev_daily[dp.device][day].append(dp.p_ac)

    results = {}
    for dev, days in dev_daily.items():
        dev_result = {}
        for date, powers in sorted(days.items()):
            # Assume ~30s interval between polls
            energy_wh = sum(powers) * 30 / 3600
            dev_result[date] = {
                "energy_kwh": round(energy_wh / 1000, 2),
                "peak_power_w": round(max(powers), 0),
                "hours_active": round(len(powers) * 30 / 3600, 1),
                "n_readings": len(powers),
            }
        results[dev] = dev_result

    return results


# ── Report (text only, no matplotlib) ───────────────────────────────

def print_report(kwp_effective: dict, pr_robust: dict, pr_rolling: dict,
                 string_diag: dict, daily_energy: dict, days: int):
    """Print a concise text report to stdout and save JSON."""
    print()
    print("=" * 60)
    print(f"  corna_monitoring PI ANALYZER — Report ({days} giorni)")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 60)

    # kWp Effective
    print()
    print("--- kWp Effettivo (regressione P_DC vs POA) ---")
    for dev, info in sorted(kwp_effective.items()):
        print(f"  {dev}: {info['kwp_eff_kw']:.2f} kW "
              f"(nom={info['kwp_nominal_kw'] or '?'}, "
              f"ratio={info.get('kwp_ratio', 0)*100:.1f}%, "
              f"R2={info['r_squared']:.3f}, n={info['n_points']})")

    # PR Robusto
    print()
    print("--- PR Robusto ---")
    for dev, info in sorted(pr_robust.items()):
        print(f"  {dev}: PR medio = {info['pr_mean']*100:.1f}% "
              f"(kWp_eff={info['kwp_eff_kw']:.2f} kW, "
              f"{info['n_days']} giorni)")
        # Last 3 days detail
        for d in info["days"][-3:]:
            print(f"    {d['date']}: PR={d['pr']*100:.1f}%, "
                  f"E={d['energy_kwh']:.1f}kWh, "
                  f"GHI_avg={d['irrad_mean_wm2']:.0f}W/m2")

    # PR Rolling
    if pr_rolling:
        print()
        print("--- PR Rolling ---")
        for dev, info in sorted(pr_rolling.items()):
            print(f"  {dev}: 7d={info['pr_7d'] or 'N/A'}%, "
                  f"30d={info['pr_30d'] or 'N/A'}%, "
                  f"trend={info['trend_pp_day']:+.3f} pp/day ({info['trend_label']})")

    # String diagnostics
    print()
    print("--- Diagnostica Stringhe ---")
    for dev, strings in sorted(string_diag.items()):
        active = {k: v for k, v in strings.items() if v["status"] == "active"}
        inactive = {k: v for k, v in strings.items() if v["status"] == "inactive"}
        print(f"  {dev}: {len(active)} attive, {len(inactive)} inattive "
              f"({', '.join(sorted(inactive.keys())) if inactive else 'nessuna'})")
        for pv, info in sorted(active.items()):
            extra = ""
            if "z_score" in info:
                extra += f" z={info['z_score']:+.1f}"
            if "decline_vs_baseline_pct" in info:
                extra += f" decl={info['decline_vs_baseline_pct']:.1f}%"
            print(f"    {pv}: I_avg={info['mean_current_a']:.2f}A, "
                  f"sens={info['sensitivity_a_per_wm2']:.6f}{extra}")

    # Daily energy
    if daily_energy:
        print()
        print("--- Energia Giornaliera ---")
        for dev, days_data in sorted(daily_energy.items()):
            total = sum(d["energy_kwh"] for d in days_data.values())
            print(f"  {dev}: {total:.1f} kWh totali ({len(days_data)} giorni)")
            for date, info in sorted(days_data.items())[-5:]:
                print(f"    {date}: {info['energy_kwh']:.1f} kWh, "
                      f"picco {info['peak_power_w']:.0f}W, "
                      f"{info['hours_active']:.1f}h attive")

    print()
    print("=" * 60)

    # Save JSON report
    report = {
        "timestamp": datetime.now().isoformat(),
        "days_analyzed": days,
        "kwp_effective": kwp_effective,
        "pr_robust": pr_robust,
        "pr_rolling": pr_rolling,
        "string_diagnostics": string_diag,
        "daily_energy": {dev: list(d.values()) for dev, d in daily_energy.items()},
    }
    try:
        os.makedirs("reports", exist_ok=True)
        report_path = Path("reports") / "pi_analysis.json"
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, default=str)
        print(f"  Report salvato: {report_path}")
    except Exception as e:
        log.warning("Errore salvataggio report: %s", e)


# ── WhatsApp Summary ───────────────────────────────────────────────

def send_daily_summary(pr_robust: dict, daily_energy: dict,
                       pr_rolling: dict, alerts_enabled: bool):
    """Send a daily WhatsApp summary."""
    if not alerts_enabled:
        return

    lines = ["corna_monitoring Daily Report"]
    for dev in sorted(set(list(pr_robust.keys()) + list(daily_energy.keys()))):
        pr_info = pr_robust.get(dev, {})
        pr_mean = pr_info.get("pr_mean", 0)

        # Today's energy
        energy_today = 0
        energy_data = daily_energy.get(dev, {})
        today = datetime.now().strftime("%Y-%m-%d")
        if today in energy_data:
            energy_today = energy_data[today]["energy_kwh"]

        rolling = pr_rolling.get(dev, {})
        pr_7d = rolling.get("pr_7d", "?")

        lines.append(f"{dev}: E={energy_today:.1f}kWh, PR={pr_mean*100:.0f}%, PR7d={pr_7d}%")

    send_whatsapp("\n".join(lines))


# ── Main ────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="corna_monitoring Pi Analyzer — Analisi media per Raspberry Pi 3B+")
    parser.add_argument("--days", type=int, default=7,
                        help="Giorni da analizzare (default: 7)")
    parser.add_argument("--date", type=str, default=None,
                        help="Data specifica (YYYY-MM-DD)")
    parser.add_argument("--alert", action="store_true",
                        help="Abilita alert WhatsApp")
    parser.add_argument("--json-dir", default=JSON_DIR,
                        help=f"Directory JSON (default: {JSON_DIR})")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    global JSON_DIR
    JSON_DIR = args.json_dir

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    log.info("corna_monitoring Pi Analyzer avviato")
    log.info("  Giorni: %s, JSON dir: %s, Alerts: %s",
             args.date or f"{args.days}d", JSON_DIR, args.alert)

    t_start = time.time()

    # 1. Find JSON files
    files = iter_json_files(args.days, args.date)
    if not files:
        log.error("Nessun file JSON trovato!")
        return 1

    log.info("Trovati %d file JSON", len(files))

    # 2. Aggregate records (streaming)
    data_points = aggregate_records(files)
    if not data_points:
        log.error("Nessun dato aggregato!")
        return 1

    # 3. kWp effective
    kwp_eff = compute_kwp_effective(data_points)
    if not kwp_eff:
        log.warning("Impossibile calcolare kWp_effective")

    # 4. PR robusto
    pr_robust = {}
    if kwp_eff:
        pr_robust = compute_pr_robust(data_points, kwp_eff)

    # 5. PR rolling
    pr_rolling = {}
    if pr_robust:
        pr_rolling = compute_pr_rolling(pr_robust)

    # 6. String diagnostics
    string_diag = compute_string_diagnostics(data_points, args.alert)

    # 7. Daily energy
    daily_energy = compute_daily_energy(data_points)

    # 8. Report
    elapsed = time.time() - t_start
    log.info("Analisi completata in %.1fs", elapsed)

    print_report(kwp_eff, pr_robust, pr_rolling, string_diag, daily_energy,
                 args.days if not args.date else 1)

    # 9. Daily summary WhatsApp
    send_daily_summary(pr_robust, daily_energy, pr_rolling, args.alert)

    return 0


if __name__ == "__main__":
    sys.exit(main())
