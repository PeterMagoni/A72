#!/bin/ash
# /www/cgi-bin/sms_send - CGI bridge to ubus send_sms
# Accepts POST with number= and text= parameters
# Deploy on Teltonika RUT240 to bypass broken gsmctl

echo "Content-Type: application/json"
echo ""

# Only allow POST
if [ "$REQUEST_METHOD" != "POST" ]; then
    echo '{"ok":false,"error":"method not allowed"}'
    exit 0
fi

# Read POST body
read -r POST_DATA

# Parse URL-encoded params
# number=+393427922612&text=hello
NUMBER=""
TEXT=""

# URL-decode: + to space, %XX to actual bytes
# Compatible with busybox ash (no bash substring syntax)
urldecode() {
    printf '%b' "$(echo "$1" | sed 's/+/ /g; s/%\([0-9A-Fa-f][0-9A-Fa-f]\)/\\x\1/g')"
}

# Parameter extraction
IFS='&'
for PARAM in $POST_DATA; do
    KEY="${PARAM%%=*}"
    VAL="${PARAM#*=}"
    VAL=$(urldecode "$VAL")
    case "$KEY" in
        number) NUMBER="$VAL" ;;
        text)   TEXT="$VAL" ;;
    esac
done
unset IFS

# Validate
if [ -z "$NUMBER" ] || [ -z "$TEXT" ]; then
    echo '{"ok":false,"error":"missing number or text"}'
    exit 0
fi

# Normalize number: 0039... -> +39..., 39... -> +39...
case "$NUMBER" in
    +*) ;; # already E.164
    00*) NUMBER="+${NUMBER#00}" ;;
    39*) NUMBER="+$NUMBER" ;;
    *) NUMBER="+39$NUMBER" ;;
esac

# Sanitize for JSON (escape quotes and backslashes)
NUMBER=$(echo "$NUMBER" | sed 's/\\/\\\\/g; s/"/\\"/g')
TEXT=$(echo "$TEXT" | sed 's/\\/\\\\/g; s/"/\\"/g')

# Ensure PDU mode
ubus call gsm.modem0 exec '{"command":"AT+CMGF=0","timeout":5}' >/dev/null 2>&1
sleep 0.5

# Send SMS via ubus
RESULT=$(ubus call gsm.modem0 send_sms "{\"number\":\"$NUMBER\",\"text\":\"$TEXT\"}" 2>&1)
RET=$?

if echo "$RESULT" | grep -q "sms_used"; then
    USED=$(echo "$RESULT" | grep "sms_used" | tr -dc '0-9')
    echo "{\"ok\":true,\"sms_used\":$USED}"
elif echo "$RESULT" | grep -q "error"; then
    ERR_MSG=$(echo "$RESULT" | grep "error" | head -1 | sed 's/.*"error": *"\([^"]*\)".*/\1/')
    echo "{\"ok\":false,\"error\":\"$ERR_MSG\",\"raw\":\"$(echo $RESULT | tr '"' "'" | tr '\n' ' ')\"}"
else
    echo "{\"ok\":false,\"error\":\"unexpected\",\"raw\":\"$(echo $RESULT | tr '"' "'" | tr '\n' ' ')\"}"
fi
