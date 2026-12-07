"""An example of instantiating several applets without using the CLI.

This can be useful when the overall interaction flow is non-interative and programmatic, or
when embedding the Glasgow toolkit in other Python applications (it is fully usable as a normal
Python library!)

In this demo, your DUT has three interfaces: an SPI Flash with program memory, a UART to
communicate with a CPU in a SoC, and a general purpose pin to reset the SoC (so that the SPI Flash
may be programmed).

Any "new-style" applet (which uses `AbstractAssembly` in its `*Interface` class) can be used in
this fashion. Some applets are "old-style" and haven't been ported to use `AbstractAssembly` yet.
Such applets must be ported first. See the git history for how to do this.

Some examples of applets that can be used in this way are:
    * `jtag-probe`
    * `probe-rs`
    * `uart-analyzer`, `spi-analyzer`, `qspi-analyzer`
"""

import asyncio
import logging

from glasgow.applet.control.gpio import ControlGPIOPorts, GPIOInterface
from glasgow.applet.interface.uart import UARTInterface, UARTPorts
from glasgow.applet.memory._25q import Memory25QInterface, Memory25QPorts
from glasgow.hardware.assembly import HardwareAssembly

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger()


async def main():
    assembly = await HardwareAssembly.find_device()

    # Resolve each applet's pin assignments and configure the I/O banks they use.
    flash_ports = assembly.add_ports(Memory25QPorts,
        {"supply": 3.3, "cs": "A0", "sck": "A1", "io": "A2:5"})
    uart_ports = assembly.add_ports(UARTPorts,
        {"supply": 3.3, "rx": "B0", "tx": "B1"})
    gpio_ports = assembly.add_ports(ControlGPIOPorts,
        {"supply": 3.3, "pins": "B2"})

    spi_rom_iface = Memory25QInterface(logger, assembly, flash_ports)
    uart_iface = UARTInterface(logger, assembly, uart_ports)
    gpio_iface = GPIOInterface(logger, assembly, gpio_ports.pins)

    async with assembly:
        await spi_rom_iface.qspi.clock.set_frequency(1_000_000)
        await uart_iface.set_baud(115200)

        # Hold the SoC in reset while accessing the Flash.
        await gpio_iface.output(0, True)
        await spi_rom_iface.initialize()
        mfg_id, dev_id = await spi_rom_iface.jedec_id()
        print(f"flash ID: {mfg_id:02x},{dev_id:04x}")
        data = await spi_rom_iface.read_data(0x1000, 0x10)
        print(f"program memory: {data.hex()}")

        # Talk to the SoC.
        await gpio_iface.output(0, False)
        await asyncio.sleep(10e-3)
        # Note: A subsequent read does an implicit flush, per the API contract.
        await uart_iface.write(b"INIT?")
        reply = await uart_iface.read(2)
        print(reply.hex()) # b"OK"


if __name__ == "__main__":
    asyncio.run(main())
