import argparse
import logging
import os
import socket
import sys
import time
import sqlite3
import requests
import json
import asyncio
import threading
import paho.mqtt.client as mqtt
from amqtt.broker import Broker
from datetime import datetime
import pandas as pd

# Optional imports (non disponibili su Raspberry Pi 3B+)
try:
    import matplotlib.pyplot as plt
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False
    plt = None

try:
    from pvlib.location import Location
    from pvlib.pvsystem import PVSystem
    from pvlib.modelchain import ModelChain
    HAS_PVLIB = True
except ImportError:
    HAS_PVLIB = False
    Location = PVSystem = ModelChain = None

# Optional: suppress warnings
import warnings
warnings.filterwarnings('ignore', category=RuntimeWarning)

# --- CONFIGURAZIONE UTENTE ---
WA_PHONE = "+3934XXXXXXX"  # Inserisci il tuo numero
WA_API_KEY = "XXXXXX"      # API Key di CallMeBot
DB_NAME = "solar_monitor.db"

# MQTT Config
MQTT_BROKER = "127.0.0.1"    # Loopback se il broker è interno
MQTT_PORT = 1883             # Porta standard MQTT
MQTT_TOPIC_BASE = "corna_monitoring/telemetry"
MQTT_ENABLED = True
MQTT_EMBEDDED_BROKER = True 

# Credenziali CCI (da immagine Selta)
CCI_USER = "zac"
CCI_PASS = "zac"
CCI_TOPIC = "Selta/#"        # Sottoscrive a tutti i dati Selta

# IEC 60870-5-104 Config (Placeholder per futura implementazione)
IEC_104_ENABLED = False
IEC_104_PORT = 2404

# Parametri Impianto (Zona Bergamo)
LAT, LON = 45.6983, 9.6773 
ALTITUDE = 249
X_TILT = 30       # Inclinazione
X_AZIMUTH = 180   # Orientamento (180=Sud)

# Potenza di Picco per ogni Inverter (kWp) - Personalizza qui
INVERTER_CONFIG = {
    "Inverter_2": {"kwp": 8.0}, 
    "Inverter_8": {"kwp": 36.0}
}
DEFAULT_KWP = 6.0

# Recommended for advanced PVLIB analysis: 300s (5min)
POLLING_INTERVAL = 150 

