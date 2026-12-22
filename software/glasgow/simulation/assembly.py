from __future__ import annotations

from typing import Any, override
from collections.abc import AsyncGenerator
from collections.abc import Buffer, Generator
from contextlib import contextmanager
from functools import reduce
import dataclasses

from amaranth import *
from amaranth.lib import io, wiring
from amaranth.sim import Simulator, SimulatorContext

from glasgow.support import logging
from glasgow.abstract import (AbstractAssembly, AbstractInOutPipe, AbstractInPipe, AbstractOutPipe,
                              AbstractRORegister, AbstractRWRegister,
                              DRAMOptions, GlasgowPin, GlasgowPort, GlasgowVio, PullState)
from glasgow.gateware import octoram


__all__ = ["SimulationPipe", "SimulationRORegister", "SimulationRWRegister", "SimulationAssembly"]


logger = logging.getLogger(__name__)


class SimulationPipe(AbstractInOutPipe):
    def __init__(self, parent, *, i_buffer, o_buffer):
        self._parent   = parent
        self._i_buffer = i_buffer
        self._o_buffer = o_buffer

    @property
    def readable(self) -> int | None:
        return len(self._i_buffer)

    async def recv(self, length: int) -> memoryview:
        if self._i_buffer is None:
            raise TypeError("recv() called on an out pipe")
        if length <= 0:
            raise ValueError(f"length must be positive, not {length}")
        while len(self._i_buffer) < length:
            _clk_hit, rst_hit = await self._parent._context.tick()
            assert not rst_hit
        data = self._i_buffer[:length]
        del self._i_buffer[:length]
        return memoryview(data)

    async def recv_until(self, delimiter: bytes) -> bytes:
        if self._i_buffer is None:
            raise TypeError("recv_until() called on an out pipe")
        if len(delimiter) < 1:
            raise ValueError("delimiter must not be empty")
        while delimiter not in self._i_buffer:
            _clk_hit, rst_hit = await self._parent._context.tick()
            assert not rst_hit
        length = self._i_buffer.index(delimiter) + len(delimiter)
        data = self._i_buffer[:length]
        del self._i_buffer[:length]
        return bytes(data)

    @property
    def writable(self) -> int | None:
        return None

    async def send(self, data: Buffer):
        if self._o_buffer is None:
            raise TypeError("send() called on an in pipe")
        self._o_buffer.extend(data)

    async def flush(self, *, _wait=True):
        if self._o_buffer is None:
            raise TypeError("flush() called on an in pipe")
        while len(self._o_buffer) > 0:
            _clk_hit, rst_hit = await self._parent._context.tick()
            assert not rst_hit

    async def reset(self):
        self._i_buffer.clear()
        self._o_buffer.clear()

    async def detach(self) -> tuple[int, int]:
        raise NotImplementedError


class SimulationRORegister(AbstractRORegister):
    def __init__(self, parent, signal):
        self._parent = parent
        self._signal = signal

    async def get(self):
        return self._parent._context.get(self._signal)

    @property
    def shape(self):
        return self._signal.shape()


class SimulationRWRegister(SimulationRORegister, AbstractRWRegister):
    async def set(self, value):
        self._parent._context.set(self._signal, value)


class SimulationPad:
    def __init__(self, pin: GlasgowPin):
        self.name   = pin.location
        self.strong = io.SimulationPort("io", 1, invert=pin.invert, name=pin.location)
        self.weak0  = Signal()
        self.weak1  = Signal()

    def set_pull(self, ctx: SimulatorContext, state: PullState):
        ctx.set(self.weak0, state == PullState.Low)
        ctx.set(self.weak1, state == PullState.High)

    def __repr__(self):
        return f"<SimulationPad {self.name}>"


