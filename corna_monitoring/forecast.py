"""Production forecast using weather predictions and historical data."""

import logging
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import requests
from sklearn.linear_model import Ridge
from sklearn.preprocessing import PolynomialFeatures

from corna_monitoring import config
from corna_monitoring.storage import Storage

logger = logging.getLogger(__name__)


class ProductionForecaster:
    """Predicts next-day solar production using weather forecast + historical regression."""

    def __init__(self, storage: Storage | None = None):
        self.storage = storage or Storage()
        plant = config.plant()
        self.lat = plant.get("latitude", 45.6983)
        self.lon = plant.get("longitude", 9.6773)
        self.model = None
        self.poly = PolynomialFeatures(degree=2, include_bias=False)
        self.trained = False

    def get_weather_forecast(self, days: int = 2) -> pd.DataFrame | None:
        """Fetch hourly weather forecast from Open-Meteo."""
        url = (
            f"https://api.open-meteo.com/v1/forecast"
            f"?latitude={self.lat}&longitude={self.lon}"
            f"&hourly=temperature_2m,shortwave_radiation,direct_radiation,diffuse_radiation,cloudcover"
            f"&forecast_days={days}"
        )
        try:
            r = requests.get(url, timeout=15)
            data = r.json()["hourly"]
            df = pd.DataFrame({
                "timestamp": pd.to_datetime(data["time"]),
                "temp": data["temperature_2m"],
                "ghi": data["shortwave_radiation"],
                "dni": data["direct_radiation"],
                "dhi": data["diffuse_radiation"],
                "cloud": data["cloudcover"],
            })
            df = df.set_index("timestamp")
            return df
        except Exception as e:
            logger.error("Forecast API error: %s", e)
            return None

    def train(self, days_history: int = 14):
        """Train a regression model on historical GHI -> Power relationship."""
        try:
            query = f"""
                SELECT p.timestamp, p.device, p.power_ac, p.expected_p
                FROM power_logs p
                WHERE p.device LIKE 'Inverter_%'
                AND p.power_ac > 0
                AND p.expected_p > 50
                AND p.timestamp > datetime('now', '-{days_history} days')
            """
            df = self.storage.query_df(query)
            if len(df) < 50:
                logger.warning("Dati insufficienti per training (%d record)", len(df))
                return False

            # Use expected_p (from pvlib) as feature, power_ac as target
            X = df[["expected_p"]].values
            y = df["power_ac"].values

            X_poly = self.poly.fit_transform(X)
            self.model = Ridge(alpha=1.0)
            self.model.fit(X_poly, y)
            self.trained = True

            # Score
            score = self.model.score(X_poly, y)
            logger.info("Forecast model trained: R²=%.3f, %d samples", score, len(df))
            return True

        except Exception as e:
            logger.error("Forecast training error: %s", e)
            return False

    def predict(self, forecast_weather: pd.DataFrame | None = None) -> pd.DataFrame | None:
        """Generate hourly production forecast for tomorrow."""
        if not self.trained:
            if not self.train():
                return None

        if forecast_weather is None:
            forecast_weather = self.get_weather_forecast(days=2)
        if forecast_weather is None:
            return None

        # Filter to tomorrow only
        tomorrow = (datetime.now() + timedelta(days=1)).date()
        tomorrow_wx = forecast_weather[forecast_weather.index.date == tomorrow]
        if tomorrow_wx.empty:
            logger.warning("Nessun dato forecast per domani")
            return None

        # Use pvlib-style expected power from GHI (simple approximation)
        from corna_monitoring.digital_twin import DigitalTwin
        twin = DigitalTwin()

        results = []
        inverters = config.inverters()
        total_kwp = sum(v.get("kwp", 0) for v in inverters.values())

        for ts, row in tomorrow_wx.iterrows():
            expected = twin.get_theoretical_power(
                ts.to_pydatetime(), total_kwp,
                weather={"ghi": row["ghi"], "dni": row["dni"],
                         "dhi": row["dhi"], "temp": row["temp"]},
            )
            if expected > 0:
                X_pred = self.poly.transform([[expected]])
                predicted = max(0, float(self.model.predict(X_pred)[0]))
            else:
                predicted = 0.0

            results.append({
                "timestamp": ts,
                "ghi": row["ghi"],
                "expected_pvlib": expected,
                "predicted_power": predicted,
                "cloud_cover": row.get("cloud", 0),
            })

        pred_df = pd.DataFrame(results).set_index("timestamp")
        total_kwh = pred_df["predicted_power"].sum() / 1000  # rough hourly integration
        logger.info("Previsione domani (%s): %.1f kWh stimati", tomorrow, total_kwh)
        return pred_df

    def summary(self) -> dict:
        """Get a brief forecast summary."""
        pred = self.predict()
        if pred is None:
            return {"error": "Previsione non disponibile"}

        return {
            "date": (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d"),
            "total_kwh_predicted": round(pred["predicted_power"].sum() / 1000, 2),
            "peak_power_w": round(pred["predicted_power"].max(), 0),
            "peak_hour": pred["predicted_power"].idxmax().strftime("%H:%M"),
            "avg_cloud_cover": round(pred["cloud_cover"].mean(), 1),
        }
