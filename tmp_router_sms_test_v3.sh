#!/bin/ash
# SMS test v3 - clean confirmation + Modbus test

echo "=== 1. Clean ubus send (PDU mode) ==="
ubus call gsm.modem0 exec '{"command":"AT+CMGF=0","timeout":5}'
sleep 1
ubus call gsm.modem0 send_sms '{"number":"+393427922612","text":"Conferma ubus OK"}'
echo "ubus_ret=$?"

echo ""
echo "=== 2. Check modem state after send ==="
ubus call gsm.modem0 exec '{"command":"AT+CMGF?","timeout":5}'
ubus call gsm.modem0 exec '{"command":"AT+CGSMS?","timeout":5}'

echo ""
echo "=== 3. Check recent SMS error log ==="
logread | grep -i "sms\|cmgs\|cmgf" | tail -20

echo ""
echo "=== DONE ==="
