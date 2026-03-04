#!/bin/ash
# Set PDU mode and wait
ubus call gsm.modem0 exec '{"command":"AT+CMGF=0","timeout":5}'
echo "CMGF=0 set, ready for Modbus test"
