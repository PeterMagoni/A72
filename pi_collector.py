#!/usr/bin/env python3
"""
corna_monitoring Pi Collector — Modulo di sola acquisizione per Raspberry Pi.
Legge i dati dal SmartLogger 3000A e li pubblica via MQTT.
"""

import logging
import time
from datetime import datetime
import os

from corna_monitoring import config
from corna_monitoring.logger_setup import setup_logging
from corna_monitoring.modbus_client import collect_data
from corna_monitoring.mqtt_service import MQTTService
from corna_monitoring.resilience import HealthMonitor

# Configurazione logging (console + file rotativo)
setup_logging()
logger = logging.getLogger("pi_collector")

def run():
    logger.info("Avvio corna_monitoring Pi Collector...")
    
    # Carica configurazione
    cfg_modbus = config.modbus()
    host = cfg_modbus.get("host", "192.168.6.201")
    device_ids = cfg_modbus.get("device_ids", [10, 2, 8])
    interval = config.get("monitoring.interval", 30)
    
    # Inizializza MQTT (Broker embedded sul Pi)
    mqtt_svc = MQTTService()
    mqtt_svc.start()
    
    # Digital Twin per meteo (opzionale sul Pi, utile se vogliamo pubblicare GHI)
    from corna_monitoring.digital_twin import DigitalTwin
    twin = DigitalTwin()
    
    health = HealthMonitor()
    
    logger.info("Polling avviato su %s per ID %s (ogni %ds)", host, device_ids, interval)
    
    try:
        while True:
            t_start = time.time()
            cycle_ts = datetime.now()
            
            # 1. Acquisizione Modbus
            try:
                data = collect_data(host, 502, device_ids)
                for r in data:
                    r["Timestamp"] = cycle_ts
            except Exception as e:
                logger.error("Dati Modbus non disponibili: %s", e)
                data = []

            # 2. Acquisizione Meteo (OpenMeteo)
            weather = twin.get_weather()
            if weather:
                data.append({"Timestamp": cycle_ts, "Device": "Weather", 
                             "Parameter": "GHI_Irradiance", "Value": weather["ghi"], "Unit": "W/m2"})
                data.append({"Timestamp": cycle_ts, "Device": "Weather", 
                             "Parameter": "DNI_Irradiance", "Value": weather["dni"], "Unit": "W/m2"})
                data.append({"Timestamp": cycle_ts, "Device": "Weather", 
                             "Parameter": "DHI_Irradiance", "Value": weather["dhi"], "Unit": "W/m2"})
                data.append({"Timestamp": cycle_ts, "Device": "Weather", 
                             "Parameter": "Ambient_Temp", "Value": weather["temp"], "Unit": "°C"})

            # 3. Pubblicazione MQTT
            if data:
                mqtt_svc.publish(data)
                
                # Snapshot JSON locale di emergenza (per SSH pull)
                try:
                    out_dir = config.get("storage.json_dir", "letture")
                    os.makedirs(out_dir, exist_ok=True)
                    json_fn = os.path.join(out_dir, cycle_ts.strftime("solar_data_%Y%m%d_%H%M.json"))
                    import json
                    with open(json_fn, "w") as f:
                        for row in data:
                            row_copy = row.copy()
                            if isinstance(row_copy["Timestamp"], datetime):
                                row_copy["Timestamp"] = row_copy["Timestamp"].isoformat()
                            f.write(json.dumps(row_copy) + "\n")
                except Exception as e:
                    logger.error("Errore salvataggio JSON locale: %s", e)

            # Health Check
            health.log_poll(success=bool(data))
            
            # Timing
            elapsed = time.time() - t_start
            sleep_time = max(1, interval - elapsed)
            time.sleep(sleep_time)
            
    except KeyboardInterrupt:
        logger.info("Collector fermato dall'utente.")
    finally:
        mqtt_svc.stop()

if __name__ == "__main__":
    run()
