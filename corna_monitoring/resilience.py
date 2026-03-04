"""Resilience layer: reconnection, data rotation, health monitoring, backups."""

import gzip
import logging
import os
import shutil
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path

from corna_monitoring import config

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages Modbus/MQTT reconnection with exponential backoff."""

    def __init__(self, name: str, max_retries: int = 10, base_delay: float = 2.0):
        self.name = name
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.retry_count = 0
        self.last_success: datetime | None = None
        self.connected = False

    def on_success(self):
        self.retry_count = 0
        self.connected = True
        self.last_success = datetime.now()

    def on_failure(self) -> float:
        """Returns delay before next retry (exponential backoff)."""
        self.connected = False
        self.retry_count += 1
        delay = min(self.base_delay * (2 ** self.retry_count), 300)  # max 5 min
        logger.warning("[%s] Connessione fallita (tentativo %d/%d), riprovo tra %.0fs",
                       self.name, self.retry_count, self.max_retries, delay)
        return delay

    def should_retry(self) -> bool:
        return self.retry_count < self.max_retries

    def reset(self):
        self.retry_count = 0
        self.connected = False


class DataRotator:
    """Manages JSON file compression and cleanup based on retention policy."""

    def __init__(self):
        ret = config.retention()
        self.compress_days = ret.get("json_compress_days", 7)
        self.delete_days = ret.get("json_delete_days", 90)
        self.json_dir = config.get("storage.json_dir", "letture")

    def run(self):
        """Perform rotation: compress old files, delete very old ones."""
        if not os.path.isdir(self.json_dir):
            return

        now = datetime.now()
        compressed = 0
        deleted = 0

        for fname in os.listdir(self.json_dir):
            fpath = os.path.join(self.json_dir, fname)
            if not os.path.isfile(fpath):
                continue

            try:
                mtime = datetime.fromtimestamp(os.path.getmtime(fpath))
                age_days = (now - mtime).days
            except Exception:
                continue

            # Delete old compressed files
            if age_days > self.delete_days:
                try:
                    os.remove(fpath)
                    deleted += 1
                except Exception as e:
                    logger.error("Errore eliminazione %s: %s", fname, e)
                continue

            # Compress JSON files older than threshold
            if age_days > self.compress_days and fname.endswith(".json"):
                try:
                    gz_path = fpath + ".gz"
                    if not os.path.exists(gz_path):
                        with open(fpath, "rb") as f_in, gzip.open(gz_path, "wb") as f_out:
                            shutil.copyfileobj(f_in, f_out)
                        os.remove(fpath)
                        compressed += 1
                except Exception as e:
                    logger.error("Errore compressione %s: %s", fname, e)

        if compressed or deleted:
            logger.info("Data rotation: %d compressi, %d eliminati", compressed, deleted)


class DatabaseBackup:
    """Creates periodic SQLite database backups."""

    def __init__(self):
        self.enabled = config.get("retention.db_backup_enabled", True)
        self.db_path = config.get("storage.database", "solar_monitor.db")
        self.backup_dir = os.path.join(config.get("storage.json_dir", "letture"), "db_backups")

    def run(self):
        if not self.enabled:
            return

        if not os.path.exists(self.db_path):
            return

        os.makedirs(self.backup_dir, exist_ok=True)

        # Check if backup already done today
        today_str = datetime.now().strftime("%Y%m%d")
        backup_name = f"solar_monitor_backup_{today_str}.db"
        backup_path = os.path.join(self.backup_dir, backup_name)

        if os.path.exists(backup_path):
            return

        try:
            # Use SQLite's backup API
            source = sqlite3.connect(self.db_path)
            dest = sqlite3.connect(backup_path)
            source.backup(dest)
            dest.close()
            source.close()
            logger.info("Database backup creato: %s", backup_path)

            # Remove backups older than 30 days
            for f in os.listdir(self.backup_dir):
                fp = os.path.join(self.backup_dir, f)
                try:
                    age = (datetime.now() - datetime.fromtimestamp(os.path.getmtime(fp))).days
                    if age > 30:
                        os.remove(fp)
                except Exception:
                    pass

        except Exception as e:
            logger.error("Database backup fallito: %s", e)


class HealthMonitor:
    """Tracks system uptime and data collection health."""

    def __init__(self):
        self.start_time = datetime.now()
        self.last_data_time: datetime | None = None
        self.poll_count = 0
        self.error_count = 0
        self._alert_sent = False

    def on_poll_success(self):
        self.last_data_time = datetime.now()
        self.poll_count += 1
        self._alert_sent = False

    def on_poll_error(self):
        self.error_count += 1

    @property
    def uptime_seconds(self) -> float:
        return (datetime.now() - self.start_time).total_seconds()

    @property
    def data_gap_seconds(self) -> float | None:
        if self.last_data_time is None:
            return None
        return (datetime.now() - self.last_data_time).total_seconds()

    def check_health(self, alert_callback=None):
        """Check if data collection has stalled."""
        gap = self.data_gap_seconds
        if gap is not None and gap > 600 and not self._alert_sent:  # 10 min
            logger.error("HEALTH: Nessun dato ricevuto da %.0f secondi!", gap)
            if alert_callback:
                alert_callback(
                    f"⚠️ *Health Alert*: Nessun dato ricevuto da {gap/60:.0f} minuti"
                )
            self._alert_sent = True

    def summary(self) -> dict:
        return {
            "uptime_hours": round(self.uptime_seconds / 3600, 2),
            "polls": self.poll_count,
            "errors": self.error_count,
            "last_data": self.last_data_time.isoformat() if self.last_data_time else None,
            "data_gap_s": self.data_gap_seconds,
            "error_rate_pct": round(self.error_count / max(1, self.poll_count) * 100, 2),
        }
