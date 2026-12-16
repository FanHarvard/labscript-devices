import unittest

import numpy as np

from labscript_devices.common.runviewer import rising_edge_times
from labscript_devices.PrawnDO.runviewer_parsers import decode_program

RESOLUTION = 10e-9
TRIGGER_DELAY = 50e-9
WAIT_DELAY = 50e-9

# Pulse program compiled for a PrawnDO on a PrawnBlaster clockline with two WAITs:
# d0 high at 1 ms, d10 high at 2 ms, WAIT at 3 ms, then d0 low and d3 high,
# WAIT after 2 ms more, d15 high, 1 ms later d0 high, stop 1 ms later.
PROGRAM = np.array(
    [
        (0x0000, 99995),
        (0x0001, 100000),
        (0x0401, 100000),
        (0x0401, 0),
        (0x0401, 34),
        (0x0408, 200000),
        (0x0408, 0),
        (0x0408, 34),
        (0x8408, 100000),
        (0x8409, 100000),
        (0x8409, 0),
        (0x0000, 0),
    ],
    dtype=[('bit_sets', '<u2'), ('reps', '<u4')],
)

# The clockline trace that the PrawnBlaster runviewer parser gives for that shot.
# The PrawnDO's Trigger ticks the clockline when it goes high and when it goes low,
# so every trigger makes two rising edges 0.24 us apart.
CLOCKLINE_TIMES = np.array([
    0.0, 1.2e-07, 2.4e-07, 0.00150012, 0.00300004, 0.00300016, 0.00300028,
    0.00400036, 0.00500048, 0.0050006, 0.00500072, 0.00600079, 0.00700086,
    0.00700091,
])
CLOCKLINE_VALUES = np.array([1, 0] * 7)


def decode(clock_ticks):
    return decode_program(PROGRAM, RESOLUTION, TRIGGER_DELAY, WAIT_DELAY,
                          clock_ticks)


class TestDecodeProgram(unittest.TestCase):
    def test_clockline_trace_with_two_edges_per_trigger(self):
        ticks = rising_edge_times((CLOCKLINE_TIMES, CLOCKLINE_VALUES))
        self.assertEqual(len(ticks), 7)
        times, bit_sets = decode(ticks)
        np.testing.assert_array_equal(bit_sets, PROGRAM['bit_sets'][:-1])
        expected = 1e-3 * np.array([
            0.00005, 1.0, 2.0, 3.0,      # start at the first edge + trigger_delay
            3.00009, 3.00043, 5.00043,   # first WAIT resumes on the 3.00004 ms edge
            5.00053, 5.00087, 6.00087,   # second WAIT resumes on the 5.00048 ms edge
            7.00087,                     # final hold
        ])
        np.testing.assert_allclose(times, expected, rtol=0, atol=1e-12)

    def test_one_edge_per_trigger(self):
        times, _ = decode(np.array([0.0, 3.00004e-3, 5.00048e-3]))
        self.assertAlmostEqual(times[5], 3.00043e-3, delta=1e-12)
        self.assertAlmostEqual(times[8], 5.00087e-3, delta=1e-12)

    def test_no_edge_after_wait_raises(self):
        # The edges after the start trigger all arrive before the first WAIT.
        with self.assertRaisesRegex(ValueError, "no matching parent trigger"):
            decode(np.array([0.0, 2.4e-7, 1e-3]))

    def test_master_uses_wait_delay(self):
        # A master PrawnDO starts at 0, and each WAIT lasts wait_delay.
        times, _ = decode(None)
        self.assertEqual(times[0], 0.0)
        self.assertAlmostEqual(times[3], 2.99995e-3, delta=1e-12)
        self.assertAlmostEqual(times[4], times[3] + WAIT_DELAY, delta=1e-12)
        self.assertAlmostEqual(
            times[-1], 6.99995e-3 + 2 * (WAIT_DELAY + 34 * RESOLUTION),
            delta=1e-12)


if __name__ == '__main__':
    unittest.main()
