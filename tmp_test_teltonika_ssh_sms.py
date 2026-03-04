import paramiko

HOST='192.168.6.208'
USER='admin'
PASSWORD='Corna2025'

cmds=[
    'uname -a',
    'which gsmctl || true',
    'gsmctl -h 2>&1 | head -n 40 || true',
    "ubus list | grep -i 'gsm.modem0' || true",
    "ubus -v list gsm.modem0 2>/dev/null | grep -E 'send_sms|set_sms_mode' || true",
    "ubus call gsm.modem0 set_sms_mode '{\"mode\":\"text\"}'",
    "ubus call gsm.modem0 send_sms '{\"number\":\"00393427922612\",\"text\":\"TEST_FROM_ROUTER_UBUS\"}'",
]

c=paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
try:
    c.connect(HOST, username=USER, password=PASSWORD, timeout=10, look_for_keys=False, allow_agent=False)
except Exception as e:
    print('SSH_CONNECT_FAIL', repr(e))
    raise

for cmd in cmds:
    print('\nCMD:', cmd)
    stdin, stdout, stderr = c.exec_command(cmd, timeout=30)
    out=stdout.read().decode('utf-8','replace')
    err=stderr.read().decode('utf-8','replace')
    code=stdout.channel.recv_exit_status()
    print('exit=',code)
    if out.strip():
        print(out)
    if err.strip():
        print('STDERR:\n'+err)

c.close()