class ProInverterMonitor:
    def __init__(self, db_path=DB_NAME):
        self.db_path = db_path
        self._prepare_db()
        # Inizializzazione Gemello Digitale (pvlib) — opzionale su Pi
        self.location = None
        if HAS_PVLIB:
            self.location = Location(latitude=LAT, longitude=LON, tz='Europe/Rome', altitude=ALTITUDE)
        
        # MQTT Broker locale (se richiesto)
        if MQTT_EMBEDDED_BROKER:
            self._start_embedded_broker()
            
        # MQTT Client setup (per inviare o ricevere dati dal broker)
        self.mqtt_client = None
        if MQTT_ENABLED:
            try:
                # Se usiamo il broker interno, ci connettiamo a localhost
                target_broker = "127.0.0.1" if MQTT_EMBEDDED_BROKER else MQTT_BROKER
                self.mqtt_client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
                self.mqtt_client.on_message = self._on_mqtt_message
                if CCI_USER:
                    self.mqtt_client.username_pw_set(CCI_USER, CCI_PASS)
                self.mqtt_client.connect(target_broker, MQTT_PORT, 60)
                self.mqtt_client.subscribe(CCI_TOPIC) 
                self.mqtt_client.loop_start()
                print(f"[*] MQTT:{'Broker Locale avviato e ' if MQTT_EMBEDDED_BROKER else ''} Connesso a {target_broker}")
            except Exception as e:
                print(f"[*] MQTT Error: {e}")

    def _start_embedded_broker(self):
        """Avvia il broker amqtt in un thread separato."""
        config = {
            'listeners': {
                'default': {
                    'type': 'tcp',
                    'bind': f'0.0.0.0:{MQTT_PORT}',
                }
            },
            'sys_interval': 10,
            'auth': {
                'allow-anonymous': False,
                'plugins': ['auth_anonymous', 'auth_file'],
                'password-file': '.mqtt_passw' # Useremo un file temporaneo per le password
            }
        }
        
        # Creiamo un file password minimale per amqtt (formato user:password_hash o plain se non plugin)
        # Nota: amqtt gestisce l'auth in modo specifico. Per semplicità in locale, 
        # rimetto allow-anonymous True ma filtreremo nel client, oppure configuriamo auth_file.
        # Proviamo una configurazione più semplice per i test iniziali.
        config['auth']['allow-anonymous'] = True 
        
        def run_broker():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            broker = Broker(config)
            loop.run_until_complete(broker.start())
            loop.run_forever()

        self.broker_thread = threading.Thread(target=run_broker, daemon=True)
        self.broker_thread.start()

    def _on_mqtt_message(self, client, userdata, msg):
        """Gestisce i messaggi in arrivo dal CCI Selta (SeltaFormat) e salva in DB/JSON."""
        try:
            now = datetime.now()
            payload_raw = msg.payload.decode()
            data = json.loads(payload_raw)
            
            # Estrazione dati SeltaFormat
            val = data.get("value_MEf")
            desc = data.get("description", "Unknown")
            point_id = data.get("index", "??")
            
            if val is not None:
                print(f"\n[📥 CCI] {desc} (ID:{point_id}): {val:.2f}")
                
                # 1. Salvataggio nel database
                with sqlite3.connect(self.db_path) as conn:
                    query = """INSERT INTO power_logs (timestamp, device, power_ac, status) 
                               VALUES (?, ?, ?, ?)"""
                    conn.execute(query, (now, f"CCI_{desc}", val, 1))
                
                # 2. Salvataggio in JSON (append)
                try:
                    out_dir = "letture"
                    if not os.path.exists(out_dir):
                        os.makedirs(out_dir)
                    
                    # Nome file giornaliero per i dati MQTT/CCI
                    json_filename = os.path.join(out_dir, now.strftime("mqtt_cci_data_%Y%m%d.json"))
                    log_entry = {
                        "timestamp": now.isoformat(),
                        "topic": msg.topic,
                        "device": f"CCI_{desc}",
                        "value": val,
                        "unit": "V" if "Fase" in desc else "kW", # Esempio di inferenza unità
                        "point_id": point_id,
                        "raw_payload": data
                    }
                    with open(json_filename, "a") as f:
                        f.write(json.dumps(log_entry) + "\n")
                except Exception as je:
                    print(f"[*] MQTT JSON Save Error: {je}")
            
        except Exception as e:
            # Se non è JSON o formato diverso, log del dato grezzo
            print(f"\n[📥 CCI RAW] {msg.topic}: {msg.payload.decode()[:100]}...")
    
    def publish_mqtt(self, results):
        """Pubblica i dati su MQTT."""
        if not self.mqtt_client: return
        
        for row in results:
            device = row['Device'].replace(" ", "_").lower()
            param = row['Parameter'].replace(" ", "_").lower()
            topic = f"{MQTT_TOPIC_BASE}/{device}/{param}"
            
            payload = row['Value']
            if payload is not None:
                try:
                    self.mqtt_client.publish(topic, payload)
                except Exception as e:
                    print(f"[*] MQTT Publish Error: {e}")

    def _setup_model(self, kwp):
        """Configura il modello fisico per uno specifico kWp."""
        if not HAS_PVLIB or not self.location:
            return None
        system = PVSystem(
            surface_tilt=X_TILT, surface_azimuth=X_AZIMUTH,
            module_parameters={'pdc0': kwp * 1000, 'gamma_pdc': -0.004},
            inverter_parameters={'pdc0': kwp * 1000 * 0.96},
            temperature_model_parameters={'a': -3.47, 'b': -0.05, 'deltaT': 3}
        )
        return ModelChain(system, self.location, spectral_model='no_loss', aoi_model='no_loss')

    def _prepare_db(self):
        """Crea la tabella per lo storico se non esiste."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                query = """CREATE TABLE IF NOT EXISTS power_logs (
                    timestamp DATETIME,
                    device TEXT,
                    power_ac REAL,
                    power_dc REAL,
                    temp_inv REAL,
                    status REAL,
                    yield_daily REAL,
                    expected_p REAL,
                    insulation REAL,
                    ghi REAL, dni REAL, dhi REAL,
                    pv1_i REAL, pv1_v REAL,
                    pv2_i REAL, pv2_v REAL,
                    pv3_i REAL, pv3_v REAL,
                    pv4_i REAL, pv4_v REAL,
                    pv5_i REAL, pv5_v REAL,
                    pv6_i REAL, pv6_v REAL,
                    pv7_i REAL, pv7_v REAL,
                    pv8_i REAL, pv8_v REAL,
                    PRIMARY KEY (timestamp, device)
                )"""
                conn.execute(query)
                # Migrate existing DB: add missing pv and weather columns
                existing = {row[1] for row in conn.execute("PRAGMA table_info(power_logs)")}
                
                # PV Strings
                for i in range(1, 9):
                    for suffix in ['i', 'v']:
                        col = f"pv{i}_{suffix}"
                        if col not in existing:
                            conn.execute(f"ALTER TABLE power_logs ADD COLUMN {col} REAL")
                            print(f"[*] DB migrated: added column {col}")
                
                # Weather
                for col in ['ghi', 'dni', 'dhi']:
                    if col not in existing:
                        conn.execute(f"ALTER TABLE power_logs ADD COLUMN {col} REAL")
                        print(f"[*] DB migrated: added column {col}")
        except Exception as e:
            print(f"[*] DB Init Error: {e}")

    def get_weather_data(self):
        """Recupera dati meteo real-time (irraggiamento e temp) da Open-Meteo."""
        url = f"https://api.open-meteo.com/v1/forecast?latitude={LAT}&longitude={LON}&current=temperature_2m,shortwave_radiation,direct_radiation,diffuse_radiation&forecast_days=1"
        try:
            r = requests.get(url, timeout=10)
            data = r.json()['current']
            return {
                'temp': data['temperature_2m'],
                'ghi': data['shortwave_radiation'],
                'dni': data['direct_radiation'],
                'dhi': data['diffuse_radiation']
            }
        except Exception as e:
            print(f"[*] Weather Error: {e}")
            return None

    def get_theoretical_power(self, ts, kwp, weather=None):
        """Calcola la produzione teorica usando Clear Sky o OpenMeteo."""
        if not HAS_PVLIB or not self.location:
            return 0.0
        try:
            mc = self._setup_model(kwp)
            if mc is None:
                return 0.0
            times = pd.DatetimeIndex([ts]).tz_localize('Europe/Rome')
            
            if weather and weather['ghi'] > 0:
                # Usiamo dati reali da OpenMeteo
                conditions = pd.DataFrame({
                    'ghi': [weather['ghi']],
                    'dni': [weather['dni']],
                    'dhi': [weather['dhi']],
                    'temp_air': [weather['temp']],
                    'wind_speed': [1.5]
                }, index=times)
                mc.run_model(conditions)
            else:
                # Fallback su Clear Sky teorico
                clearsky = self.location.get_clearsky(times)
                mc.run_model(clearsky)
                
            return max(0, float(mc.results.ac.iloc[0]))
        except:
            return 0.0

    def send_whatsapp(self, text):
        """Invia notifiche via WhatsApp."""
        if "XXXXXX" in WA_API_KEY: return
        text_enc = requests.utils.quote(text)
        url = f"https://api.callmebot.com/whatsapp.php?phone={WA_PHONE}&text={text_enc}&apikey={WA_API_KEY}"
        try:
            requests.get(url, timeout=10)
        except Exception as e:
            print(f"[*] WhatsApp Error: {e}")

    def save_data(self, results_list):
        """Trasforma i dati Modbus e salva con calcolo meteo OpenMeteo."""
        if not results_list: return 0
        
        # Recupero meteo real-time
        weather = self.get_weather_data()
        if weather:
            ts_weather = results_list[0]['Timestamp']
            results_list.append({"Timestamp": ts_weather, "Device": "Weather", "Parameter": "GHI_Irradiance", "Value": weather['ghi'], "Unit": "W/m2"})
            results_list.append({"Timestamp": ts_weather, "Device": "Weather", "Parameter": "DNI_Irradiance", "Value": weather['dni'], "Unit": "W/m2"})
            results_list.append({"Timestamp": ts_weather, "Device": "Weather", "Parameter": "DHI_Irradiance", "Value": weather['dhi'], "Unit": "W/m2"})
            results_list.append({"Timestamp": ts_weather, "Device": "Weather", "Parameter": "Ambient_Temp", "Value": weather['temp'], "Unit": "°C"})

        df = pd.DataFrame(results_list)
        params_of_interest = {
            'Active_Power': 'power_ac',
            'Input_Power_DC': 'power_dc',
            'Internal_Temperature': 'temp_inv',
            'Device_Status': 'status',
            'Daily_Yield': 'yield_daily',
            'Insulation_Resistance': 'insulation',
            'GHI_Irradiance': 'ghi',
            'DNI_Irradiance': 'dni',
            'DHI_Irradiance': 'dhi',
            'Ambient_Temp': 'temp_ambient',
            'PV1_Current': 'pv1_i', 'PV1_Voltage': 'pv1_v',
            'PV2_Current': 'pv2_i', 'PV2_Voltage': 'pv2_v',
            'PV3_Current': 'pv3_i', 'PV3_Voltage': 'pv3_v',
            'PV4_Current': 'pv4_i', 'PV4_Voltage': 'pv4_v',
            'PV5_Current': 'pv5_i', 'PV5_Voltage': 'pv5_v',
            'PV6_Current': 'pv6_i', 'PV6_Voltage': 'pv6_v',
            'PV7_Current': 'pv7_i', 'PV7_Voltage': 'pv7_v',
            'PV8_Current': 'pv8_i', 'PV8_Voltage': 'pv8_v',
            'Meter_Active_Power': 'meter_p',
            'Storage_SOC': 'battery_soc',
            'Storage_Charge_Discharge_Power': 'battery_p'
        }
        
        filtered = df[df['Parameter'].isin(params_of_interest.keys())].copy()
        if filtered.empty: return 0
        
        filtered['Parameter'] = filtered['Parameter'].map(params_of_interest)
        wide_df = filtered.pivot(index=['Timestamp', 'Device'], columns='Parameter', values='Value').reset_index()
        wide_df.rename(columns={'Timestamp': 'timestamp', 'Device': 'device'}, inplace=True)

        # Filter sentinel PV string currents (I > 25A = Modbus invalid reading)
        # Also filter sentinel voltages (V > 1500V = invalid)
        SENTINEL_CURRENT_MAX = 25.0
        SENTINEL_VOLTAGE_MAX = 1500.0
        for i in range(1, 9):
            i_col = f'pv{i}_i'
            v_col = f'pv{i}_v'
            if i_col in wide_df.columns:
                wide_df.loc[wide_df[i_col] > SENTINEL_CURRENT_MAX, i_col] = None
            if v_col in wide_df.columns:
                wide_df.loc[wide_df[v_col] > SENTINEL_VOLTAGE_MAX, v_col] = None

        total_expected = 0
        final_rows = []

        for _, row in wide_df.iterrows():
            dev = row['device']
            config = INVERTER_CONFIG.get(dev, {"kwp": DEFAULT_KWP})
            kwp = config["kwp"]
            
            # 1. Calcolo Potenza Teorica con Meteo Reale
            expected = self.get_theoretical_power(row['timestamp'], kwp, weather)
            row['expected_p'] = expected
            total_expected += expected
            
            # 2. Calcolo Percentuali MPPT
            p_dc_total = row.get('power_dc', 0)
            # Aumentiamo la soglia a 100W per evitare rumore e divisioni per zero
            if p_dc_total and p_dc_total > 100:
                for i in range(1, 9):
                    v_key, i_key = f'pv{i}_v', f'pv{i}_i'
                    if v_key in row and i_key in row and row[v_key] is not None and row[i_key] is not None:
                        p_string = row[v_key] * row[i_key]
                        perc = (p_string / p_dc_total * 100)
                        # Filtriamo valori impossibili
                        if 0.1 < perc <= 100:
                            if perc > 1.0: # Solo log se significativo
                                print(f"  [MPPT] {dev} String_{i}: {perc:.1f}%")
                            results_list.append({
                                "Timestamp": row['timestamp'], 
                                "Device": dev, 
                                "Parameter": f"String_{i}_Yield_Perc", 
                                "Value": round(perc, 2), 
                                "Unit": "%"
                            })

            # Check Anomalie Real-time (WhatsApp)
            if 'Inverter' in dev:
                if row.get('pv1_i', 0) > 0.5 and row.get('pv2_i', 0) > 0.5:
                    diff = abs(row['pv1_i'] - row['pv2_i']) / max(row['pv1_i'], row['pv2_i'])
                    if diff > 0.20:
                        self.send_whatsapp(f"⚠️ *Allerta Stringhe* ({dev}): Squilibrio del {diff:.1%}")
                
                if row.get('insulation', 1) < 0.5:
                    self.send_whatsapp(f"🛑 *Critico* ({dev}): Isolamento basso ({row['insulation']} MΩ)")

            final_rows.append(row)

        final_df = pd.DataFrame(final_rows)
        try:
            with sqlite3.connect(self.db_path) as conn:
                cols_in_db = [
                    'timestamp', 'device', 'power_ac', 'power_dc', 'temp_inv', 
                    'status', 'yield_daily', 'expected_p', 'insulation',
                    'ghi', 'dni', 'dhi',
                    'pv1_i', 'pv1_v', 'pv2_i', 'pv2_v', 'pv3_i', 'pv3_v', 
                    'pv4_i', 'pv4_v', 'pv5_i', 'pv5_v', 'pv6_i', 'pv6_v', 
                    'pv7_i', 'pv7_v', 'pv8_i', 'pv8_v'
                ]
                final_df[[c for c in final_df.columns if c in cols_in_db]].to_sql('power_logs', conn, if_exists='append', index=False)
        except Exception as e:
            if "UNIQUE constraint failed" not in str(e):
                print(f"[*] DB Save Error: {e}")
        
        return total_expected

    def generate_daily_report(self):
        """Genera grafico e invia report di efficienza serale."""
        if not HAS_MATPLOTLIB:
            print("[*] matplotlib non disponibile, report grafico saltato")
            return
        try:
            with sqlite3.connect(self.db_path) as conn:
                # Prendiamo i dati dell'ultimo giorno
                query = "SELECT * FROM power_logs WHERE device LIKE 'Inverter_%' AND timestamp > datetime('now', '-24 hours')"
                df = pd.read_sql(query, conn, parse_dates=['timestamp'], index_col='timestamp')

            if df.empty: return

            plt.figure(figsize=(12,6))
            for dev in df['device'].unique():
                dev_df = df[df['device'] == dev].resample('15min').mean()
                plt.plot(dev_df.index, dev_df['power_ac'], label=f'{dev} Reale (W)')
            
            # Media dell'atteso (teorico)
            theo_df = df.resample('15min').mean()
            if 'expected_p' in theo_df.columns:
                plt.plot(theo_df.index, theo_df['expected_p'], label='Teorico (Meteo)', linestyle='--', color='red', alpha=0.7)
            
            plt.title(f"Performance Impianto - {datetime.now().strftime('%d/%m/%Y')}")
            plt.ylabel("Potenza (W)")
            plt.xlabel("Ora")
            plt.legend()
            plt.grid(True, which='both', linestyle='--', alpha=0.5)
            plt.tight_layout()
            plt.savefig("daily_report.png")
            plt.close()
            
            # Calcolo PR giornaliero medio (solo ore di luce)
            day_df = df[df['expected_p'] > 100]
            if not day_df.empty:
                real_sum = day_df['power_ac'].sum()
                theo_sum = day_df['expected_p'].sum()
                pr = (real_sum / theo_sum * 100) if theo_sum > 0 else 0
                
                msg = f"📊 *Report Giornaliero corna_monitoring*\nResa Reale: {real_sum/1000/12:.1f} kWh (stimati)\nEfficienza Media (PR): {pr:.1f}%"
                self.send_whatsapp(msg)
                print("[*] Report giornaliero inviato con successo.")
        except Exception as e:
            print(f"[*] Report Error: {e}")

    def run_batch_analysis(self):
        """Analisi avanzata dello storico con pvanalytics."""
        try:
            from pvanalytics.features.clipping import levels
            from pvanalytics.features.quality import outliers, stuck, gaps
            from pvanalytics.features import daytime
        except ImportError:
            return

        try:
            with sqlite3.connect(self.db_path) as conn:
                query = "SELECT * FROM power_logs WHERE device LIKE 'Inverter_%' AND timestamp > datetime('now', '-24 hours')"
                df = pd.read_sql(query, conn, parse_dates=['timestamp'], index_col='timestamp')
            
            if len(df) < 20: return
            
            for dev in df['device'].unique():
                dev_df = df[df['device'] == dev].sort_index().dropna(subset=['power_ac'])
                if dev_df.empty: continue
                
                # 1. Rilevamento Clipping
                clip_mask = levels(dev_df['power_ac'])
                if clip_mask.any():
                    print(f"  [!] {dev}: Rilevato potential clipping ({clip_mask.sum()} intervalli)")

                # 2. Rilevamento Outliers (Z-Score)
                outlier_mask = outliers.zscore(dev_df['power_ac'])
                if outlier_mask.any():
                    print(f"  [!] {dev}: Rilevate {outlier_mask.sum()} anomalie (outliers)")
                
                # 3. Rilevamento Valori Bloccati (Sensore fermo)
                stuck_mask = stuck.stuck_values(dev_df['power_ac'])
                if stuck_mask.any():
                    print(f"  [!] {dev}: Rilevato valore bloccato (sensore stuck?) in {stuck_mask.sum()} punti")

                # 4. Verifica Produzione Notturna (Errori di calibrazione)
                try:
                    # Nota: richiede coordinate per precisione, qui usiamo una logica semplice
                    # Se la potenza è > 0 ma siamo in un orario tipicamente notturno
                    night_mask = (dev_df.index.hour < 5) | (dev_df.index.hour > 21)
                    night_production = dev_df[night_mask & (dev_df['power_ac'] > 10)]
                    if not night_production.empty:
                        print(f"  [!] {dev}: Rilevata produzione anomala notturna ({len(night_production)} punti)")
                except:
                    pass

        except Exception as e:
            print(f"[*] Analysis Error: {e}")

def tcp_probe(host: str, port: int, timeout_s: float = 2.0) -> tuple[bool, str]:
    """Lightweight TCP connectivity probe (no Modbus)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout_s)
    try:
        s.connect((host, port))
        return True, "connected"
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"
    finally:
        try:
            s.close()
        except Exception:
            pass


