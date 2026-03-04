# Solarnet Monitoring - Copilot Instructions

## Environment & Dependencies
- **OS**: Windows. Use system Python (Conda base).
- **Core Libs**: `pymodbus==3.11.4`, `pvlib`, `pandas`, `requests`, `pvanalytics`, `paho-mqtt`.
- **Modbus API**: Use `device_id=` for unit/slave ID in `pymodbus.client.read_holding_registers`.

## Architecture: Huawei SmartLogger 3000A
- **Role**: Modbus TCP Proxy (Port 502) at `192.168.6.201`.
- **Physical Address Calculation**: Base `30000` + `offset` + `1`. Use **Read Holding Registers (F03)**.
- **Devices (Logical IDs)**:
  - `10`: Aggregated Data (SmartLogger internal).
  - `2`: Inverter 1 (SUN2000-8KTL, 8kWp).
  - `8`: Inverter 2 (SUN2000-36KTL, 36kWp).

## Data Flow & Storage
- **Acquisition**: `test_smartlogger.py` polls Modbus and starts a local MQTT broker (Port 1883).
- **MQTT Bridging**: 
  - Subscribes to `cci/+` (Controllore Centrale d'Impianto data).
  - Publishes Modbus telemetry to `solarnet/telemetry/{device_id}/{parameter}`.
- **Persistence**: 
  - `solar_monitor.db`: SQLite with `power_logs` table (Timestamp, ID, Power, Yield, Status).
  - `letture/*.json`: Daily snapshot files for raw data auditing.
- **Analysis**: `analyze_data.py` calculates Performance Ratio (PR) and generates `analisi_performance.png`.

## Technical Specs & Decoding
- **Endianness**: Big-Endian (BE) for both bytes and words.
- **Types & Decoding**:
  - `U16/I16`: 1 register.
  - `U32/I32`: 2 registers. Use `BinaryPayloadDecoder.fromRegisters(res.registers, byteorder=Endian.Big, wordorder=Endian.Big)`.
- **Scaling (Gains)**:
  - **Daily Yield**: Slave 10 is `/10`; Slaves 2/8 are `/100`.
  - **Power AC**: Slave 10 is `/1000` (kW); Slaves 2/8 are `/1` (W).
  - **Voltage/Current**: Voltage `/10`, Current `/1000`.

## Critical Thresholds & Alerts
- **Insulation**: Resistance `< 0.5 MΩ` triggers WhatsApp alert via CallMeBot.
- **String Imbalance**: Alert if `PV1_Current` vs `PV2_Current` deviation `> 20%` during peak sunlight.
- **PR Anomaly**: Alert if PR `> 1.4` (140%), indicating potential metadata/scaling error.

## Key Register Map Reference
- **Common (All IDs)**: `32080` (2 reg, i32): Active Power, `32114` (2 reg, u32): Daily Yield.
- **Inverter Specific**: `32016` (1 reg, i16): PV1 Voltage, `32088` (1 reg, u16): Insulation, `37760` (1 reg, u16): SOC.
- **Aggregated (ID 10)**: `40525` (2 reg, u32): Total AC Power (kW), `40562` (2 reg, u32): Total Daily Yield (kWh).
