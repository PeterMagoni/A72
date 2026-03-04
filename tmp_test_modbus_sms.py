"""Test Modbus SMS sending with PDU mode pre-set on router."""
from pymodbus.client import ModbusTcpClient
import struct
import time

client = ModbusTcpClient('192.168.6.208', port=502, timeout=5)
client.connect()

phone = '+393427922612'
text = 'Test Modbus PDU'

# Encode phone: 10 registers (20 bytes)
phone_bytes = phone.encode('ascii').ljust(20, b'\x00')
phone_regs = list(struct.unpack('>' + 'H' * 10, phone_bytes))

# Encode text: 80 registers (160 bytes)
text_bytes = text.encode('ascii').ljust(160, b'\x00')
text_regs = list(struct.unpack('>' + 'H' * 80, text_bytes))

# Combine: 90 registers starting at 397
all_regs = phone_regs + text_regs
print(f'Writing {len(all_regs)} registers to addr 397')
print(f'Phone regs: {phone_regs[:5]}...')
print(f'Text regs (first 5): {text_regs[:5]}...')

result = client.write_registers(397, all_regs, device_id=1)
print(f'Write result: {result}')
is_err = result.isError() if hasattr(result, 'isError') else 'N/A'
print(f'Write error: {is_err}')

time.sleep(1)

# Trigger send: write 1 to register 396
print('Triggering send (reg 396 = 1)...')
trigger = client.write_register(396, 1, device_id=1)
print(f'Trigger result: {trigger}')
t_err = trigger.isError() if hasattr(trigger, 'isError') else 'N/A'
print(f'Trigger error: {t_err}')

time.sleep(3)

# Read back reg 396 to check status
status = client.read_holding_registers(396, count=1, device_id=1)
if hasattr(status, 'registers'):
    print(f'Status after trigger: {status.registers}')
else:
    print(f'Status error: {status}')

client.close()
print('Done.')
