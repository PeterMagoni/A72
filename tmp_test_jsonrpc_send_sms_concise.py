import requests

BASE='http://192.168.6.208/ubus'

def rpc(session, service, method, payload):
    body={'jsonrpc':'2.0','id':1,'method':'call','params':[session,service,method,payload]}
    r=requests.post(BASE,json=body,timeout=20)
    r.raise_for_status()
    return r.json()

login=rpc('00000000000000000000000000000000','session','login',{'username':'admin','password':'Corna2025'})
print('login_result=', login.get('result',[None])[0])
sid=login['result'][1]['ubus_rpc_session']

for payload in [
    {'number':'00393427922612','text':'TEST_SMS_A'},
    {'number':'+393427922612','text':'TEST_SMS_B'},
    {'number':'3427922612','text':'TEST_SMS_C'},
]:
    res=rpc(sid,'gsm.modem0','send_sms',payload)
    print('payload=',payload,'->',res)
