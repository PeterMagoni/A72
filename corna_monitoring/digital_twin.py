"""Digital twin simulation (pvlib) and weather data retrieval.

pvlib and h5py are imported lazily to support environments where
C-extension wheels are not available (e.g. Python 3.13 free-threaded).
"""

import logging
from datetime import datetime

import pandas as pd
import requests

from corna_monitoring import config

logger = logging.getLogger(__name__)

# Lazy pvlib imports ─────────────────────────────────────────────
_pvlib_available = None  # sentinel: None = not checked yet


def _check_pvlib():
    """Try to import pvlib; cache the result."""
    global _pvlib_available
    if _pvlib_available is None:
        try:
            from pvlib.location import Location  # noqa: F401
            from pvlib.modelchain import ModelChain  # noqa: F401
            from pvlib.pvsystem import PVSystem  # noqa: F401
            _pvlib_available = True
        except ImportError as exc:
            _pvlib_available = False
            logger.warning("pvlib non disponibile (%s) — digital twin in modalità degradata", exc)
    return _pvlib_available


class DigitalTwin:
    """PV system digital twin using pvlib and real-time weather.

    Falls back to a simple irradiance-proportional model when pvlib
    is not installed (missing h5py / kiwisolver on cp313t).
    """

    def __init__(self):
        plant = config.plant()
        self.lat = plant.get("latitude", 45.6983)
        self.lon = plant.get("longitude", 9.6773)
        self.alt = plant.get("altitude", 249)
        self.tilt = plant.get("tilt", 30)
        self.azimuth = plant.get("azimuth", 180)

        self._pvlib_ok = _check_pvlib()
        self.location = None
        if self._pvlib_ok:
            from pvlib.location import Location
            self.location = Location(
                latitude=self.lat, longitude=self.lon,
                tz="Europe/Rome", altitude=self.alt,
            )

    def _setup_model(self, kwp: float):
        """Return a pvlib ModelChain, or None if pvlib unavailable."""
        if not self._pvlib_ok:
            return None
        from pvlib.modelchain import ModelChain
        from pvlib.pvsystem import PVSystem
        system = PVSystem(
            surface_tilt=self.tilt,
            surface_azimuth=self.azimuth,
            module_parameters={"pdc0": kwp * 1000, "gamma_pdc": -0.004},
            inverter_parameters={"pdc0": kwp * 1000 * 0.96},
            temperature_model_parameters={"a": -3.47, "b": -0.05, "deltaT": 3},
        )
        return ModelChain(system, self.location, spectral_model="no_loss", aoi_model="no_loss")

    def get_weather(self) -> dict | None:
        """Fetch real-time weather from Open-Meteo."""
        url = (
            f"https://api.open-meteo.com/v1/forecast"
            f"?latitude={self.lat}&longitude={self.lon}"
            f"&current=temperature_2m,shortwave_radiation,direct_radiation,diffuse_radiation"
            f"&forecast_days=1"
        )
        try:
            r = requests.get(url, timeout=10)
            data = r.json()["current"]
            return {
                "temp": data["temperature_2m"],
                "ghi": data["shortwave_radiation"],
                "dni": data["direct_radiation"],
                "dhi": data["diffuse_radiation"],
            }
        except Exception as e:
            logger.error("Weather API error: %s", e)
            return None

    def _fallback_power(self, kwp: float, weather: dict | None) -> float:
        """Simple irradiance-proportional estimate (no pvlib)."""
        if weather and weather.get("ghi", 0) > 0:
            ghi = weather["ghi"]
            # P = kWp * (GHI / 1000) * 0.80 derating
            return max(0.0, kwp * 1000 * (ghi / 1000) * 0.80)
        return 0.0

    def get_theoretical_power(self, ts: datetime, kwp: float,
                              weather: dict | None = None) -> float:
        """Calculate expected power output for a given timestamp and kWp."""
        try:
            mc = self._setup_model(kwp)
            if mc is None:
                return self._fallback_power(kwp, weather)

            times = pd.DatetimeIndex([ts]).tz_localize("Europe/Rome")

            if weather and weather.get("ghi", 0) > 0:
                conditions = pd.DataFrame({
                    "ghi": [weather["ghi"]],
                    "dni": [weather["dni"]],
                    "dhi": [weather["dhi"]],
                    "temp_air": [weather["temp"]],
                    "wind_speed": [1.5],
                }, index=times)
                mc.run_model(conditions)
            else:
                clearsky = self.location.get_clearsky(times)
                mc.run_model(clearsky)

            return max(0.0, float(mc.results.ac.iloc[0]))
        except Exception:
            return self._fallback_power(kwp, weather)

    def compute_pr(self, real_power: float, expected_power: float) -> float:
        """Instantaneous performance ratio (%)."""
        if expected_power > 50:
            return real_power / expected_power * 100
        return 0.0
