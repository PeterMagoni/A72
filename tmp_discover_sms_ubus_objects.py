import requests
import json

BASE='http://192.168.6.208/ubus'
USER='admin'
PWD='Corna2025'

def rpc(session, service, method, payload):
    body={'jsonrpc':'2.0','id':1,'method':'call','params':[session,service,method,payload]}
    r=requests.post(BASE,json=body,timeout=25)
    r.raise_for_status()
    return r.json()

login=rpc('00000000000000000000000000000000','session','login',{'username':USER,'password':PWD})
sid=login['result'][1]['ubus_rpc_session']

# list ubus objects containing sms
lst=rpc(sid,'file','exec',{'command':'sh','params':['-c','ubus list | grep -i sms']})
print('LIST_SMS_OBJECTS:', json.dumps(lst)[:12000])

# try listing verbose for each candidate found
stdout = lst.get('result',[None,{}])[1].get('stdout','') if isinstance(lst.get('result'),list) and len(lst.get('result'))>1 else ''
objects=[line.strip() for line in stdout.splitlines() if line.strip()]
for obj in objects[:20]:
    out=rpc(sid,'file','exec',{'command':'ubus','params':['-v','list',obj]})
    print('\nOBJ',obj)
    print(json.dumps(out)[:6000])
