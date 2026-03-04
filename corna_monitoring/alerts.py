"""Alert system: WhatsApp notifications via CallMeBot."""

import logging

import numpy as np
import requests

from corna_monitoring import config

logger = logging.getLogger(__name__)


class AlertManager:
    def __init__(self):
        self.phone = config.env("WA_PHONE", "")
        self.api_key = config.env("WA_API_KEY", "")
        thresh = config.thresholds()
        self.string_imbalance = thresh.get("string_imbalance", 0.20)
        self.insulation_min = thresh.get("insulation_min", 0.5)
        self.pr_anomaly_max = thresh.get("pr_anomaly_max", 140)
        self.sensitivity_decline_pct = thresh.get("string_sensitivity_decline_pct", 10.0)
        self.sensitivity_zscore = thresh.get("string_sensitivity_zscore", 2.0)

    def _can_send(self) -> bool:
        return bool(self.phone and self.api_key and "XXXXXX" not in self.api_key)

    def send_whatsapp(self, text: str):
        if not self._can_send():
            logger.debug("WhatsApp non configurato, messaggio ignorato: %s", text[:80])
            return
        text_enc = requests.utils.quote(text)
        url = (
            f"https://api.callmebot.com/whatsapp.php"
            f"?phone={self.phone}&text={text_enc}&apikey={self.api_key}"
        )
        try:
            requests.get(url, timeout=10)
            logger.info("WhatsApp inviato: %s", text[:60])
        except Exception as e:
            logger.error("WhatsApp error: %s", e)

    def check_anomalies(self, device: str, row: dict):
        """Check a single device row for threshold violations."""
        # String imbalance: check all PV string pairs
        currents = []
        for i in range(1, 9):
            val = row.get(f"pv{i}_i", 0) or 0
            if val > 0.5:  # active string
                currents.append((f"PV{i}", val))

        if len(currents) >= 2:
            max_c = max(c[1] for c in currents)
            min_c = min(c[1] for c in currents)
            if max_c > 0:
                diff = (max_c - min_c) / max_c
                if diff > self.string_imbalance:
                    self.send_whatsapp(
                        f"⚠️ *Allerta Stringhe* ({device}): Squilibrio del {diff:.1%} "
                        f"tra {len(currents)} stringhe attive"
                    )

        # Insulation
        insulation = row.get("insulation")
        if insulation is not None and insulation < self.insulation_min:
            self.send_whatsapp(
                f"🛑 *Critico* ({device}): Isolamento basso ({insulation} MΩ)"
            )

    def check_pr_anomaly(self, pr: float):
        if pr > self.pr_anomaly_max:
            logger.warning(
                "PR anomalo: %.1f%% (soglia %d%%) - possibile errore metadata",
                pr, self.pr_anomaly_max,
            )

    def check_string_diagnostics(self, calibration: dict, baseline: dict | None = None):
        """Check string sensitivity trends against baseline.

        Args:
            calibration: Output from SolarPerformanceAnalyzer.string_irradiance_cal
                         Format: {device: {PVx: {sensitivity_a_per_wm2, status, ...}}}
            baseline: Previous calibration for comparison (from stored JSON).
                      If None, only report current status (no trend).
        """
        for dev, cal in calibration.items():
            active = {k: v for k, v in cal.items()
                      if v.get("status") == "active"}
            inactive = {k: v for k, v in cal.items()
                        if v.get("status") == "inactive"}

            if inactive:
                self.send_whatsapp(
                    f"ℹ️ Info ({dev}): {len(inactive)} stringhe inattive: "
                    f"{', '.join(inactive.keys())}"
                )

            # Trend vs baseline
            if baseline and dev in baseline:
                base_cal = baseline[dev]
                for pv, info in active.items():
                    if pv in base_cal and base_cal[pv].get("status") == "active":
                        sens_now = info.get("sensitivity_a_per_wm2", 0)
                        sens_base = base_cal[pv].get("sensitivity_a_per_wm2", 0)
                        if sens_base > 0:
                            decline_pct = (1 - sens_now / sens_base) * 100
                            if decline_pct > self.sensitivity_decline_pct:
                                self.send_whatsapp(
                                    f"⚠️ Warning ({dev} {pv}): "
                                    f"Sensitivity calata del {decline_pct:.1f}% "
                                    f"rispetto a baseline "
                                    f"({sens_now:.5f} vs {sens_base:.5f} A/(W/m²))"
                                )

            # Cross-string comparison: flag strings with sensitivity > z*std from mean
            if len(active) >= 2:
                sensitivities = {k: v.get("sensitivity_a_per_wm2", 0)
                                 for k, v in active.items()}
                values = list(sensitivities.values())
                mean_s = np.mean(values)
                std_s = np.std(values)
                if mean_s > 0 and std_s > 0:
                    for pv, s in sensitivities.items():
                        z_score = abs(s - mean_s) / std_s
                        if z_score > self.sensitivity_zscore:
                            self.send_whatsapp(
                                f"⚠️ Warning ({dev} {pv}): "
                                f"Sensitivity anomala ({s:.5f} vs media {mean_s:.5f}, "
                                f"z={z_score:.1f})"
                            )
