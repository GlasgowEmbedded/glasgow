import argparse
from dataclasses import dataclass

from amaranth import *
from amaranth.lib import io

from glasgow.abstract import GlasgowPin, GlasgowSupply, PullState
from glasgow.applet import GlasgowAppletError, GlasgowAppletV2
from glasgow.support import logging


@dataclass(frozen=True)
class LevelShiftPin:
    pin:    GlasgowPin
    supply: GlasgowSupply | None

    @classmethod
    def parse(cls, spec):
        pin_spec, at, voltage = spec.partition("@")
        if ":" in pin_spec or "," in pin_spec:
            raise ValueError(f"{pin_spec!r} must specify a single pin")
        pins = GlasgowPin.parse(pin_spec)
        if not pins:
            raise ValueError("expected a connected pin")
        pin, = pins

        supply = GlasgowSupply.parse(voltage) if at else None
        if at and not pin.port.has_supply:
            raise ValueError(f"{pin_spec!r} has no configurable I/O supply")

        return cls(pin, supply)


@dataclass(frozen=True)
class LevelShiftChannel:
    source:  LevelShiftPin
    outputs: tuple[LevelShiftPin, ...]
    pull:    PullState

    @classmethod
    def parse(cls, spec):
        try:
            *output_specs, source_spec = spec.split("=")
            if not output_specs:
                raise ValueError("expected a destination specification to the left of '='")
            source_spec, comma, pull_spec = source_spec.partition(",")
            source = LevelShiftPin.parse(source_spec)
            if source.pin.invert:
                raise ValueError("only outputs can be inverted")

            match pull_spec:
                case "H": pull = PullState.High
                case "L": pull = PullState.Low
                case "" if not comma: pull = PullState.Float
                case _: raise ValueError("expected input pull 'H' or 'L' after ','")

            if pull.enabled() and not source.pin.port.has_supply:
                raise ValueError(f"pin {source.pin} does not support pulls")

            return cls(source, tuple(LevelShiftPin.parse(value) for value in output_specs), pull)
        except ValueError as error:
            raise argparse.ArgumentTypeError(f"{spec!r}: {error}") from None


class LevelShiftChannelComponent(Elaboratable):
    def __init__(self, source, outputs):
        self._source  = source
        self._outputs = outputs

    def elaborate(self, platform):
        m = Module()

        m.submodules.source = source = io.Buffer("i", self._source)
        for index, port in enumerate(self._outputs):
            m.submodules[f"output_{index}"] = output = io.Buffer("o", port)
            m.d.comb += output.o.eq(source.i)

        return m


class LevelShiftApplet(GlasgowAppletV2):
    logger = logging.getLogger(__name__)
    help = "connect pins together or shift logic levels"
    description = """
    Drives one or more outputs from a single input using a combinational FPGA path.
    In each channel, the input is to the right of the last '='. Each input or output
    must be a single pin. Append '#' to an output to invert it. Append ',H' or ',L' to
    the input to enable a pull-up or pull-down, respectively.
    Append '@VOLTS' (for example '@3.3' or '@SA' to follow sense A) to a pin to request
    a voltage for its I/O bank.
    """

    @classmethod
    def add_build_arguments(cls, parser, access):
        parser.add_argument(
            "channels", nargs="+", metavar="OUT=IN", type=LevelShiftChannel.parse,
            help="route IN to one or more OUTs (e.g. LED0#=A1@1.8=B1@3.3,H)")

    def build(self, args):
        used_pins = set()
        supply_pins = {}
        for channel in args.channels:
            for endpoint in (channel.source, *channel.outputs):
                pin = endpoint.pin
                key = (pin.port, pin.number)
                if key in used_pins:
                    raise GlasgowAppletError(
                        f"pin {pin.port}{pin.number} is used more than once")
                used_pins.add(key)
                if endpoint.supply is not None:
                    supply_pins.setdefault(endpoint.supply, []).append(pin)

        with self.assembly.add_applet(self):
            for supply, pins in supply_pins.items():
                self.assembly.use_supply(supply, pins)

            for index, channel in enumerate(args.channels):
                pin = channel.source.pin
                source = self.assembly.add_port(pin, f"channel_{index}_input")
                if source.direction == io.Direction.Output:
                    raise GlasgowAppletError(f"pin {pin} cannot be used as an input")

                if channel.pull.enabled():
                    self.assembly.set_pin_pull(pin, channel.pull)

                outputs = []
                for out_index, endpoint in enumerate(channel.outputs):
                    pin = endpoint.pin
                    output = self.assembly.add_port(pin, f"channel_{index}_output_{out_index}")
                    if output.direction == io.Direction.Input:
                        raise GlasgowAppletError(f"pin {pin} cannot be used as an output")

                    outputs.append(output)

                self.assembly.add_submodule(
                    LevelShiftChannelComponent(source, outputs), name=f"channel_{index}")

    async def run(self, args):
        pass
