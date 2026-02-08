"""Alert system: WhatsApp notifications via CallMeBot."""

import logging

import requests

from solarnet import config

logger = logging.getLogger(__name__)


class AlertManager:
    def __init__(self):
        self.phone = config.env("WA_PHONE", "")
        self.api_key = config.env("WA_API_KEY", "")
        thresh = config.thresholds()
        self.string_imbalance = thresh.get("string_imbalance", 0.20)
        self.insulation_min = thresh.get("insulation_min", 0.5)
        self.pr_anomaly_max = thresh.get("pr_anomaly_max", 140)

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
        # String imbalance
        pv1 = row.get("pv1_i", 0) or 0
        pv2 = row.get("pv2_i", 0) or 0
        if pv1 > 0.5 and pv2 > 0.5:
            diff = abs(pv1 - pv2) / max(pv1, pv2)
            if diff > self.string_imbalance:
                self.send_whatsapp(
                    f"⚠️ *Allerta Stringhe* ({device}): Squilibrio del {diff:.1%}"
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
