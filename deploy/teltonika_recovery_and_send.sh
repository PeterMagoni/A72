ubus call gsm.modem0 set_sms_mode '{"mode":"text"}'
gsmctl -A 'AT+CMGF=1'
gsmctl --sms --total
/etc/init.d/gsmd restart
sleep 6
ubus -t 12 call gsm.modem0 send_sms '{"number":"00393427922612","text":"TEST SMS RUT240 POST-RECOVERY"}'
echo EXIT:$?
