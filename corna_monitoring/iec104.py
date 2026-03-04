"""IEC 60870-5-104 server placeholder for SCADA integration.

This module provides the framework for exposing PV telemetry data via
the IEC 104 protocol, commonly used in SCADA/energy management systems.

Requires: lib60870 Python bindings (not yet available as standard pip package).
When a suitable library becomes available, implement the Server class below.
"""

import logging
from datetime import datetime

from corna_monitoring import config

logger = logging.getLogger(__name__)

# IEC 104 ASDU type IDs
M_ME_NC_1 = 13  # Measured value, short floating point
M_SP_NA_1 = 1   # Single-point information
M_ME_TF_1 = 16  # Measured value, short float with time tag CP56Time2a

# Mapping: Modbus parameter -> IEC 104 IOA (Information Object Address)
PARAMETER_IOA_MAP = {
    "Active_Power": 1001,
    "Input_Power_DC": 1002,
    "Internal_Temperature": 1003,
    "Device_Status": 1004,
    "Daily_Yield": 1005,
    "Insulation_Resistance": 1006,
    "Grid_Frequency": 1007,
    "Phase_A_Voltage": 1008,
    "Phase_B_Voltage": 1009,
    "Phase_C_Voltage": 1010,
    "PV1_Current": 1011,
    "PV2_Current": 1012,
    "Total_Active_Power_Agg": 2001,
    "Daily_Yield_Agg": 2002,
    "Meter_Active_Power": 3001,
    "Storage_SOC": 4001,
}


class IEC104Server:
    """Placeholder IEC 60870-5-104 server.

    To implement:
    1. Install a Python IEC 104 library (e.g., lib60870 bindings)
    2. Override start() to create the server
    3. Use update_value() to push new measurements from the polling loop
    """

    def __init__(self):
        cfg = config.get("iec104", {})
        self.enabled = cfg.get("enabled", False)
        self.port = cfg.get("port", 2404)
        self._values: dict[int, tuple[float, datetime]] = {}

    def start(self):
        if not self.enabled:
            logger.info("IEC 104 disabilitato")
            return

        logger.warning(
            "IEC 104 server non ancora implementato (porta %d). "
            "Richiede libreria lib60870 o equivalente.",
            self.port,
        )
        # TODO: When lib60870 Python bindings are available:
        # self.server = lib60870.Server.create(self.port)
        # self.server.start()

    def update_value(self, parameter: str, value: float, timestamp: datetime | None = None):
        """Update a measurement value in the IEC 104 data model."""
        ioa = PARAMETER_IOA_MAP.get(parameter)
        if ioa is None:
            return

        ts = timestamp or datetime.now()
        self._values[ioa] = (value, ts)
        # TODO: When server is implemented, push the value:
        # asdu = create_asdu(M_ME_TF_1, ioa, value, ts)
        # self.server.enqueue_asdu(asdu)

    def update_from_results(self, results: list[dict]):
        """Batch update from Modbus polling results."""
        for row in results:
            param = row.get("Parameter", "")
            val = row.get("Value")
            if val is not None and isinstance(val, (int, float)):
                self.update_value(param, float(val))

    def stop(self):
        if self.enabled:
            logger.info("IEC 104 server arrestato")
            # TODO: self.server.stop()

    def get_data_model(self) -> dict:
        """Return current data model state for debugging."""
        return {
            ioa: {"value": v, "timestamp": ts.isoformat()}
            for ioa, (v, ts) in self._values.items()
        }
