import argparse
from dataclasses import dataclass

from amaranth import *
from amaranth.lib import io

from glasgow.abstract import GlasgowPin, GlasgowSupply, PullState
from glasgow.applet import GlasgowAppletError, GlasgowAppletV2
from glasgow.support import logging


@dataclass(frozen=True)
class JumperPins:
    pins:   tuple[GlasgowPin, ...]
    supply: GlasgowSupply | None

    @classmethod
    def parse(cls, spec, *, single=False):
        pins_spec, at, voltage = spec.partition("@")
        pins = GlasgowPin.parse(pins_spec)
        if single and len(pins) != 1:
            raise ValueError(f"{pins_spec!r} must select exactly one source pin")
        if not pins:
            raise ValueError("expected at least one connected pin")

        supply = GlasgowSupply.parse(voltage) if at else None
        if at and not any(pin.port.has_supply for pin in pins):
            raise ValueError(f"{pins_spec!r} has no configurable I/O supply")

        return cls(pins, supply)


@dataclass(frozen=True)
class JumperChannel:
    source:  JumperPins
    outputs: tuple[JumperPins, ...]
    pull:    PullState

    @classmethod
    def parse(cls, spec):
        try:
            *output_specs, source_spec = spec.split("=")
            if not output_specs:
                raise ValueError("expected a destination specification to the left of '='")
            source_spec, comma, pull_spec = source_spec.partition(",")
            source = JumperPins.parse(source_spec, single=True)

            match pull_spec:
                case "H": pull = PullState.High
                case "L": pull = PullState.Low
                case "" if not comma: pull = PullState.Float
                case _: raise ValueError("expected input pull 'H' or 'L' after ','")

            if pull.enabled() and not source.pins[0].port.has_supply:
                raise ValueError(f"pin {source.pins[0]} does not support pulls")

            return cls(source, tuple(JumperPins.parse(value) for value in output_specs), pull)
        except ValueError as error:
            raise argparse.ArgumentTypeError(f"{spec!r}: {error}") from None


class JumperChannelComponent(Elaboratable):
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


class JumperApplet(GlasgowAppletV2):
    logger = logging.getLogger(__name__)
    help = "connect pins together or shift logic levels"
    description = """
    Drives one or more outputs from a single input using a combinational FPGA path.
    In each channel, the input is to the right of the last '='. Add '#' to invert a pin
    and append ',H' or ',L' to the input to pull its logical level high or low.
    Append '@VOLTS' (for example '@3.3' or '@SA' to follow sense A) to a pin or output group
    to request a voltage for the I/O banks it uses.
    """

    @classmethod
    def add_build_arguments(cls, parser, access):
        parser.add_argument(
            "channels", nargs="+", metavar="OUT=IN", type=JumperChannel.parse,
            help="route IN to one or more OUTs (e.g. LED0#=A1@1.8=B1@3.3,H)")

    def build(self, args):
        used_pins = set()
        supply_pins = {}
        for channel in args.channels:
            for group in (channel.source, *channel.outputs):
                for pin in group.pins:
                    key = (pin.port, pin.number)
                    if key in used_pins:
                        raise GlasgowAppletError(
                            f"pin {pin.port}{pin.number} is used more than once")
                    used_pins.add(key)
                if group.supply is not None:
                    supply_pins.setdefault(group.supply, []).extend(group.pins)

        with self.assembly.add_applet(self):
            for supply, pins in supply_pins.items():
                self.assembly.use_supply(supply, pins)

            for index, channel in enumerate(args.channels):
                pin, = channel.source.pins
                source = self.assembly.add_port(pin, f"channel_{index}_input")
                if source.direction == io.Direction.Output:
                    raise GlasgowAppletError(f"pin {pin} cannot be used as an input")

                if channel.pull.enabled():
                    self.assembly.set_pin_pull(pin, channel.pull)

                outputs = []
                output_pins = (pin for group in channel.outputs for pin in group.pins)
                for out_index, pin in enumerate(output_pins):
                    output = self.assembly.add_port(pin, f"channel_{index}_output_{out_index}")
                    if output.direction == io.Direction.Input:
                        raise GlasgowAppletError(f"pin {pin} cannot be used as an output")

                    outputs.append(output)

                self.assembly.add_submodule(
                    JumperChannelComponent(source, outputs), name=f"channel_{index}")

    async def run(self, args):
        pass
