# Solarnet / Huawei SmartLogger 3000  Note operative (Modbus TCP & MQTT)

## Contesto ambiente
- **OS**: Windows
- **Python**: Sistema (Conda base) consigliato per dipendenze scientifiche (pvlib, pandas).
- **Librerie Chiave**:
  - pymodbus==3.11.4: Gestione protocollo Modbus.
  - amqtt: Broker MQTT integrato nello script.
  - paho-mqtt: Client per comunicazione interna e messaggistica.
  - pvlib: Digital Twin e modellazione fisica.
  - pvanalytics: Analisi qualità dati (clipping, outliers).
  - requests: Integrazione meteo (Open-Meteo) e notifiche WhatsApp.

## Architettura del Sistema
Il sistema è ora un **Hub Ibrido** che combina polling attivo (Modbus) e ricezione asincrona (MQTT).

### 1. Comunicazione Modbus (Southbound)
- **Target**: 192.168.6.201:502
- **Dispositivi**:
  - 10: SmartLogger (Dati aggregati).
  - 2, 8: Inverter SUN2000 (Dati di macchina).

### 2. Comunicazione MQTT (Infrastructure)
- **Embedded Broker**: Lo script test_smartlogger.py avvia un broker MQTT locale sulla porta 1883.
- **Integrazione CCI (Selta)**: Il Controllore Centrale d''Impianto è configurato per inviare dati al broker.
- **Configurazione CCI**:
  - Host: IP del PC (es. .63)
  - Porta: 1883 (Standard)
  - User/Pass: zac / zac
  - Formato: SeltaFormat (JSON)
- **Topic CCI**: Selta/# (Sottoscrizione automatica).

## Funzionalità Avanzate
### 1. Digital Twin & Meteo
- **Open-Meteo**: Recupero irraggiamento e temperatura real-time per Bergamo.
- **Performance Ratio (PR)**: Calcolo istantaneo confrontando resa reale vs teorica. Valore tipico invernale: >100%.

### 2. Analisi Stringhe (MPPT)
- Monitoraggio della distribuzione della potenza DC tra le stringhe degli inverter.
- **Anomalie Identificate**: Inverter 8, Stringa 2 risulta stagnante (da verificare fisicamente).

### 3. Allerta & Diagnostica
- **WhatsApp**: Notifiche immediate via CallMeBot per squilibrio stringhe o isolamento critico.
- **Isolamento**: Soglia di allerta 0.5 MOhm. Inverter 2 critico a 0.32 MOhm.

## Storage & Logica Dati
- **Excel (solar_monitor.xlsx)**: Report strutturato con dati pivotati.
- **Database (solar_monitor.db)**: Storico centralizzato (tabella power_logs). Salva sia dati Modbus che CCI MQTT.
- **JSON (letture/)**: 
  - solar_data_...json: Snapshot Modbus ogni minuto.
  - mqtt_cci_data_...json: Log dei messaggi ricevuti dal CCI via MQTT.
  - mqtt_archive_...json: Archivio completo tramite mqtt_logger.py.

## Guida all''uso
### Monitoraggio Completo (SmartLogger + Broker MQTT attivo)
```powershell
python test_smartlogger.py 192.168.6.201 10 10,2,8 --loop --interval 30
```

### Strumenti di Supporto
- **explore_mqtt.py**: Per analizzare il traffico grezzo sulla rete MQTT e scoprire nuovi sensori.
- **mqtt_logger.py**: Per mantenere un log continuo di tutto il traffico MQTT in background per audit futuri.

---
*Ultimo aggiornamento: 5 Febbraio 2026*

## Analisi Tecnica (Decoding & Endianness)
- **Big-Endian**: Huawei e Selta utilizzano il formato più significativo per primo. Swap Mode: No Swap.
- **Registro 40525 (U32)**: Potenza Attiva Totale. Lo script unisce due registri da 16 bit e applica un guadagno di /1000 (risultato in kW).
- **SeltaFormat (JSON)**: I messaggi MQTT del CCI vengono decodificati usando il campo value_MEf per il valore e description per il nome del punto dati.

## Troubleshooting
- **(????)**: Indica che il registro non risponde. Verificare il Logical ID del dispositivo.
- **Porta 502**: Assicurarsi che il Modbus TCP sia abilitato sulla WebUI dello SmartLogger.
- **Porta 1883**: Verificare il firewall di Windows per permettere l''ingresso dei dati dal CCI.
