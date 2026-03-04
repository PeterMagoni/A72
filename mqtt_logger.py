import paho.mqtt.client as mqtt
import json
import os
from datetime import datetime
import time

# --- CONFIGURAZIONE ---
BROKER_IP = "192.168.6.77"  # IP del Broker (o 127.0.0.1 se gira lo script principale)
PORT = 1883
TOPICS = ["Selta/#", "corna_monitoring/telemetry/#"] # Topic da monitorare
OUTPUT_DIR = "letture"
USER = "zac"
PASS = "zac"

def on_connect(client, userdata, flags, rc, properties=None):
    if rc == 0:
        print(f"[*] Connesso a {BROKER_IP}. In ascolto dei topic: {TOPICS}")
        for topic in TOPICS:
            client.subscribe(topic)
    else:
        print(f"[!] Errore connessione (Codice: {rc})")

def on_message(client, userdata, msg):
    now = datetime.now()
    try:
        payload_str = msg.payload.decode()
        # Prova a fare il parse if JSON
        try:
            payload = json.loads(payload_str)
        except:
            payload = payload_str
            
        print(f"[{now.strftime('%H:%M:%S')}] Ricevuto su {msg.topic}")

        # Preparazione log
        log_entry = {
            "timestamp": now.isoformat(),
            "topic": msg.topic,
            "payload": payload
        }

        # Salvataggio su file JSON giornaliero
        if not os.path.exists(OUTPUT_DIR):
            os.makedirs(OUTPUT_DIR)
            
        filename = os.path.join(OUTPUT_DIR, now.strftime("mqtt_archive_%Y%m%d.json"))
        with open(filename, "a") as f:
            f.write(json.dumps(log_entry) + "\n")
            
    except Exception as e:
        print(f"[!] Errore salvataggio: {e}")

def start_logger():
    client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = on_connect
    client.on_message = on_message
    
    if USER:
        client.username_pw_set(USER, PASS)

    print(f"[*] Avvio logger MQTT su {BROKER_IP}...")
    try:
        client.connect(BROKER_IP, PORT, 60)
        client.loop_forever() # Rimane in ascolto indefinitamente
    except KeyboardInterrupt:
        print("\n[*] Logger interrotto dall'utente.")
    except Exception as e:
        print(f"[!] Errore critico: {e}")

if __name__ == "__main__":
    start_logger()
