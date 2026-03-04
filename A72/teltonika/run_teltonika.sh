#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONFIG_FILE="${ROOT_DIR}/teltonika/teledistacco_config_teltonika.yaml"

cd "${ROOT_DIR}"
python3 teledistacco_sms_responder.py --config "${CONFIG_FILE}" "$@"