class SimulationNet:
    def __init__(self, pads: list[SimulationPad]):
        self._pads = pads

    @classmethod
    def from_pad(cls, pad: SimulationPad):
        return cls([pad])

    @classmethod
    def from_nets(cls, nets: list[SimulationNet]):
        return cls(reduce(lambda a, b: a + b, [net._pads for net in nets]))

    def lower(self, m: Module):
        if len(self._pads) == 1:
            return

        has_strong0 = Cat(Mux(pad.strong.oe, pad.strong.o == 0, 0) for pad in self._pads).any()
        has_strong1 = Cat(Mux(pad.strong.oe, pad.strong.o == 1, 0) for pad in self._pads).any()
        has_weak0   = Cat(pad.weak0 for pad in self._pads).any()
        has_weak1   = Cat(pad.weak1 for pad in self._pads).any()

        value = Signal(name="_".join(pad.name for pad in self._pads))
        with m.If(has_strong0 | has_strong1):
            m.d.comb += value.eq(has_strong1)
        with m.Elif(has_weak0 | has_weak1):
            m.d.comb += value.eq(has_weak1)
        for pad in self._pads:
            m.d.comb += pad.strong.i.eq(value)

        m.d.comb += Assert(
            ~(has_strong0 & has_strong1),
            Format(
                f"electrical contention on simulation net: "
                f"{' '.join(f'{pad.name}.oe={{{n}[0]}} {pad.name}.o={{{n}[1]}}'
                   for n, pad in enumerate(self._pads))}",
                *((pad.strong.oe, pad.strong.o) for pad in self._pads)
            )
        )
        m.d.comb += Assert(
            (has_strong0 | has_strong1) | ~(has_weak0 & has_weak1),
            Format(
                f"indeterminate value on simulation net: "
                f"{' '.join(f'{pad.name}.weak0={{{n}[0]}} {pad.name}.weak1={{{n}[1]}}'
                   for n, pad in enumerate(self._pads))}",
                *((pad.weak0, pad.weak1) for pad in self._pads)
            )
        )

    def __hash__(self):
        return id(self)

    def __eq__(self, other):
        return self is other

    def __repr__(self):
        return f"<SimulationNet {' '.join(pad.name for pad in self._pads)}>"


