"""Centralized configuration loader: config.yaml + .env credentials."""

import os
import logging
from pathlib import Path

import yaml
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

_BASE_DIR = Path(__file__).resolve().parent.parent
_CONFIG_PATH = _BASE_DIR / "config.yaml"
_ENV_PATH = _BASE_DIR / ".env"

_cfg = None


def _load() -> dict:
    global _cfg
    if _cfg is not None:
        return _cfg

    # Load .env for secrets
    load_dotenv(_ENV_PATH)

    # Load config.yaml
    if _CONFIG_PATH.exists():
        with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
            _cfg = yaml.safe_load(f) or {}
    else:
        logger.warning("config.yaml non trovato, uso valori di default")
        _cfg = {}

    return _cfg


def get(key: str, default=None):
    """Dot-notation access: get('plant.latitude') -> 45.6983."""
    cfg = _load()
    keys = key.split(".")
    val = cfg
    for k in keys:
        if isinstance(val, dict):
            val = val.get(k)
        else:
            return default
        if val is None:
            return default
    return val


def env(key: str, default: str = "") -> str:
    """Read an environment variable (loaded from .env)."""
    return os.environ.get(key, default)


# --- Convenience accessors ---

def plant():
    return get("plant", {})

def inverters():
    return get("inverters", {})

def modbus():
    return get("modbus", {})

def mqtt():
    return get("mqtt", {})

def cci():
    return get("cci", {})

def storage():
    return get("storage", {})

def thresholds():
    return get("thresholds", {})

def monitoring():
    return get("monitoring", {})

def logging_config():
    return get("logging", {})

def retention():
    return get("retention", {})

def base_dir() -> Path:
    return _BASE_DIR
