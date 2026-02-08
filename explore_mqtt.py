import paho.mqtt.client as mqtt
import time
import sys

# Configurazione del target
BROKER_IP = "192.168.6.77"
PORT = 1883
TIMEOUT = 15  # Secondi di ascolto

def on_connect(client, userdata, flags, rc, properties=None):
    if rc == 0:
        print(f"[*] Connesso con successo al broker {BROKER_IP}")
        # Sottoscrizione a tutti i topic per esplorazione
        client.subscribe("#")
        print("[*] Sottoscritto a tutti i topic (#). In attesa di messaggi...")
    else:
        print(f"[!] Connessione fallita con codice {rc}")

def on_message(client, userdata, msg):
    try:
        payload = msg.payload.decode()
    except:
        payload = f"Binary/Raw: {msg.payload.hex()}"
    
    print(f"\n[TOPIC]: {msg.topic}")
    print(f"[PAYLOAD]: {payload}")

def explore():
    client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = on_connect
    client.on_message = on_message

    print(f"[*] Tentativo di connessione a {BROKER_IP}...")
    try:
        client.connect(BROKER_IP, PORT, 60)
    except Exception as e:
        print(f"[!] Errore di connessione: {e}")
        return

    # Avvio loop in background
    client.loop_start()
    
    print(f"[*] Esplorazione attiva per {TIMEOUT} secondi...")
    time.sleep(TIMEOUT)
    
    client.loop_stop()
    client.disconnect()
    print("\n[*] Esplorazione terminata.")

if __name__ == "__main__":
    explore()
