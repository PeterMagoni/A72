#!/bin/ash
# SMS test v2 - avoid mode conflicts

echo "=== STEP 1: Reset to PDU mode and try send_sms ==="
ubus call gsm.modem0 exec '{"command":"AT+CMGF=0","timeout":5}'
sleep 1
ubus call gsm.modem0 send_sms '{"number":"+393427922612","text":"test pdu"}'
echo "PDU result=$?"

echo ""
echo "=== STEP 2: Switch to text mode and try manual AT+CMGS ==="
ubus call gsm.modem0 exec '{"command":"AT+CMGF=1","timeout":5}'
sleep 1
echo "Sending via exec AT+CMGS..."
ubus call gsm.modem0 exec '{"command":"AT+CMGS=\"+393427922612\"\rtest text\u001a","timeout":15}'
echo "Text result=$?"

echo ""
echo "=== STEP 3: Check extended error ==="
ubus call gsm.modem0 exec '{"command":"AT+CMEE=2","timeout":5}'
sleep 0.5
ubus call gsm.modem0 exec '{"command":"AT+CMGF=0","timeout":5}'
sleep 0.5
ubus call gsm.modem0 send_sms '{"number":"+393427922612","text":"test err"}'
echo "With CMEE result=$?"

echo ""
echo "=== STEP 4: Check network registration ==="
ubus call gsm.modem0 exec '{"command":"AT+CREG?","timeout":5}'
ubus call gsm.modem0 exec '{"command":"AT+CEREG?","timeout":5}'
ubus call gsm.modem0 exec '{"command":"AT+CGSMS?","timeout":5}'

echo ""
echo "=== STEP 5: Try setting CGSMS=3 before send ==="
ubus call gsm.modem0 exec '{"command":"AT+CGSMS=3","timeout":5}'
sleep 1
ubus call gsm.modem0 exec '{"command":"AT+CMGF=0","timeout":5}'
sleep 0.5
ubus call gsm.modem0 send_sms '{"number":"+393427922612","text":"test cgsms3"}'
echo "CGSMS3 result=$?"

echo ""
echo "=== STEP 6: Try IMS SMS route ==="
ubus call gsm.modem0 exec '{"command":"AT+CGSMS=2","timeout":5}'
sleep 1
ubus call gsm.modem0 send_sms '{"number":"+393427922612","text":"test ims"}'
echo "IMS result=$?"

echo ""
echo "=== STEP 7: Force 2G and try ==="
ubus call gsm.modem0 exec '{"command":"AT+COPS=0,0,\"WINDTRE\",0","timeout":15}'
sleep 5
ubus call gsm.modem0 exec '{"command":"AT+COPS?","timeout":5}'
ubus call gsm.modem0 exec '{"command":"AT+CREG?","timeout":5}'
ubus call gsm.modem0 exec '{"command":"AT+CGSMS=1","timeout":5}'
sleep 1
ubus call gsm.modem0 exec '{"command":"AT+CMGF=0","timeout":5}'
sleep 0.5
ubus call gsm.modem0 send_sms '{"number":"+393427922612","text":"test 2g"}'
echo "2G result=$?"

echo ""
echo "=== STEP 8: Restore LTE ==="
ubus call gsm.modem0 exec '{"command":"AT+COPS=0","timeout":15}'

echo ""
echo "=== DONE ==="
