import argparse
from unittest.mock import AsyncMock, Mock, call

from glasgow.abstract import VoltageConflictError
from glasgow.applet import (
    GlasgowAppletError, GlasgowAppletV2TestCase, async_test, synthesis_test,
)
from glasgow.applet.control.gpio import ControlGPIOApplet
from glasgow.hardware.assembly import HardwareAssembly

from . import LevelShiftApplet, LevelShiftChannel


_EXAMPLE = [
    "LED0#=A1@1.8=B1@3.3,H",
    "LED1=A2=B2,H",
    "LED2#=B3=A3,H",
    "LED3=A4=B4,H",
    "LED4=A5=B5,H",
]


class LevelShiftAppletTestCase(GlasgowAppletV2TestCase, applet=LevelShiftApplet):
    @synthesis_test
    def test_build(self):
        self.assertBuilds(_EXAMPLE, revision="C3")

    def test_bad_channels(self):
        for channel in ("A0", "NC=B0", "A0=", "A0=B0:1", "A0:1=B0", "A0,A1=B0",
                        "A0:0=B0", "A0=B0:0", "A0=B0,H,L",
                        "A0=B0#,H", "A0=B0#", "A0=B0,X", "LED0@3.3=B0", "A0=B0@",
                        "A0=LED0,H", "A0=B0@SLED"):
            with self.subTest(channel=channel), self.assertRaises(argparse.ArgumentTypeError):
                LevelShiftChannel.parse(channel)


    def test_duplicate_pins(self):
        with self.assertRaisesRegex(GlasgowAppletError, "pin A0 is used more than once"):
            LevelShiftApplet(HardwareAssembly(revision="C3")).build(
                self._parse_args(["A0=B0", "A0#=B1"]))

    def test_conflicting_channels(self):
        with self.assertRaisesRegex(VoltageConflictError, "port A voltage"):
            LevelShiftApplet(HardwareAssembly(revision="C3")).build(
                self._parse_args(["A0@1.8=B0", "A1@3.3=B1"]))

    def test_shared_bank(self):
        for voltage in ("3.3", "1.8"):
            with self.subTest(voltage=voltage):
                assembly = HardwareAssembly(revision="C3")
                ControlGPIOApplet(assembly).build(argparse.Namespace(supply=voltage, pins="A0"))
                applet = LevelShiftApplet(assembly)
                args = self._parse_args(["A1@3.3=B0", "LED0=A2"])
                if voltage == "3.3":
                    applet.build(args)
                else:
                    with self.assertRaisesRegex(VoltageConflictError, r"control\.gpio.*1\.80"):
                        applet.build(args)

    @async_test
    async def test_configure_ports(self):
        assembly = HardwareAssembly(revision="C3")
        LevelShiftApplet(assembly).build(self._parse_args([
            "LED0#=A0@1.8=B0@SA,H", "A1#@1.8=B1,L", "LED1=A2,L"
        ]))
        device = Mock(
            set_voltage=AsyncMock(),
            get_voltage=AsyncMock(side_effect={"A": 1.8, "B": 3.3}.__getitem__),
            measure_voltage=AsyncMock(return_value=3.3),
            mirror_voltage=AsyncMock(return_value=3.3),
            set_pulls=AsyncMock(),
        )
        assembly._running = True
        assembly._device = device
        await assembly.configure_ports()

        device.set_voltage.assert_awaited_once_with("A", 1.8)
        device.mirror_voltage.assert_awaited_once_with("B", "A")
        device.set_pulls.assert_has_awaits([call("A", {2}, set()), call("B", {1}, {0})],
                                          any_order=True)
