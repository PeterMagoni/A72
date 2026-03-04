#!/bin/ash
# SMS test script - runs directly on Teltonika RUT240

echo "=== METHOD A: ubus exec AT+CMGF=1 ==="
ubus call gsm.modem0 exec '{"command":"AT+CMGF=1","timeout":5}'
echo "ret=$?"

echo ""
echo "=== METHOD B: ubus exec AT+CSCA? (SMSC check) ==="
ubus call gsm.modem0 exec '{"command":"AT+CSCA?","timeout":5}'
echo "ret=$?"

echo ""
echo "=== METHOD C: ubus exec AT+CPMS? (storage) ==="
ubus call gsm.modem0 exec '{"command":"AT+CPMS?","timeout":5}'
echo "ret=$?"

echo ""
echo "=== METHOD D: ubus send_sms ==="
ubus call gsm.modem0 send_sms '{"number":"+393427922612","text":"test ubus"}'
echo "ret=$?"

echo ""
echo "=== METHOD E: gsmctl send ==="
gsmctl -S -s "+393427922612 test gsmctl"
echo "ret=$?"

echo ""
echo "=== METHOD F: direct serial AT+CMGS ==="
# Set text mode first
echo -ne "AT+CMGF=1\r" > /dev/ttyUSB2
sleep 1
# Read response
head -c 100 < /dev/ttyUSB2 &
READER=$!
sleep 0.5
kill $READER 2>/dev/null

# Try sending
echo -ne "AT+CMGS=\"+393427922612\"\r" > /dev/ttyUSB2
sleep 2
echo -ne "Test serial\x1a" > /dev/ttyUSB2
sleep 5
head -c 200 < /dev/ttyUSB2 &
READER2=$!
sleep 1
kill $READER2 2>/dev/null

echo ""
echo "=== METHOD G: microcom approach ==="
which microcom 2>/dev/null && echo "microcom available" || echo "microcom NOT available"
which socat 2>/dev/null && echo "socat available" || echo "socat NOT available"

echo ""
echo "=== DONE ==="