def _make_tracers(enabled: bool):
    if not enabled:
        return None, None, None

    def trace_packet(is_tx: bool, packet: bytes) -> bytes:
        direction = "TX" if is_tx else "RX"
        print(f"    [{direction} RAW] {packet.hex()}")
        return packet

    def trace_pdu(is_tx: bool, pdu):
        direction = "TX" if is_tx else "RX"
        print(f"    [{direction} PDU] {pdu!r}")
        return pdu

    def trace_connect(is_open: bool) -> None:
        print(f"    [CONNECT] {'open' if is_open else 'close'}")

    return trace_packet, trace_pdu, trace_connect


def make_client(host: str, port: int, *, timeout_s: float, retries: int, trace: bool, framer: str):
    from pymodbus.client import ModbusTcpClient  # type: ignore

    trace_packet, trace_pdu, trace_connect = _make_tracers(trace)

    framer_type = None
    if framer:
        try:
            from pymodbus.framer import FramerType  # type: ignore

            framer_type = {
                "socket": FramerType.SOCKET,
                "rtu": FramerType.RTU,
            }.get(framer.lower(), FramerType.SOCKET)
        except Exception:
            framer_type = None

    if framer_type is not None:
        return ModbusTcpClient(
            host=host,
            port=port,
            timeout=timeout_s,
            retries=retries,
            trace_packet=trace_packet,
            trace_pdu=trace_pdu,
            trace_connect=trace_connect,
            framer=framer_type,
        )

    return ModbusTcpClient(
        host=host,
        port=port,
        timeout=timeout_s,
        retries=retries,
        trace_packet=trace_packet,
        trace_pdu=trace_pdu,
        trace_connect=trace_connect,
    )


