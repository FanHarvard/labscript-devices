"""PrawnDO runviewer parser, including external trigger and wait timing.

Based on labscript-devices PrawnDO (BSD-2-Clause), Copyright 2023
Philip Starkey, Carter Turnbaugh, Patrick Miller. See labscript-devices license.txt.
"""
import labscript_utils.h5_lock  # noqa: F401
import h5py
import numpy as np
from labscript_utils import properties


def _parse_do_bit_index(connection):
    token = str(connection).strip().lower().split()[-1]
    if token.startswith("do"):
        token = token[2:]
    base = 16 if token.startswith("0x") or any(c in "abcdef" for c in token) else 10
    index = int(token, base)
    if not 0 <= index < 16:
        raise ValueError(f"PrawnDO channel outside 0..15: {connection}")
    return index


def decode_program(program, resolution, trigger_delay, wait_delay, clock=None):
    """Return times and output words; retain final hold, discard stop sentinel.

    With a parent clock each WAIT resumes on the next rising edge. For a
    standalone master, waits use the nominal minimum delay, as in PrawnBlaster
    runviewer; this is not a measurement of real wall-clock wait duration.
    """
    if len(program) < 2 or np.any(program["reps"][-2:] != 0):
        raise ValueError("PrawnDO program lacks its two-row stop sequence")
    rows = program[:-1]
    ticks = None
    if clock is not None:
        times, states = np.asarray(clock[0]), np.asarray(clock[1])
        rising = np.flatnonzero((states != 0) & np.r_[True, states[:-1] == 0])
        ticks = times[rising]
        if not len(ticks):
            raise ValueError("PrawnDO parent clock has no rising edge")
    t = 0.0 if ticks is None else float(ticks[0]) + trigger_delay
    trigger_index = 1
    times = []
    for i, row in enumerate(rows):
        times.append(t)
        reps = int(row["reps"])
        if reps:
            t += reps * resolution
        elif i < len(rows) - 1:
            if ticks is None:
                t += wait_delay
            else:
                if trigger_index >= len(ticks):
                    raise ValueError("PrawnDO WAIT has no matching parent trigger")
                resume = float(ticks[trigger_index]) + trigger_delay
                if resume < t - resolution / 2:
                    raise ValueError("PrawnDO parent retriggers before WAIT")
                t = max(t, resume)
                trigger_index += 1
    return np.asarray(times), rows["bit_sets"]


class PrawnDOParser:
    def __init__(self, path, device):
        self.path, self.name, self.device = path, device.name, device

    def get_traces(self, add_trace, clock=None):
        with h5py.File(self.path, "r") as f:
            path = f"devices/{self.name}/pulse_program"
            if path not in f:
                return {}
            props = properties.get(f, self.name, "device_properties")
            times, words = decode_program(f[path][:], props["clock_resolution"],
                                         props["trigger_delay"], props["wait_delay"], clock)
        traces = {}
        for pseudoclock in self.device.child_list.values():
            for line in pseudoclock.child_list.values():
                for pod in line.child_list.values():
                    for channel in pod.child_list.values():
                        bit = _parse_do_bit_index(channel.parent_port)
                        trace = (times, ((words >> bit) & 1).astype(np.uint8))
                        traces[channel.name] = trace
                        add_trace(channel.name, trace, self.name, channel.parent_port)
        return traces


class _PrawnDOIntermediateParser:
    def __init__(self, path, device):
        self.device = device

    def get_traces(self, add_trace, clock=None):
        return {name: clock for name in self.device.child_list}
