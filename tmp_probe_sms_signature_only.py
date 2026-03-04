import requests
import json

BASE='http://192.168.6.208/ubus'
USER='admin'
PWD='Corna2025'

def rpc(session, service, method, payload):
    body={'jsonrpc':'2.0','id':1,'method':'call','params':[session,service,method,payload]}
    r=requests.post(BASE,json=body,timeout=20)
    r.raise_for_status()
    return r.json()

login=rpc('00000000000000000000000000000000','session','login',{'username':USER,'password':PWD})
sid=login['result'][1]['ubus_rpc_session']

out=rpc(sid,'file','exec',{'command':'sh','params':['-c','ubus -v list gsm.modem0 | grep -i sms']})
print(json.dumps(out,indent=2)[:12000])