def read_input_registers(client, address: int, count: int, slave_id: int):
    # pymodbus keyword changed across versions; try the common variants.
    try:
        return client.read_input_registers(address=address, count=count, device_id=slave_id)
    except TypeError:
        pass
    try:
        return client.read_input_registers(address=address, count=count, slave=slave_id)
    except TypeError:
        try:
            return client.read_input_registers(address=address, count=count, unit=slave_id)
        except TypeError:
            return client.read_input_registers(address=address, count=count)


def read_holding_registers(client, address: int, count: int, slave_id: int):
    try:
        return client.read_holding_registers(address=address, count=count, device_id=slave_id)
    except TypeError:
        pass
    try:
        return client.read_holding_registers(address=address, count=count, slave=slave_id)
    except TypeError:
        try:
            return client.read_holding_registers(address=address, count=count, unit=slave_id)
        except TypeError:
            return client.read_holding_registers(address=address, count=count)


def decode_ascii(registers: list[int]) -> str:
    """Converts registers to a string, stripping null bytes."""
    chars = []
    for reg in registers:
        chars.append(chr(reg >> 8))
        chars.append(chr(reg & 0xFF))
    return "".join(chars).strip("\x00")


def is_invalid(val: int, count: int) -> bool:
    """Checks if the value indicates a non-connected or invalid sensor/parameter."""
    if count == 1:
        # 0xFFFF = 65535, 0xFFFE = 65534, 0x8000 = 32768, 0x7FFF = 32767
        return val in (0xFFFF, 0xFFFE, 0x8000, 0x7FFF)
    if count == 2:
        return val in (0xFFFFFFFF, 0x80000000)
    return False


