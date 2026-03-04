import requests

BASE='http://192.168.6.208/ubus'
USER='admin'
PWD='Corna2025'


def rpc(session, service, method, payload):
    body={'jsonrpc':'2.0','id':1,'method':'call','params':[session,service,method,payload]}
    r=requests.post(BASE,json=body,timeout=20)
    r.raise_for_status()
    return r.json()

login=rpc('00000000000000000000000000000000','session','login',{'username':USER,'password':PWD})
print('login=',login)
sid=login['result'][1]['ubus_rpc_session']

send=rpc(sid,'gsm.modem0','send_sms',{'number':'00393427922612','text':'TEST_JSONRPC_SEND_SMS'})
print('send=',send)
