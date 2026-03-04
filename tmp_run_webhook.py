"""Run the teledistacco webhook server for live SMS testing."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "A72"))
from pathlib import Path
from teledistacco_sms_responder import run

if __name__ == "__main__":
    cfg_path = Path(os.path.dirname(os.path.abspath(__file__))) / "A72" / "teledistacco_config.yaml"
    print(f"Starting webhook from config: {cfg_path}")
    run(cfg_path)
