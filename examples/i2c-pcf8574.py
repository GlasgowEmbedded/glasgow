"""
An example of a script that can be used with the script mode.

This will read and write the pins of a PCF8574. Once connected, run:

    glasgow script i2c-pcf8574.py i2c-controller -V 3.3
"""

# read pin values
print('I/O pin state: 0b{:08b}'.format((await i2c_iface.read(0x20, 1))[0]))

# write pin values
await i2c_iface.write(0x20, b"\x55")

# power down the device after use
ports = {pin.port.value for pin in args.scl + args.sda}
await device.set_voltage("".join(sorted(ports)), 0)
