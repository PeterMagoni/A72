#!/bin/ash
echo "=== SMS log ==="
logread | grep -i "sms\|cmgs\|modbus.*send" | tail -20
echo ""
echo "=== CMGF state ==="
ubus call gsm.modem0 exec '{"command":"AT+CMGF?","timeout":5}'
