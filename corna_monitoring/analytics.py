"""Batch analytics using pvanalytics: clipping, outliers, stuck values."""

import logging

import pandas as pd

from corna_monitoring import config

logger = logging.getLogger(__name__)


def run_batch_analysis(df: pd.DataFrame):
    """Run pvanalytics anomaly detection on recent inverter data."""
    try:
        from pvanalytics.features.clipping import levels
        from pvanalytics.features.quality import outliers, stuck
    except ImportError:
        logger.debug("pvanalytics non disponibile, analisi batch saltata")
        return

    if len(df) < 20:
        return

    for dev in df["device"].unique():
        dev_df = df[df["device"] == dev].sort_index().dropna(subset=["power_ac"])
        if dev_df.empty:
            continue

        # Clipping
        try:
            clip_mask = levels(dev_df["power_ac"])
            if clip_mask.any():
                logger.info("[%s] Clipping rilevato in %d intervalli", dev, clip_mask.sum())
        except Exception:
            pass

        # Outliers
        try:
            outlier_mask = outliers.zscore(dev_df["power_ac"])
            if outlier_mask.any():
                logger.info("[%s] %d outlier rilevati", dev, outlier_mask.sum())
        except Exception:
            pass

        # Stuck values
        try:
            stuck_mask = stuck.stuck_values(dev_df["power_ac"])
            if stuck_mask.any():
                logger.info("[%s] Valori bloccati in %d punti", dev, stuck_mask.sum())
        except Exception:
            pass

        # Night production
        try:
            night_mask = (dev_df.index.hour < 5) | (dev_df.index.hour > 21)
            night_prod = dev_df[night_mask & (dev_df["power_ac"] > 10)]
            if not night_prod.empty:
                logger.warning(
                    "[%s] Produzione notturna anomala: %d punti", dev, len(night_prod)
                )
        except Exception:
            pass


def compute_mppt_distribution(results: list[dict], wide_df: pd.DataFrame) -> list[dict]:
    """Compute MPPT string yield percentages and append to results."""
    extra_rows = []
    thresh = config.thresholds()
    min_power = thresh.get("min_power_for_analysis", 100)

    for _, row in wide_df.iterrows():
        dev = row.get("device", "")
        p_dc = row.get("power_dc", 0) or 0
        if p_dc <= min_power:
            continue

        for i in range(1, 9):
            v_key, i_key = f"pv{i}_v", f"pv{i}_i"
            v = row.get(v_key)
            c = row.get(i_key)
            if v is not None and c is not None:
                p_string = v * c
                perc = p_string / p_dc * 100
                if 0.1 < perc <= 100:
                    if perc > 1.0:
                        logger.debug("[MPPT] %s String_%d: %.1f%%", dev, i, perc)
                    extra_rows.append({
                        "Timestamp": row.get("timestamp", row.get("Timestamp")),
                        "Device": dev,
                        "Parameter": f"String_{i}_Yield_Perc",
                        "Value": round(perc, 2),
                        "Unit": "%",
                    })
    return extra_rows
