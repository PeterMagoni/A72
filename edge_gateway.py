#!/usr/bin/env python3
"""
corna_monitoring Edge Gateway — Ricevitore dati centralizzato.
Gira sul PC, si connette al Raspberry Pi via MQTT e salva i dati nel database locale.
"""

import logging
import time
import sys
from datetime import datetime

from corna_monitoring import config
from corna_monitoring.logger_setup import setup_logging
from corna_monitoring.mqtt_service import MQTTService
from corna_monitoring.storage import Storage

# Configurazione logging
setup_logging()
logger = logging.getLogger("edge_gateway")

def run():
    logger.info("Avvio corna_monitoring Edge Gateway (PC Hub)...")
    
    # Verifica configurazione
    cfg_mqtt = config.mqtt()
    pi_ip = cfg_mqtt.get("broker")
    
    if not pi_ip or pi_ip == "127.0.0.1":
        logger.error("ERRORE: In config.yaml, 'mqtt.broker' deve essere l'IP del Raspberry!")
        sys.exit(1)
        
    logger.info("In attesa di dati dal Raspberry: %s", pi_ip)
    
    # Inizializza lo storage (crea DB se non esiste)
    storage = Storage()
    
    # Inizializza MQTT come Client puro (embedded_broker: false)
    # Forza embedded_broker False per questo processo
    mqtt_svc = MQTTService()
    mqtt_svc.embedded = False 
    mqtt_svc.start()
    
    try:
        while True:
            # Qui il gateway resta in ascolto passivamente.
            # I messaggi vengono gestiti in thread da MQTTService._on_message
            time.sleep(10)
            
    except KeyboardInterrupt:
        logger.info("Gateway fermato dall'utente.")
    finally:
        mqtt_svc.stop()

if __name__ == "__main__":
    run()
