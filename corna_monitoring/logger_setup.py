"""Logging configuration with rotating file handler."""

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from corna_monitoring import config


def setup_logging(level_override: str | None = None):
    """Configure root logger with console + rotating file handlers."""
    cfg = config.logging_config()
    level_name = level_override or cfg.get("level", "INFO")
    level = getattr(logging, level_name.upper(), logging.INFO)
    fmt = cfg.get("format", "%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    root = logging.getLogger()
    root.setLevel(level)

    # Avoid duplicate handlers on re-init
    if root.handlers:
        return

    formatter = logging.Formatter(fmt)

    # Console handler
    ch = logging.StreamHandler()
    ch.setLevel(level)
    ch.setFormatter(formatter)
    root.addHandler(ch)

    # File handler
    log_file = cfg.get("file", "logs/solarnet.log")
    log_path = config.base_dir() / log_file
    log_path.parent.mkdir(parents=True, exist_ok=True)

    max_bytes = cfg.get("max_bytes", 5_242_880)
    backup_count = cfg.get("backup_count", 5)

    fh = RotatingFileHandler(str(log_path), maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8")
    fh.setLevel(level)
    fh.setFormatter(formatter)
    root.addHandler(fh)

    logging.getLogger("pymodbus").setLevel(logging.WARNING)
    logging.getLogger("amqtt").setLevel(logging.WARNING)
    logging.getLogger("matplotlib").setLevel(logging.WARNING)

    logging.info("Logging inizializzato: level=%s, file=%s", level_name, log_path)
