#####################################################################
#                                                                   #
# /labscript_devices/PrawnDO/runviewer_parsers.py                   #
#                                                                   #
# Copyright 2023, Philip Starkey, Carter Turnbaugh, Patrick Miller  #
#                                                                   #
# This file is part of labscript_devices, in the labscript suite    #
# (see http://labscriptsuite.org), and is licensed under the        #
# Simplified BSD License. See the license.txt file in the root of   #
# the project for the full license.                                 #
#                                                                   #
#####################################################################
import labscript_utils.h5_lock  
import h5py
import numpy as np
from labscript_devices.common.runviewer import rising_edge_times

import labscript_utils.properties as properties


def decode_program(program, resolution, trigger_delay, wait_delay, clock_ticks=None):
    """Return the start time and output word of each row of a pulse program.

    The program ends with the two-row stop sequence of generate_code: the final
    output word held with reps 0, then the stop row, whose word is ignored. The
    stop row is discarded, the final hold is kept. Every other row with reps 0 is a
    WAIT, inserted by generate_code before the row at which execution resumes.

    With a parent clock, the program starts trigger_delay after its first rising
    edge, and each WAIT resumes trigger_delay after the first rising edge that
    arrives once the WAIT row is reached; earlier edges are ignored. Without
    one (a master PrawnDO), each WAIT lasts the nominal wait_delay, as in the
    PrawnBlaster runviewer parser; this is not the real duration of the wait.
    """
    if len(program) < 2 or np.any(program['reps'][-2:] != 0):
        raise ValueError("PrawnDO program lacks its two-row stop sequence")
    rows = program[:-1]
    if clock_ticks is not None and not len(clock_ticks):
        raise ValueError("PrawnDO parent clock has no rising edge")
    t = 0.0 if clock_ticks is None else float(clock_ticks[0]) + trigger_delay
    trigger_index = 1
    times = []
    for i, row in enumerate(rows):
        times.append(t)
        reps = int(row['reps'])
        if reps:
            t += reps * resolution
        elif i < len(rows) - 1:
            if clock_ticks is None:
                t += wait_delay
            else:
                # The PrawnDO ignores parent edges while it runs. A Trigger on a
                # PrawnBlaster clockline makes two edges per trigger (its go_high
                # and go_low ticks), and other devices may tick the same clockline,
                # so skip every edge that arrives before the WAIT row is reached.
                while (trigger_index < len(clock_ticks)
                       and float(clock_ticks[trigger_index]) + trigger_delay
                       < t - resolution / 2):
                    trigger_index += 1
                if trigger_index >= len(clock_ticks):
                    raise ValueError("PrawnDO WAIT has no matching parent trigger")
                resume = float(clock_ticks[trigger_index]) + trigger_delay
                t = max(t, resume)
                trigger_index += 1
    return np.asarray(times), rows['bit_sets']


class PrawnDOParser(object):
    def __init__(self, path, device):
        self.path = path
        self.name = device.name
        self.device = device

    def get_traces(self, add_trace, clock = None):

        clock_ticks = None if clock is None else rising_edge_times(clock)

        # Getting pulse_program from the shot file
        with h5py.File(self.path, "r") as f:
            group = f['devices/' + self.name]
            if 'pulse_program' not in group:
                # generate_code writes no program for a shot without instructions
                return {}
            device_props = properties.get(f, self.name, 'device_properties')
            pulse_program = group['pulse_program'][()]

        times_table, bit_sets = decode_program(
            pulse_program,
            device_props['clock_resolution'],
            device_props['trigger_delay'],
            device_props['wait_delay'],
            clock_ticks,
        )

        digital_outs = {}

        # work down the tree of parent devices to the digital outputs
        for pseudoclock_name, pseudoclock in self.device.child_list.items():
            for clock_line_name, clock_line in pseudoclock.child_list.items():
                for internal_device_name, internal_device in clock_line.child_list.items():
                    for channel_name, channel in internal_device.child_list.items():
                        chan = int(channel.parent_port.split('do')[-1])
                        output_trace = (
                            times_table, ((bit_sets >> chan) & 1).astype(np.uint8)
                        )
                        digital_outs[channel_name] = output_trace
                        add_trace(channel_name, output_trace,
                                  self.name, channel.parent_port)
            
        return digital_outs


class _PrawnDOIntermediateParser(object):

    def __init__(self, path, device):
        self.path = path
        self.name = device.name
        self.device = device

    def get_traces(self, add_trace, clock = None):

        return {list(self.device.child_list.keys())[0]: clock}
