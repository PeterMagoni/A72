"""Data persistence: SQLite, Excel, JSON snapshots."""

import json
import logging
import os
import sqlite3
from datetime import datetime
from pathlib import Path

import pandas as pd

from corna_monitoring import config

logger = logging.getLogger(__name__)

DB_SCHEMA = """
CREATE TABLE IF NOT EXISTS power_logs (
    timestamp DATETIME,
    device TEXT,
    power_ac REAL,
    power_dc REAL,
    temp_inv REAL,
    status REAL,
    yield_daily REAL,
    expected_p REAL,
    insulation REAL,
    ghi REAL,
    dni REAL,
    dhi REAL,
    pv1_i REAL, pv1_v REAL,
    pv2_i REAL, pv2_v REAL,
    pv3_i REAL, pv3_v REAL,
    pv4_i REAL, pv4_v REAL,
    pv5_i REAL, pv5_v REAL,
    pv6_i REAL, pv6_v REAL,
    pv7_i REAL, pv7_v REAL,
    pv8_i REAL, pv8_v REAL,
    PRIMARY KEY (timestamp, device)
)
"""

PARAMS_MAP = {
    "Active_Power": "power_ac",
    "Input_Power_DC": "power_dc",
    "Internal_Temperature": "temp_inv",
    "Device_Status": "status",
    "Daily_Yield": "yield_daily",
    "Insulation_Resistance": "insulation",
    "GHI_Irradiance": "ghi",
    "DNI_Irradiance": "dni",
    "DHI_Irradiance": "dhi",
    "Ambient_Temp": "temp_ambient",
    "PV1_Current": "pv1_i", "PV1_Voltage": "pv1_v",
    "PV2_Current": "pv2_i", "PV2_Voltage": "pv2_v",
    "PV3_Current": "pv3_i", "PV3_Voltage": "pv3_v",
    "PV4_Current": "pv4_i", "PV4_Voltage": "pv4_v",
    "PV5_Current": "pv5_i", "PV5_Voltage": "pv5_v",
    "PV6_Current": "pv6_i", "PV6_Voltage": "pv6_v",
    "PV7_Current": "pv7_i", "PV7_Voltage": "pv7_v",
    "PV8_Current": "pv8_i", "PV8_Voltage": "pv8_v",
    "Meter_Active_Power": "meter_p",
    "Storage_SOC": "battery_soc",
    "Storage_Charge_Discharge_Power": "battery_p",
}

DB_COLS = [
    "timestamp", "device", "power_ac", "power_dc", "temp_inv",
    "status", "yield_daily", "expected_p", "insulation",
    "ghi", "dni", "dhi",
    "pv1_i", "pv1_v", "pv2_i", "pv2_v", "pv3_i", "pv3_v",
    "pv4_i", "pv4_v", "pv5_i", "pv5_v", "pv6_i", "pv6_v",
    "pv7_i", "pv7_v", "pv8_i", "pv8_v",
]


class Storage:
    def __init__(self, db_path: str | None = None):
        cfg = config.storage()
        self.db_path = db_path or cfg.get("database", "solar_monitor.db")
        self.json_dir = cfg.get("json_dir", "letture")
        self.excel_file = cfg.get("excel_file", "solar_monitor.xlsx")
        self._prepare_db()

    def _prepare_db(self):
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(DB_SCHEMA)
                # Migrate existing DB: add missing pv columns
                existing = {row[1] for row in conn.execute("PRAGMA table_info(power_logs)")}
                
                # PV Strings
                for i in range(1, 9):
                    for suffix in ['i', 'v']:
                        col = f"pv{i}_{suffix}"
                        if col not in existing:
                            conn.execute(f"ALTER TABLE power_logs ADD COLUMN {col} REAL")
                            logger.info("DB migrated: added column %s", col)
                
                # Weather
                for col in ['ghi', 'dni', 'dhi']:
                    if col not in existing:
                        conn.execute(f"ALTER TABLE power_logs ADD COLUMN {col} REAL")
                        logger.info("DB migrated: added column %s", col)
        except Exception as e:
            logger.error("DB init error: %s", e)

    def pivot_results(self, results: list[dict]) -> pd.DataFrame:
        """Transform raw Modbus results into a wide DataFrame for DB storage."""
        df = pd.DataFrame(results)
        filtered = df[df["Parameter"].isin(PARAMS_MAP.keys())].copy()
        if filtered.empty:
            return pd.DataFrame()

        filtered["Parameter"] = filtered["Parameter"].map(PARAMS_MAP)
        wide = filtered.pivot(
            index=["Timestamp", "Device"], columns="Parameter", values="Value"
        ).reset_index()
        wide.rename(columns={"Timestamp": "timestamp", "Device": "device"}, inplace=True)
        return wide

    def save_to_db(self, wide_df: pd.DataFrame):
        """Insert pivoted data into SQLite."""
        if wide_df.empty:
            return
        try:
            # Filter sentinel PV string currents (I > 25A = Modbus invalid reading)
            sentinel_max = config.thresholds().get("sentinel_current_max", 25.0)
            for col in [c for c in wide_df.columns if c.startswith('pv') and c.endswith('_i')]:
                wide_df.loc[wide_df[col] > sentinel_max, col] = None
            with sqlite3.connect(self.db_path) as conn:
                cols = [c for c in wide_df.columns if c in DB_COLS]
                wide_df[cols].to_sql("power_logs", conn, if_exists="append", index=False)
        except Exception as e:
            if "UNIQUE constraint failed" not in str(e):
                logger.error("DB save error: %s", e)

    def save_to_json(self, results: list[dict], timestamp: datetime):
        """Append results as NDJSON to a daily file."""
        try:
            os.makedirs(self.json_dir, exist_ok=True)
            basename = timestamp.strftime("solar_data_%Y%m%d_%H%M.json")
            filepath = os.path.join(self.json_dir, basename)

            json_data = []
            for r in results:
                row = r.copy()
                if isinstance(row.get("Timestamp"), datetime):
                    row["Timestamp"] = row["Timestamp"].isoformat()
                json_data.append(row)

            with open(filepath, "a", encoding="utf-8") as f:
                for row in json_data:
                    f.write(json.dumps(row) + "\n")

            logger.debug("JSON salvato: %s", filepath)
        except Exception as e:
            logger.error("JSON save error: %s", e)

    def save_to_excel(self, all_data: list[dict]):
        """Save accumulated data as pivoted Excel."""
        try:
            df = pd.DataFrame(all_data)
            df["Label"] = df["Device"] + "_" + df["Parameter"]
            pivot = df.pivot_table(
                index="Timestamp", columns="Label", values="Value", aggfunc="first"
            )
            pivot.to_excel(self.excel_file)
            logger.debug("Excel aggiornato: %s", self.excel_file)
        except PermissionError:
            logger.warning("Excel file bloccato (aperto in un altro programma?)")
        except Exception as e:
            logger.error("Excel save error: %s", e)

    def query_df(self, query: str, parse_dates: list | None = None) -> pd.DataFrame:
        """Execute a SQL query and return a DataFrame."""
        with sqlite3.connect(self.db_path) as conn:
            return pd.read_sql(query, conn, parse_dates=parse_dates or ["timestamp"])
