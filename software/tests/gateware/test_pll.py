import unittest

from amaranth import Fragment

from glasgow.gateware import pll
from glasgow.hardware.platform.rev_c import GlasgowRevC123Platform


class ICE40PLLTestCase(unittest.TestCase):
    def parameters(self, *channels):
        platform = GlasgowRevC123Platform()
        plan = pll.ClockPlan(1/48e6)
        for index, channel in enumerate(channels):
            plan.add_domain(channel, name=f"output{index}")
        fragment = Fragment.get(plan.create(platform), platform)
        return fragment.find_subfragment("inst").parameters

    def test_shift_register_feedback(self):
        for frequency, divisor, channels in [
            (108e6, 4, [pll.Channel(period=1/108e6, phase=pll.Degrees(angle))
                        for angle in (0, 90)]),
            (48e6, 4, [pll.Channel(period=1/48e6), pll.Channel(period=1/192e6)]),
            (24e6, 7, [pll.Channel(period=1/24e6), pll.Channel(period=1/168e6)]),
        ]:
            with self.subTest(frequency=frequency, divisor=divisor):
                params = self.parameters(*channels)
                self.assertEqual(params["FEEDBACK_PATH"], "PHASE_AND_DELAY")
                self.assertEqual(params["SHIFTREG_DIV_MODE"], int(divisor == 7))
                output = 48e6 * (params["DIVF"] + 1) / (params["DIVR"] + 1)
                self.assertAlmostEqual(output, frequency)
                vco = output * divisor * (2 ** params["DIVQ"])
                self.assertTrue(533e6 <= vco <= 1066e6, vco)

    def test_unreachable_quadrature(self):
        with self.assertRaises(pll.ConstraintError):
            self.parameters(pll.Channel(period=1/144e6, phase=pll.Degrees(0)),
                            pll.Channel(period=1/144e6, phase=pll.Degrees(90)))
