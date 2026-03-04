ubus -t 10 call gsm.modem0 send_sms '{"number":"00393427922612","text":"TEST RUT240 UBUS"}'
echo EXIT:$?
