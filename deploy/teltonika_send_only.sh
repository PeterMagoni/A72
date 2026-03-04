ubus -t 12 call gsm.modem0 send_sms '{"number":"00393427922612","text":"TEST SMS RUT240 FINAL"}'
echo EXIT:$?