def decode_u32_be(registers: list[int]) -> int:
    return (registers[0] << 16) + registers[1]


def decode_i32_from_u32(u32: int) -> int:
    return u32 if u32 < (1 << 31) else u32 - (1 << 32)


def _format_huawei_value(raw: int, gain: float | int, unit: str, count: int) -> str:
    if is_invalid(raw, count):
        return "N/A"
    scaled = raw / gain
    return f"{scaled:.2f} {unit}"


def get_scaled_value(raw, gain: float | int, count: int):
    if isinstance(raw, str):
        return raw
    if is_invalid(raw, count):
        return None
    return raw / gain


def _basic_gain_and_unit(address: int, count: int) -> tuple[float | None, str | None, str | None]:
    # Expanded metadata map for Huawei SUN2000 & SmartLogger (V4 2025)
    # Format: address: (gain, unit, description)
    meta = {
        # --- INVERTER INFO (30000+) ---
        30000: (1, "String15", "Model_Name"), 30015: (1, "String10", "Serial_Number"),
        30025: (1, "String10", "PN"), 30070: (1, "", "Model_ID"),
        30073: (1000, "kW", "Rated_Power_Pn"), 30075: (1000, "kW", "Max_Active_Power_Pmax"),
        30077: (1000, "kVA", "Max_Apparent_Power_Smax"),
        30079: (1000, "kVar", "Max_Reactive_Power_Grid_Fed"),
        30081: (1000, "kVar", "Max_Reactive_Power_Grid_Abs"),
        
        # --- CONFIGURATION (31xxx) ---
        31000: (1, "String15", "Hardware_Version"),
        31025: (1, "String15", "Monitoring_Soft_Version"),
        31040: (1, "String15", "Master_DSP_Version"),
        
        # --- RUNNING DATA (32xxx) ---
        32000: (1, "Bitfield16", "Machine_Status"),
        32002: (1, "Bitfield16", "Connection_Status"),
        32008: (1, "Bitfield16", "Alarm_1"), 32009: (1, "Bitfield16", "Alarm_2"), 32010: (1, "Bitfield16", "Alarm_3"),
        
        # --- PV STRINGS (32016 to 32063) ---
        32016: (10, "V", "PV1_Voltage"), 32017: (100, "A", "PV1_Current"),
        32018: (10, "V", "PV2_Voltage"), 32019: (100, "A", "PV2_Current"),
        32020: (10, "V", "PV3_Voltage"), 32021: (100, "A", "PV3_Current"),
        32022: (10, "V", "PV4_Voltage"), 32023: (100, "A", "PV4_Current"),
        32024: (10, "V", "PV5_Voltage"), 32025: (100, "A", "PV5_Current"),
        32026: (10, "V", "PV6_Voltage"), 32027: (100, "A", "PV6_Current"),
        32028: (10, "V", "PV7_Voltage"), 32029: (100, "A", "PV7_Current"),
        32030: (10, "V", "PV8_Voltage"), 32031: (100, "A", "PV8_Current"),
        
        32064: (1000, "kW", "Input_Power_DC"), 
        32066: (10, "V", "Grid_L1_L2_Voltage"), 32067: (10, "V", "Grid_L2_L3_Voltage"), 32068: (10, "V", "Grid_L3_L1_Voltage"),
        32069: (10, "V", "Phase_A_Voltage"), 32070: (10, "V", "Phase_B_Voltage"), 32071: (10, "V", "Phase_C_Voltage"),
        32072: (1000, "A", "Phase_A_Current"), 32074: (1000, "A", "Phase_B_Current"), 32076: (1000, "A", "Phase_C_Current"),
        32078: (1000, "kW", "Peak_Active_Power_Day"),
        32080: (1, "W", "Active_Power"), 
        32082: (1, "Var", "Reactive_Power"),
        32084: (1000, "", "Power_Factor"),
        32085: (100, "Hz", "Grid_Frequency"), 
        32086: (100, "%", "Inverter_Efficiency"),
        32087: (10, "°C", "Internal_Temperature"), 
        32088: (1000, "MΩ", "Insulation_Resistance"), 
        32089: (1, "ENUM", "Device_Status"),
        32090: (1, "", "Fault_Code"),
        32106: (100, "kWh", "Total_Yield"), 
        32114: (100, "kWh", "Daily_Yield"),
        
        # --- ENERGY STORAGE (37xxx) ---
        37001: (1, "W", "Storage_Charge_Discharge_Power"),
        37004: (10, "%", "Storage_SOC"),
        37015: (100, "kWh", "Storage_Daily_Charge"),
        37017: (100, "kWh", "Storage_Daily_Discharge"),
        37022: (10, "°C", "Storage_Temperature"),
        37052: (1, "String10", "Storage_SN"),
        37760: (10, "%", "Storage_System_SOC"),
        37765: (1, "W", "Storage_System_Power"),
        37780: (100, "kWh", "Storage_Total_Charge"),
        37784: (100, "kWh", "Storage_Total_Discharge"),

        # --- POWER METER (37113) ---
        37113: (1, "W", "Meter_Active_Power"), # >0 feeding to grid, <0 from grid
        
        # --- SMARTLOGGER AGGREGATED & CONTROL (ID 10) ---
        40000: (1, "Epoch", "System_Time"),
        40525: (1000, "kW", "Total_Active_Power_Agg"), 
        40544: (1000, "kVar", "Total_Reactive_Power_Agg"), 
        40521: (1000, "kW", "Total_Input_Power_Agg"),
        40562: (10, "kWh", "Daily_Yield_Agg"), 
        40560: (10, "kWh", "Total_Yield_Agg"), 
        40532: (1000, "", "System_Power_Factor_Agg"),
        
        # --- CONTROL REGISTERS (F16) ---
        40120: (10, "kW", "Fixed_Active_Power_Derating"),
        40122: (1000, "PF", "Power_Factor_Setting"),
        40125: (10, "%", "Active_Power_Percentage_Derating"),
        40200: (1, "CMD", "Startup_Command"),
        40201: (1, "CMD", "Shutdown_Command"),
    }
    return meta.get(address, (None, None, None))

