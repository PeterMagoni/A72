"""Self-consumption optimization: production vs consumption analysis."""

import logging
from datetime import datetime

import pandas as pd

from corna_monitoring import config
from corna_monitoring.storage import Storage

logger = logging.getLogger(__name__)


class SelfConsumptionAnalyzer:
    """Analyze self-consumption patterns from meter and production data."""

    def __init__(self, storage: Storage | None = None):
        self.storage = storage or Storage()

    def analyze(self, days: int = 7) -> dict:
        """Compute self-consumption and self-sufficiency ratios."""
        try:
            # Get production data
            prod_query = f"""
                SELECT timestamp, SUM(power_ac) as total_production
                FROM power_logs
                WHERE device LIKE 'Inverter_%'
                AND timestamp > datetime('now', '-{days} days')
                GROUP BY timestamp
            """
            prod_df = self.storage.query_df(prod_query)

            # Get meter data (negative = consuming from grid, positive = feeding to grid)
            meter_query = f"""
                SELECT timestamp, power_ac as meter_power
                FROM power_logs
                WHERE device LIKE 'CCI_%' OR device = 'Logger_10'
                AND timestamp > datetime('now', '-{days} days')
            """
            meter_df = self.storage.query_df(meter_query)

            if prod_df.empty:
                return {"error": "Nessun dato di produzione disponibile"}

            prod_df = prod_df.set_index("timestamp")
            total_production = prod_df["total_production"].sum()

            result = {
                "period_days": days,
                "total_production_wh": round(total_production, 2),
                "total_production_kwh": round(total_production / 1000, 2),
            }

            if not meter_df.empty:
                meter_df = meter_df.set_index("timestamp")
                # Merge on nearest timestamp
                merged = pd.merge_asof(
                    prod_df.sort_index(), meter_df.sort_index(),
                    left_index=True, right_index=True, tolerance=pd.Timedelta("5min"),
                )
                merged = merged.dropna()

                if not merged.empty:
                    # Grid feed-in (positive meter = export)
                    feed_in = merged[merged["meter_power"] > 0]["meter_power"].sum()
                    grid_import = abs(merged[merged["meter_power"] < 0]["meter_power"].sum())
                    self_consumed = total_production - feed_in

                    result.update({
                        "feed_in_wh": round(feed_in, 2),
                        "grid_import_wh": round(grid_import, 2),
                        "self_consumed_wh": round(max(0, self_consumed), 2),
                        "self_consumption_ratio": round(
                            max(0, self_consumed) / total_production * 100, 1
                        ) if total_production > 0 else 0,
                        "self_sufficiency_ratio": round(
                            max(0, self_consumed) / (max(0, self_consumed) + grid_import) * 100, 1
                        ) if (self_consumed + grid_import) > 0 else 0,
                    })

            return result

        except Exception as e:
            logger.error("Self-consumption analysis error: %s", e)
            return {"error": str(e)}

    def hourly_profile(self, days: int = 7) -> pd.DataFrame:
        """Generate average hourly production/consumption profile."""
        try:
            query = f"""
                SELECT timestamp, device, power_ac
                FROM power_logs
                WHERE timestamp > datetime('now', '-{days} days')
                AND (device LIKE 'Inverter_%' OR device LIKE 'CCI_%')
            """
            df = self.storage.query_df(query)
            if df.empty:
                return pd.DataFrame()

            df = df.set_index("timestamp")
            df["hour"] = df.index.hour

            # Production by hour
            prod = df[df["device"].str.startswith("Inverter")]
            prod_hourly = prod.groupby("hour")["power_ac"].mean()

            result = pd.DataFrame({"production_avg_w": prod_hourly})

            # Consumption if available
            cons = df[df["device"].str.startswith("CCI")]
            if not cons.empty:
                cons_hourly = cons.groupby("hour")["power_ac"].mean()
                result["consumption_avg_w"] = cons_hourly

            return result.fillna(0)

        except Exception as e:
            logger.error("Hourly profile error: %s", e)
            return pd.DataFrame()

    def suggest_load_shifting(self) -> list[str]:
        """Generate simple load-shifting recommendations."""
        profile = self.hourly_profile()
        if profile.empty or "production_avg_w" not in profile.columns:
            return ["Dati insufficienti per suggerimenti"]

        suggestions = []
        peak_hour = profile["production_avg_w"].idxmax()
        peak_power = profile["production_avg_w"].max()

        suggestions.append(
            f"Picco produzione medio: ore {peak_hour}:00 ({peak_power:.0f} W)"
        )
        suggestions.append(
            f"Fascia ottimale carichi pesanti: {max(0, peak_hour-2)}:00 - {min(23, peak_hour+2)}:00"
        )

        if "consumption_avg_w" in profile.columns:
            surplus = profile["production_avg_w"] - profile["consumption_avg_w"]
            surplus_hours = surplus[surplus > 500].index.tolist()
            if surplus_hours:
                suggestions.append(
                    f"Ore con surplus > 500W: {', '.join(str(h)+':00' for h in surplus_hours)}"
                )
                suggestions.append(
                    "Suggerimento: schedulare pompa di calore, lavatrice, ricarica EV in queste ore"
                )

        return suggestions
