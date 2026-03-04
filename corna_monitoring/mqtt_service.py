"""MQTT embedded broker + client for CCI integration."""

import asyncio
import json
import logging
import os
import sqlite3
import threading
from datetime import datetime

from corna_monitoring import config

logger = logging.getLogger(__name__)


class MQTTService:
    """Manages embedded MQTT broker and client connections."""

    def __init__(self, db_path: str | None = None):
        cfg_mqtt = config.mqtt()
        cfg_cci = config.cci()
        cfg_storage = config.storage()

        self.enabled = cfg_mqtt.get("enabled", True)
        self.broker_host = cfg_mqtt.get("broker", "127.0.0.1")
        self.port = cfg_mqtt.get("port", 1883)
        self.topic_base = cfg_mqtt.get("topic_base", "corna_monitoring/telemetry")
        self.embedded = cfg_mqtt.get("embedded_broker", True)

        self.cci_user = config.env("CCI_USER", "")
        self.cci_pass = config.env("CCI_PASS", "")
        self.cci_topic = cfg_cci.get("topic", "Selta/#")

        self.db_path = db_path or cfg_storage.get("database", "solar_monitor.db")
        self.json_dir = cfg_storage.get("json_dir", "letture")

        self.mqtt_client = None
        self.broker_thread = None

    def start(self):
        if not self.enabled:
            logger.info("MQTT disabilitato da configurazione")
            return

        if self.embedded:
            self._start_embedded_broker()

        self._connect_client()

    def _start_embedded_broker(self):
        from amqtt.broker import Broker

        broker_config = {
            "listeners": {
                "default": {"type": "tcp", "bind": f"0.0.0.0:{self.port}"}
            },
            "sys_interval": 10,
            "auth": {"allow-anonymous": True},
        }

        def run_broker():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            broker = Broker(broker_config)
            loop.run_until_complete(broker.start())
            loop.run_forever()

        self.broker_thread = threading.Thread(target=run_broker, daemon=True)
        self.broker_thread.start()
        logger.info("Broker MQTT embedded avviato su porta %s", self.port)

    def _connect_client(self):
        import paho.mqtt.client as mqtt

        target = "127.0.0.1" if self.embedded else self.broker_host
        try:
            self.mqtt_client = mqtt.Client(
                callback_api_version=mqtt.CallbackAPIVersion.VERSION2
            )
            self.mqtt_client.on_message = self._on_message
            if self.cci_user and self.embedded: # Auth solo se broker interno
                self.mqtt_client.username_pw_set(self.cci_user, self.cci_pass)
            
            self.mqtt_client.connect(target, self.port, 60)
            
            # Sottoscrizioni
            self.mqtt_client.subscribe(self.cci_topic)
            self.mqtt_client.subscribe(f"{self.topic_base}/#") # Dati telemetria inverter
            
            self.mqtt_client.loop_start()
            logger.info("MQTT client connesso a %s:%s", target, self.port)
        except Exception as e:
            logger.error("MQTT connection error: %s", e)

    def _on_message(self, client, userdata, msg):
        try:
            topic = msg.topic
            payload_raw = msg.payload.decode()
            now = datetime.now()

            # --- CASO 1: CCI Selta (JSON) ---
            if topic.startswith("Selta"):
                self._handle_cci(payload_raw, now)
            
            # --- CASO 2: Solarnet Telemetry (Plain Value) ---
            elif topic.startswith(self.topic_base):
                self._handle_telemetry(topic, payload_raw, now)

        except Exception as e:
            logger.error("MTTT message handling error: %s", e)

    def _handle_cci(self, payload_raw, now):
        data = json.loads(payload_raw)
        val = data.get("value_MEf")
        desc = data.get("description", "Unknown")
        point_id = data.get("index", "??")

        if val is not None:
            logger.info("[CCI] %s: %.2f", desc, val)
            self._save_to_db(now, f"CCI_{desc}", "power_ac", val)

    def _handle_telemetry(self, topic, payload, now):
        # Format: corna_monitoring/telemetry/{device}/{parameter}
        parts = topic.split("/")
        if len(parts) < 4:
            return
        
        device = parts[2]
        parameter = parts[3]
        
        try:
            # Tenta di convertire in float se possibile
            val = float(payload) if "." in payload or payload.isdigit() else payload
            if payload.lower() in ("true", "false"):
                val = 1.0 if payload.lower() == "true" else 0.0
        except ValueError:
            val = payload

        # Mappatura parametri per DB (usa la stessa logica di Storage)
        from corna_monitoring.storage import PARAMS_MAP
        # Cerchiamo il parametro nella mappa (Reverse o Direct?)
        # PARAMS_MAP è Param_Friendly -> DB_Col
        # Qui arriviamo con param_modbus_style (es. pv1_voltage)
        
        # Lookup case-insensitive in PARAMS_MAP
        db_col = None
        target_param = parameter.lower()
        for k, v in PARAMS_MAP.items():
            if k.lower() == target_param:
                db_col = v
                break
        
        if db_col:
            # logger.debug("MQTT -> DB: %s[%s] = %s", device, db_col, val)
            self._save_to_db(now, device, db_col, val)

    def _save_to_db(self, timestamp, device, column, value):
        if not self.db_path:
            return
        try:
            # Nota: Questo approccio inserisce una riga per ogni parametro.
            # Sarebbe più efficiente fare un buffer e pivot come in Storage.
            # Per ora seguiamo la logica esistente di CCI.
            with sqlite3.connect(self.db_path) as conn:
                # Upsert (SQLite 3.24+): aggiunge o aggiorna la riga per lo stesso timestamp/dispositivo
                query = f"""
                INSERT INTO power_logs (timestamp, device, {column}) 
                VALUES (?, ?, ?)
                ON CONFLICT(timestamp, device) DO UPDATE SET {column} = excluded.{column}
                """
                conn.execute(query, (timestamp, device, value))
        except Exception as e:
            if "UNIQUE" not in str(e): # Ignora duplicati nello stesso secondo
                logger.error("DB async save error: %s", e)

    def publish(self, results):                        "topic": msg.topic,
                        "device": f"CCI_{desc}",
                        "value": val,
                        "unit": "V" if "Fase" in desc else "kW",
                        "point_id": point_id,
                        "raw_payload": data,
                    }
                    with open(json_filename, "a", encoding="utf-8") as f:
                        f.write(json.dumps(log_entry) + "\n")
                except Exception as e:
                    logger.error("JSON save CCI error: %s", e)

        except Exception:
            logger.debug("[CCI RAW] %s: %s", msg.topic, msg.payload.decode()[:100])

    def publish(self, results: list[dict]):
        if not self.mqtt_client:
            return
        for row in results:
            device = row["Device"].replace(" ", "_").lower()
            param = row["Parameter"].replace(" ", "_").lower()
            topic = f"{self.topic_base}/{device}/{param}"
            payload = row["Value"]
            if payload is not None:
                try:
                    self.mqtt_client.publish(topic, payload)
                except Exception as e:
                    logger.error("MQTT publish error: %s", e)

    def stop(self):
        if self.mqtt_client:
            self.mqtt_client.loop_stop()
            self.mqtt_client.disconnect()
            logger.info("MQTT client disconnesso")