def _addr_candidates_from_offset(offset: int, *, base: int = 30000) -> list[int]:
    # Many sources document "offsets" that map to addresses as base+offset, but
    # Huawei docs are often 1-based; in this installation we observed that
    # base+offset+1 is frequently the working address (e.g. 2079->32080).
    return [base + offset, base + offset + 1]


def collect_data(host: str, port: int, device_ids: list[int], args) -> list[dict]:
    import pandas as pd
    results = []
    timestamp = datetime.now()
    
    # Pre-calculate metadata-based ranges for efficient polling
    # For now, we will use a more robust approach: poll everything in the metadata map
    # and use block reads where possible.
    
    # Get all addresses from meta map to ensure we don't miss anything 
    # (temporary call to get the keys)
    full_meta = {}
    for a in range(30000, 41000):
        g, u, d = _basic_gain_and_unit(a, 1)
        if d: full_meta[a] = (g, u, d)

    for dev_id in device_ids:
        client = make_client(
            host,
            port,
            timeout_s=args.timeout,
            retries=args.retries,
            trace=args.trace, 
            framer=args.framer,
        )
        try:
            if not client.connect():
                continue

            # --- DYNAMIC POLLING BASED ON METADATA ---
            # Sort addresses to group them in blocks
            sorted_addrs = sorted(full_meta.keys())
            
            # Additional block scan for internal data if in FULL mode
            if args.full:
                # Poll most common ranges even if not in meta for "discovery"
                blocks = [(32000, 100), (37000, 100), (40500, 70)]
                for start_addr, b_count in blocks:
                    res = read_holding_registers(client, start_addr, b_count, dev_id)
                    if res and not res.isError():
                        for b_idx in range(b_count):
                            curr_addr = start_addr + b_idx
                            if curr_addr in sorted_addrs: continue # handled by meta
                            results.append({
                                "Timestamp": timestamp,
                                "Device": f"{'Logger' if dev_id == 10 else 'Inverter'}_{dev_id}",
                                "Address": curr_addr,
                                "Parameter": f"Raw_Reg_{curr_addr}",
                                "Value": res.registers[b_idx],
                                "Unit": "raw"
                            })
            i = 0
            while i < len(sorted_addrs):
                addr = sorted_addrs[i]
                gain, unit, desc = full_meta[addr]
                
                # Determine how many registers to read (some are 32-bit/multiple)
                # We check the 'unit' or 'desc' for hints or just use 2 for most
                is_32 = addr in [32064, 32072, 32074, 32076, 32078, 32080, 32082, 32106, 32114, 37765, 37001, 37113, 40525, 40544, 40521, 40560, 40562]
                is_str = "String" in (unit or "")
                count = 1
                if is_32: count = 2
                elif is_str: count = int(unit.replace("String", ""))

                # Try to group consecutive registers into one read if they are close
                # (Huawei SmartLogger supports up to ~100 regs per read)
                # For simplicity and reliability with mixed types, we do smaller blocks
                # or individual reads for now to avoid "Illegal Data Address" on gaps.
                
                res = read_holding_registers(client, addr, count, dev_id)
                if res and not res.isError():
                    regs = res.registers
                    val = None
                    if is_str:
                        val = decode_ascii(regs)
                    elif count == 2:
                        val_u32 = decode_u32_be(regs)
                        val = decode_i32_from_u32(val_u32)
                    else:
                        val = regs[0]
                        # Handle signed 16 for specific registers if needed
                        if addr in [32087, 32069, 32070, 32071]:
                            val = decode_i32_from_u32(val << 16) >> 16

                    results.append({
                        "Timestamp": timestamp,
                        "Device": f"{'Logger' if dev_id == 10 else 'Inverter'}_{dev_id}",
                        "Address": addr,
                        "Parameter": desc,
                        "Value": get_scaled_value(val, gain or 1, count),
                        "Unit": unit
                    })
                
                # Increment i, skipping the next address if it was part of a 32-bit pair
                # or a string block
                i += 1
                while i < len(sorted_addrs) and sorted_addrs[i] < addr + count:
                    i += 1

        finally:
            client.close()
            
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="SmartLogger / Huawei Modbus TCP monitor")
    parser.add_argument("host", nargs="?", default="192.168.6.201")
    parser.add_argument("device_id", nargs="?", type=int, default=10, help="Primary device_id (logical addr) to try")
    parser.add_argument(
        "device_ids",
        nargs="?",
        default="",
        help="Optional comma-separated list of device IDs (e.g. 10,2,8)",
    )
    parser.add_argument("--trace", action="store_true", help="Print raw TX/RX and PDU trace")
    parser.add_argument("--debug", action="store_true", help="Enable pymodbus debug logging")
    parser.add_argument("--timeout", type=float, default=1.2, help="Per-request timeout seconds")
    parser.add_argument("--retries", type=int, default=0, help="Modbus retries")
    parser.add_argument("--basic", action="store_true", help="Use minimal register set")
    parser.add_argument("--full", action="store_true", help="Poll ALL discovered registers (Discovery mode)")
    parser.add_argument("--skip-f04", action="store_true", default=True, help="Skip function 04 (default True for SmartLogger)")
    parser.add_argument("--framer", choices=["socket", "rtu"], default="socket", help="Framer type")
    
    # Loop arguments
    parser.add_argument("--loop", action="store_true", help="Run indefinitely every N seconds")
    parser.add_argument("--interval", type=int, default=5, help="Interval for loop mode (seconds)")
    parser.add_argument("--excel", type=str, default="solar_monitor.xlsx", help="Output excel filename")
    parser.add_argument("--json", type=str, default="solar_data.json", help="Output JSON filename")
    
    args = parser.parse_args()

    host = args.host
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.WARNING)

    # Process device IDs
    device_ids_str = args.device_ids or str(args.device_id)
    device_ids = [int(x.strip()) for x in device_ids_str.split(",") if x.strip()]
    seen = set()
    device_ids = [d for d in device_ids if (d not in seen and not seen.add(d))]

    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] corna_monitoring Monitor Starting")
    print(f"- Target: {host}:502")
    print(f"- IDs: {device_ids}")

    if args.loop:
        from pandas import DataFrame
        print(f"[*] Mode: Autonomous Monitoring (Interval: {args.interval}s)")
        print(f"[*] Excel: {args.excel}")
        print(f"[*] Database: {DB_NAME}")
        print(f"[*] Digital Twin: Bergamo (Lat: {LAT}, Lon: {LON})")
        
        monitor = ProInverterMonitor()
        all_data = []
        report_sent_today = False
        
        try:
            while True:
                now = datetime.now()
                # Reset flag report a mezzanotte
                if now.hour == 0: report_sent_today = False
                
                # Controllo ore di luce (07:00 - 17:00)
                if now.hour < 7 or now.hour >= 17:
                    # Report serale alle 21:00 (anche fuori dalle ore di luce)
                    if now.hour == 21 and now.minute == 0 and not report_sent_today:
                        print(f"\n[{now.strftime('%H:%M:%S')}] Generazione report giornaliero...")
                        monitor.generate_daily_report()
                        report_sent_today = True
                    
                    if now.minute % 30 == 0 and now.second < 10:
                        print(f"[{now.strftime('%H:%M:%S')}] Modalità Notte: Monitoraggio in pausa.")
                    time.sleep(10)
                    continue

                t_start = time.time()
                ts_str = now.strftime('%H:%M:%S')
                print(f"[{ts_str}] Polling {device_ids}...", end=" ", flush=True)
                
                try:
                    # Unifichiamo il timestamp per tutto il ciclo di poll
                    cycle_timestamp = datetime.now()
                    new_rows = collect_data(host, 502, device_ids, args)
                    for r in new_rows: r['Timestamp'] = cycle_timestamp
                    
                    if new_rows:
                        # Salva su DB, calcola teorico e analizza
                        theo_p = monitor.save_data(new_rows)
                        monitor.run_batch_analysis()
                        
                        p_ac = sum(r['Value'] for r in new_rows if r['Parameter'] == 'Active_Power' and r['Value'] is not None)
                        
                        # Calcolo PR istantaneo (solo se c'è luce significativa > 50W teorici)
                        pr_inst = (p_ac / theo_p * 100) if theo_p > 50 else 0
                        
                        # Inseriamo i calcoli calcolati nei dati per l'Excel e MQTT
                        if theo_p > 0:
                            new_rows.append({"Timestamp": cycle_timestamp, "Device": "System", "Parameter": "Expected_Power", "Value": round(theo_p, 2), "Unit": "W"})
                            new_rows.append({"Timestamp": cycle_timestamp, "Device": "System", "Parameter": "Performance_Ratio", "Value": round(pr_inst, 2), "Unit": "%"})
                        
                        # Pubblica su MQTT
                        monitor.publish_mqtt(new_rows)
                        
                        # Per evitare di saturare la RAM, teniamo solo gli ultimi 1000 record per l'Excel 
                        # Lo storico completo è comunque nel DB sqlite
                        all_data.extend(new_rows)
                        if len(all_data) > 10000: all_data = all_data[-5000:]
                        
                        print(f"OK (P_AC: {p_ac:.0f}W | Theo: {theo_p:.0f}W | PR: {pr_inst:.1f}%)", end=" ")
                        
                        # Save progress to Excel every cycle
                        try:
                            df = DataFrame(all_data)
                            df['Label'] = df['Device'] + "_" + df['Parameter']
                            # Usiamo pivot_table invece di pivot per gestire eventuali duplicati accidentali
                            pivot_df = df.pivot_table(index='Timestamp', columns='Label', values='Value', aggfunc='first')
                            pivot_df.to_excel(args.excel)
                            print("(Excel OK)", end="")
                        except PermissionError:
                            print("(Excel Locked)", end="")

                        # Save to JSON
                        try:
                            import json
                            # Cartella di output dedicata
                            out_dir = "letture"
                            if not os.path.exists(out_dir):
                                os.makedirs(out_dir)

                            # Prepariamo i dati convertendo i timestamp in stringa
                            json_data = []
                            for r in new_rows:
                                json_row = r.copy()
                                if isinstance(json_row['Timestamp'], datetime):
                                    json_row['Timestamp'] = json_row['Timestamp'].isoformat()
                                json_data.append(json_row)
                            
                            # Generiamo un file diverso per ogni minuto
                            # Formato: solar_data_YYYYMMDD_HHMM.json
                            json_basename = now.strftime("solar_data_%Y%m%d_%H%M.json")
                            json_filename = os.path.join(out_dir, json_basename)
                            
                            with open(json_filename, "a") as f:
                                for row in json_data:
                                    f.write(json.dumps(row) + "\n")
                            print(f"(JSON: {json_filename} OK)", end="")
                        except Exception as e:
                            print(f"(JSON Err: {e})", end="")
                        
                        print("") # New line
                    else:
                        print("No data received.")
                        
                except Exception as e:
                    print(f"ERROR: {e}")
                
                elapsed = time.time() - t_start
                sleep_time = max(0, POLLING_INTERVAL - elapsed)
                time.sleep(sleep_time)
        except KeyboardInterrupt:
            print("\n[*] Stopped.")
            if monitor.mqtt_client:
                monitor.mqtt_client.loop_stop()
                monitor.mqtt_client.disconnect()
            return 0

    # Fallback to single probe mode if not looping
    print("\n[*] Mode: Single Probe")
    monitor = ProInverterMonitor()
    data = collect_data(host, 502, device_ids, args)
    if data:
        monitor.save_data(data)
        monitor.publish_mqtt(data)
        for row in data:
            addr_str = f"({row.get('Address', '????')})"
            val = row['Value']
            val_str = f"{val:>10.2f}" if isinstance(val, (int, float)) else f"{str(val):>10}"
            print(f"  {row['Device']} | {row['Parameter']:<25} {addr_str:<7} | {val_str} {row['Unit']}")
        
        if args.excel:
            try:
                import pandas as pd
                df = pd.DataFrame(data)
                df['Label'] = df['Device'] + "_" + df['Parameter']
                pivot_df = df.pivot(index='Timestamp', columns='Label', values='Value')
                pivot_df.to_excel(args.excel)
                print(f"[*] Results saved to {args.excel}")
            except PermissionError:
                print(f"[!] Error: Impossibile salvare {args.excel}. Chiudi il file se è aperto!")
            except Exception as e:
                print(f"[*] Excel Save Error: {e}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
