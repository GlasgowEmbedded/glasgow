# The first part of this file must be copied into:
#    .../glasgow/software/glasgow/applet/<group>/<name>/__init__.py
# Afterwards, `pyproject.toml` should be adjusted to make the new applet available via the CLI.

from amaranth import *
from amaranth.lib import wiring, stream, io
from amaranth.lib.wiring import In, Out

from glasgow.support import logging
from glasgow.abstract import AbstractAssembly, GlasgowPin, GlasgowSupply, glasgow_ports
from glasgow.applet import GlasgowAppletV2


__all__ = []


@glasgow_ports
class BoilerplatePorts:
    supply: GlasgowSupply = GlasgowSupply.field()
    """configure I/O standard and power supply"""
    clk: io.PortLike = GlasgowPin.field(power=supply, default=True)
    """clock"""
    data: io.PortLike = GlasgowPin.field(power=supply, width=4, default=True)
    """data lines"""


class BoilerplateComponent(wiring.Component):
    i_stream: In(stream.Signature(8))
    o_stream: Out(stream.Signature(8))

    loopback_en: In(1)

    def __init__(self, ports: BoilerplatePorts):
        self._ports = ports

        super().__init__()

    def elaborate(self, platform):
        m = Module()

        m.submodules.clk_buffer  = io.Buffer("o",  self._ports.clk)
        m.submodules.data_buffer = io.Buffer("io", self._ports.data)

        # ... FPGA-side implementation goes here, for example:

        with m.If(self.loopback_en):
            wiring.connect(m, wiring.flipped(self.i_stream), wiring.flipped(self.o_stream))

        return m


class BoilerplateInterface:
    def __init__(self, logger: logging.Logger, assembly: AbstractAssembly,
                 ports: BoilerplatePorts):
        self._logger = logger
        self._level  = logging.DEBUG if self._logger.name == __name__ else logging.TRACE

        component = assembly.add_submodule(BoilerplateComponent(ports))
        self._pipe = assembly.add_inout_pipe(component.o_stream, component.i_stream)
        self._loopback_en = assembly.add_rw_register(component.loopback_en)

    def _log(self, message: str, *args):
        self._logger.log(self._level, "boilerplate: " + message, *args)

    # ... host-side implementation goes here, for example:

    async def enable_loopback(self):
        self._log("enabling loopback")
        await self._loopback_en.set(1)

    async def do_something(self):
        self._log("doing something")
        await self._pipe.send(b"\xa9")
        await self._pipe.flush()
        return await self._pipe.recv(1)


class BoilerplateApplet(GlasgowAppletV2):
    logger = logging.getLogger(__name__)
    help = "boilerplate applet"
    preview = True
    description = """
    An example of the boilerplate code required to implement a minimal Glasgow applet.

    This example loops a byte back through the FPGA. The clock and data pins illustrate
    how to declare ports for an external device and are unused by the loopback.
    """

    @classmethod
    def add_build_arguments(cls, parser, access):
        access.add_ports_arguments(parser, BoilerplatePorts)

    def build(self, args):
        with self.assembly.add_applet(self):
            ports = self.assembly.add_ports(BoilerplatePorts, args)
            self.boilerplate_iface = BoilerplateInterface(self.logger, self.assembly, ports)

    @classmethod
    def add_setup_arguments(cls, parser):
        pass

    async def setup(self, args):
        await self.boilerplate_iface.enable_loopback()

    @classmethod
    def add_run_arguments(cls, parser):
        pass

    async def run(self, args):
        # Note: In most applets this can be a no-op.
        result = await self.boilerplate_iface.do_something()
        print(f"did something: {result.hex()}")

    @classmethod
    def tests(cls):
        from . import test
        return test.BoilerplateAppletTestCase

# --- test.py ---

# The second part of the file must be copied into:
#    .../glasgow/software/glasgow/applet/<group>/<name>/test.py

from glasgow.applet import GlasgowAppletV2TestCase, synthesis_test, applet_v2_simulation_test

from . import BoilerplateApplet


class BoilerplateAppletTestCase(GlasgowAppletV2TestCase, applet=BoilerplateApplet):
    @synthesis_test
    def test_build(self):
        self.assertBuilds()

    @applet_v2_simulation_test(args="-V 3.3 --clk A0 --data B0:3")
    async def test_loopback(self, applet, ctx):
        result = await applet.boilerplate_iface.do_something()
        self.assertEqual(result, b"\xa9")
