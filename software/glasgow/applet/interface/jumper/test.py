import argparse
from unittest.mock import AsyncMock, Mock, call

from glasgow.abstract import VoltageConflictError
from glasgow.applet import (
    GlasgowAppletError, GlasgowAppletV2TestCase, applet_v2_simulation_test, async_test,
    synthesis_test,
)
from glasgow.applet.control.gpio import ControlGPIOApplet
from glasgow.hardware.assembly import HardwareAssembly
from glasgow.hardware.device import GlasgowDevice, GlasgowDeviceError

from . import JumperApplet, JumperChannel


_EXAMPLE = [
    "LED0#=A1@1.8=B1@3.3,H",
    "LED1=A2=B2,H",
    "LED2#=B3=A3,H",
    "LED3=A4=B4,H",
    "LED4=A5=B5,H",
]


class JumperAppletTestCase(GlasgowAppletV2TestCase, applet=JumperApplet):
    @synthesis_test
    def test_build(self):
        self.assertBuilds(_EXAMPLE, revision="C3")

    def test_bad_channels(self):
        for channel in ("A0", "NC=B0", "A0=", "A0=B0:1", "A0=B0,H,L",
                        "A0=B0,X", "LED0@3.3=B0", "A0=B0@",
                        "A0=LED0,H", "A0=B0@SLED"):
            with self.subTest(channel=channel), self.assertRaises(argparse.ArgumentTypeError):
                JumperChannel.parse(channel)

    def test_voltage_range(self):
        for voltage in ("1.2", "5.5"):
            args = self._parse_args([f"A0@{voltage}=B0"])
            with self.subTest(voltage=voltage):
                with self.assertRaisesRegex(VoltageConflictError, r"1.8\.\.5 V.*C3"):
                    JumperApplet(HardwareAssembly(revision="C3")).build(args)
                JumperApplet(HardwareAssembly(revision="D1")).build(args)

    @async_test
    async def test_mirror_voltage_range(self):
        for revision in ("C3", "D1"):
            with self.subTest(revision=revision):
                assembly = HardwareAssembly(revision=revision)
                JumperApplet(assembly).build(self._parse_args(["A0@SB=B0"]))
                device = Mock(
                    revision=revision,
                    measure_voltage=AsyncMock(return_value=1.2),
                    set_voltage=AsyncMock(),
                    set_alert_tolerance=AsyncMock(),
                    get_voltage=AsyncMock(return_value=1.2),
                )
                device.mirror_voltage = GlasgowDevice.mirror_voltage.__get__(device)
                assembly._running = True
                assembly._device = device

                if revision == "C3":
                    with self.assertRaisesRegex(GlasgowDeviceError, "sense voltage .* too low"):
                        await assembly.configure_ports()
                    device.set_voltage.assert_not_awaited()
                else:
                    await assembly.configure_ports()
                    device.set_voltage.assert_awaited_once_with("A", 1.2)

    def test_duplicate_pins(self):
        with self.assertRaisesRegex(GlasgowAppletError, "pin A0 is used more than once"):
            JumperApplet(HardwareAssembly(revision="C3")).build(
                self._parse_args(["A0=B0", "A0#=B1"]))

    def test_conflicting_channels(self):
        with self.assertRaisesRegex(VoltageConflictError, "port A voltage"):
            JumperApplet(HardwareAssembly(revision="C3")).build(
                self._parse_args(["A0@1.8=B0", "A1@3.3=B1"]))

    def test_shared_bank(self):
        for voltage in ("3.3", "1.8"):
            with self.subTest(voltage=voltage):
                assembly = HardwareAssembly(revision="C3")
                ControlGPIOApplet(assembly).build(argparse.Namespace(supply=voltage, pins="A0"))
                applet = JumperApplet(assembly)
                args = self._parse_args(["A1@3.3=B0", "LED0=A2"])
                if voltage == "3.3":
                    applet.build(args)
                else:
                    with self.assertRaisesRegex(VoltageConflictError, r"control\.gpio.*1\.80"):
                        applet.build(args)

    @async_test
    async def test_configure_ports(self):
        assembly = HardwareAssembly(revision="C3")
        JumperApplet(assembly).build(self._parse_args([
            "LED0#=A0@1.8=B0@SA,H", "A1@1.8=B1#,H", "LED1=A2,L"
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

    @applet_v2_simulation_test(args=["LED0#=A0:1=B0#", "B1=A2"])
    async def test_routes(self, applet, ctx):
        """Exercise two independent channels, fanout, and both input and output inversion."""
        await applet.run(None)
        pin = applet.assembly.get_pin
        for first, second in ((0, 0), (1, 0), (1, 1), (0, 1)):
            ctx.set(pin("B0").i, first)
            ctx.set(pin("A2").i, second)
            self.assertEqual(ctx.get(pin("A0").o), 1 - first)
            self.assertEqual(ctx.get(pin("A1").o), 1 - first)
            self.assertEqual(ctx.get(pin("LED0").o), first)
            self.assertEqual(ctx.get(pin("B1").o), second)

        for output in ("A0", "A1", "LED0", "B1"):
            self.assertEqual(ctx.get(pin(output).oe), 1)

        for source in ("B0", "A2"):
            self.assertEqual(ctx.get(pin(source).oe), 0)