class SimulationAssembly(AbstractAssembly):
    def __init__(self):
        self._logger   = logger
        self._leds     = dict[str, Signal]()                 # name to signal
        self._pads     = dict[str, SimulationPad]()          # location to pad
        self._nets     = dict[str, SimulationNet]()          # location to net, nets may be shared
        self._pulls    = dict[str, PullState]()              # location to state
        self._modules  = list[tuple[Elaboratable, str]]()    # (elaboratable, name)
        self._benches  = list[tuple[AsyncGenerator, bool]]() # (constructor, background)
        self._memories = 0
        self.__context = None

    @property
    @override
    def sys_clk_period(self) -> float: # TODO: migrate to `amaranth.hdl.Period`
        # Reduced from 36 or 48 MHz to 1 MHz to improve test performance.
        return 1/1000000

    @contextmanager
    @override
    def add_applet(self, applet: Any) -> Generator[None]:
        self._logger = applet.logger
        try:
            yield
        finally:
            self._logger = logger

    @override
    def add_platform_pin(self, pin: GlasgowPin, port_name: str) -> io.PortLike:
        self._pads[pin.location] = pad = SimulationPad(pin)
        self._nets[pin.location] = SimulationNet.from_pad(pad)
        return pad.strong

    def get_pin(self, location: str) -> io.SimulationPort:
        return self._pads[location].strong

    def connect_pins(self, *locations: str):
        jumper_net = SimulationNet.from_nets([self._nets[loc] for loc in locations])
        for loc in locations:
            self._nets[loc] = jumper_net

    @override
    def add_in_pipe(self, in_stream, *, in_flush=C(0),
                    fifo_depth=None, buffer_size=None) -> AbstractInPipe:
        return self.add_inout_pipe(
            in_stream=in_stream, out_stream=None, in_flush=in_flush,
            in_fifo_depth=fifo_depth, in_buffer_size=buffer_size)

    @override
    def add_out_pipe(self, out_stream, *,
                     fifo_depth=None, buffer_size=None) -> AbstractOutPipe:
        return self.add_inout_pipe(
            in_stream=None, out_stream=out_stream,
            out_fifo_depth=fifo_depth, out_buffer_size=buffer_size)

    @override
    def add_inout_pipe(self, in_stream, out_stream, *, in_flush=C(0),
                       in_fifo_depth=None, in_buffer_size=None,
                       out_fifo_depth=None, out_buffer_size=None) -> AbstractInOutPipe:
        if in_stream is None:
            i_buffer = None
        else:
            i_buffer = bytearray()
            async def i_testbench(ctx):
                nonlocal i_buffer
                assert i_buffer is not None
                timer = 0
                packet = bytearray()
                ctx.set(in_stream.ready, 1)
                while True:
                    clk_hit, rst_hit, payload_smp, valid_smp, flush_smp = \
                        await ctx.tick().sample(in_stream.payload, in_stream.valid, in_flush)
                    assert not rst_hit
                    if clk_hit:
                        if valid_smp:
                            packet.append(payload_smp)
                            timer = 0
                        if len(packet) >= 512 or flush_smp or timer >= 100:
                            i_buffer += packet
                            packet.clear()
                        elif len(packet) > 0:
                            timer += 1
            self._benches.append((i_testbench, True))

        if out_stream is None:
            o_buffer = None
        else:
            o_buffer = bytearray()
            async def o_testbench(ctx):
                while True:
                    ctx.set(out_stream.valid, len(o_buffer) > 0)
                    if o_buffer:
                        ctx.set(out_stream.payload, o_buffer[0])
                    _clk_hit, _rst_hit, xfer_smp = \
                        await ctx.tick().sample(out_stream.ready & out_stream.valid)
                    if xfer_smp:
                        del o_buffer[0]
            self._benches.append((o_testbench, True))

        return SimulationPipe(self, i_buffer=i_buffer, o_buffer=o_buffer)

    @override
    def add_dynamic_memory(self, options=DRAMOptions()) -> tuple[octoram.Signature, range]:
        if options.size is None:
            options = dataclasses.replace(options, size=64 * 0x100000)
        m = Module()
        m.submodules.ctrl = ctrl = DomainRenamer("dram")(
            octoram.SimulationController(options.size or 64 * 0x100000))
        m.submodules.queue = queue = octoram.InterfaceQueue(
            i_domain="sync",
            o_domain="dram",
            w_buffer_depth=options.w_buffer_size,
            r_buffer_depth=options.r_buffer_size,
        )
        wiring.connect(m, queue.o, ctrl.bus)
        self._modules.append((m, f"mem{self._memories}"))
        self._benches.append((ctrl.testbench, True)) # background
        self._memories += 1
        return queue.i, range(options.size)

    @override
    def add_indicator(self, signal: Signal, *, name: str):
        self._leds[name] = signal

    def get_led(self, led_name: str) -> Signal:
        return self._leds[led_name]

    @override
    def add_ro_register(self, signal) -> AbstractRORegister:
        return SimulationRORegister(self, signal)

    @override
    def add_rw_register(self, signal) -> AbstractRWRegister:
        return SimulationRWRegister(self, signal)

    @override
    def add_submodule[E: Elaboratable](self, elaboratable: E, *, name: str | None = None) -> E:
        self._modules.append((elaboratable, name))
        return elaboratable

    @override
    def add_testbench(self, constructor, *, background=False):
        self._benches.append((constructor, background))

    @override
    def set_port_voltage(self, port: GlasgowPort, vio: GlasgowVio, *,
                         limits: tuple[float, float] | None = None):
        pass

    @override
    def set_pin_pull(self, pin: GlasgowPin, state: PullState):
        self._pulls[pin.location] = state

    @override
    async def configure_ports(self):
        for location, state in self._pulls.items():
            self._pads[location].set_pull(self._context, state)

    @property
    def _context(self):
        if self.__context is None:
            raise RuntimeError("runtime features can be used only while simulation is running")
        return self.__context

    def run(self, fn, *, vcd_file=None, gtkw_file=None):
        m = Module()

        dummy = Signal()
        m.d.sync += dummy.eq(0) # make sure the domain exists

        for net in set(self._nets.values()):
            net.lower(m)

        for elaboratable, name in self._modules:
            m.submodules[name] = elaboratable

        sim = Simulator(m)
        sim.add_clock(self.sys_clk_period, domain="sync")
        if self._memories:
            # Maintain approximately the same frequency ratio between the `sync` and `dram` domains
            # as on real hardware, without requiring `sync` to run as fast (which causes issues for
            # applets that involve waiting for a delay).
            sim.add_clock(self.sys_clk_period / 2.333, domain="dram")

        async def wrap_fn(ctx):
            self.__context = ctx
            await ctx.delay(1e-5)
            await fn(ctx)
        sim.add_testbench(wrap_fn)

        # Add other testbenches second, so that they can depend on the context being available.
        for constructor, background in self._benches:
            sim.add_testbench(constructor, background=background)

        try:
            if self.__context is not None:
                raise RuntimeError("the simulation is already running")
            if vcd_file:
                with sim.write_vcd(vcd_file, gtkw_file):
                    sim.run()
            else:
                sim.run()
        finally:
            self.__context = None
