# Run from CMD (top dir) python -m integer_model_cppll.models.jitter_delay_drvr

from myhdl import *
from myhdl import _simulator
from math import sqrt, pi
import heapq

try:
    from multipath_model_cppll.common.helpers.noise import noise
except ImportError:
    from common.helpers.noise import noise

INF = 10**18

_futureEvents = _simulator._futureEvents        # myhdl kernel future-event list: (time, waiter | obj with apply())


class _TransportEvent(object):
    """Delivers one delayed edge: o_out.next = val at time t.

    Scheduled directly in the myhdl future-event list. At time t the kernel calls apply(), which
    hands back this object as a waiter; the kernel then calls next(), which performs the
    assignment. This reproduces the delta-cycle timing of the former heap + executor process
    exactly (the assignment happens in the waiter phase of the first delta at time t).
    """
    __slots__ = ("sig", "val", "epoch", "owner")

    def __init__(self, sig, val, epoch, owner):
        self.sig = sig
        self.val = val
        self.epoch = epoch
        self.owner = owner

    def apply(self):
        if self.epoch != self.owner[0]:         # cancelled by rst_clear
            return ()
        return (self,)

    def next(self, waiters, actives, exc):
        self.sig.next = self.val
        raise StopIteration


# ===================  Module  =================== #
@block
def jitter_delay_driver(cfg, w_in, o_out, noiseEn, rst_clear, prop_delay_s, input_freq_Hz, noise_floor_dBc, cross_freq_Hz, noise_seed):
    """Transport delay with optional per-edge jitter (white + pink).

    w_in:      Signal(bool)  -> ideal internal edge source (e.g., from divider)
    o_out:     Signal(bool)  -> delayed/jittered output

    Each edge of w_in is delivered to o_out after prop_delay + jitter (clamped at >= 0).
    Note: the jitter applied to edge k uses the noise samples drawn at edge k-1 (behaviour of the
    original implementation, kept so results stay bit-exact; statistically irrelevant).
    """
    return jitter_delay_transport(cfg, w_in, o_out, noiseEn, rst_clear, prop_delay_s, input_freq_Hz,
                                  noise_floor_dBc, cross_freq_Hz, noise_seed)


@block
def jitter_delay_transport(cfg, w_in, o_out, noiseEn, rst_clear, prop_delay_s, input_freq_Hz, noise_floor_dBc, cross_freq_Hz, noise_seed):
    """Fast implementation: one process; every edge is scheduled straight into the kernel."""
    param = cfg.param
    TIME_UNIT = param.TIME_UNIT

    signal_period_as = ( 1/input_freq_Hz ) * TIME_UNIT
    WHT_NOISESCALE = sqrt( (10**(((noise_floor_dBc)/10))) *  signal_period_as / TIME_UNIT/((2*pi)**2) )
    if cross_freq_Hz == 0:
        PNK_NOISESCALE = 0
    else:
        PNK_NOISESCALE = WHT_NOISESCALE * sqrt(cross_freq_Hz / input_freq_Hz)

    noiseSource = noise(noise_seed, pinkNrows = param.pinkNrows)
    white = noiseSource.whiteNoiseGenerator
    pink = noiseSource.pinkNoiseGenerator
    WHT_AS = WHT_NOISESCALE * TIME_UNIT
    PNK_AS = PNK_NOISESCALE * TIME_UNIT
    prop_delay = int(prop_delay_s * TIME_UNIT)

    epoch = [0]                                     # bumped by rst_clear to cancel pending edges
    schedule = _futureEvents.append

    if type(rst_clear) is not bool:
        @always(rst_clear.posedge)
        def clear_pending():
            epoch[0] += 1

    if noiseEn:
        @instance
        def edge_capture():
            prev_jitter = 0                         # jitter drawn at the previous edge (see docstring)
            while True:
                yield w_in                      # any change of a bool = posedge or negedge
                jitter = prev_jitter
                prev_jitter = int(WHT_AS * white()) + int(PNK_AS * pink())
                tdelay = prop_delay + jitter
                schedule((_simulator._time + (tdelay if tdelay > 0 else 0),
                          _TransportEvent(o_out, bool(w_in._val), epoch[0], epoch)))
    else:
        tdelay = prop_delay if prop_delay > 0 else 0

        @instance
        def edge_capture():
            while True:
                yield w_in                      # any change of a bool = posedge or negedge
                schedule((_simulator._time + tdelay, _TransportEvent(o_out, bool(w_in._val), epoch[0], epoch)))

    return instances()


@block
def jitter_delay_heap(cfg, w_in, o_out, noiseEn, rst_clear, prop_delay_s, input_freq_Hz, noise_floor_dBc, cross_freq_Hz, noise_seed):
    """Original implementation (heap + executor process + kick signal). Kept for reference."""
    param = cfg.param

    signal_period_as = ( 1/input_freq_Hz ) * param.TIME_UNIT

    WHT_NOISESCALE = sqrt( (10**(((noise_floor_dBc)/10))) *  signal_period_as / param.TIME_UNIT/((2*pi)**2) )

    if cross_freq_Hz == 0: # In case we only want to add a noise floor:
        PNK_NOISESCALE = 0
    else:
        PNK_NOISESCALE = WHT_NOISESCALE * sqrt(cross_freq_Hz / input_freq_Hz)

    noiseSource = noise(noise_seed, pinkNrows = param.pinkNrows)

    # Min-heap of (scheduled_time, value)
    event_queue = []
    heapq.heapify(event_queue)

    # Wakeup signal to interrupt the executor when an earlier event is pushed
    kick = Signal(bool(0))

    f0_noise_white = Signal(int(0))
    f1_noise_pink = Signal(int(0))

    # Track the currently awaited time (to know if a newly inserted event is earlier)
    next_due_time = [INF]

    
    if type(rst_clear) is not bool:
        @always(rst_clear.posedge)
        def clear_heap():
            event_queue.clear()

    @instance
    def edge_capture():
        while True:
            # React to either edge of the internal (ideal) signal
            yield w_in.posedge, w_in.negedge

            prop_delay = int(prop_delay_s * cfg.param.TIME_UNIT)

            # Compute per-edge jitter
            if noiseEn:
                f0_noise_white.next = int(WHT_NOISESCALE * noiseSource.whiteNoiseGenerator() * cfg.param.TIME_UNIT)
                f1_noise_pink.next  = int(PNK_NOISESCALE * noiseSource.pinkNoiseGenerator() * cfg.param.TIME_UNIT)
            else:
                f0_noise_white.next = 0
                f1_noise_pink.next = 0

            jitter_signed = (f0_noise_white + f1_noise_pink)    # Variation on the delay due to jitter
            tdelay = prop_delay + jitter_signed                 # Actual delay of the edge

            #print(f1_noise_pink)

            t_sched = now() + max(0, tdelay)                    # Ensure positive delay as jitter can be negative (Ensure std_dev of jitter is lower that delay)
            val = int(w_in)

            # Push event
            heapq.heappush(event_queue, (t_sched, val))

            # If this is earlier than the time the executor is sleeping for, wake it up
            if t_sched < next_due_time[0]:
                # Toggle kick to create an edge (posedge or negedge)
                kick.next = not kick

    @instance
    def event_executor():
        while True:
            if not event_queue:
                # Nothing to do: sleep until an insertion wakes us up
                next_due_time[0] = INF
                yield kick.posedge, kick.negedge
                # Loop will re-check event_queue
                continue

            # Peek next event
            t_event, _ = event_queue[0]
            next_due_time[0] = t_event

            # Wait either until that time or until we’re kicked because an earlier event was inserted
            now_t = now()
            if t_event <= now_t:
                # deliver immediately (catch-up case)
                pass
            else:
                # Wait until the next event time or an earlier one arrives
                dt = t_event - now_t
                # Wait for either time to elapse or a kick (earlier insertion)
                yield delay(dt), kick.posedge, kick.negedge

            # After we wake up, deliver *all* due events (t <= now)
            now_t = now()
            while event_queue and event_queue[0][0] <= now_t:
                _, val = heapq.heappop(event_queue)
                o_out.next = float(val)
                # Note: if multiple are scheduled for the same time, we deliver them all now

            # Loop to schedule the next
            # If we were woken by a kick, and a newer earlier event arrived, the top will reflect it

    return instances()



# ===================  Local configuration and parameters  =================== #
if __name__ == "__main__":
    class parameters(object):
        # Parameters are allways specified in SI units
        def __init__(self):

            # Simulation time resolution: Attoseconds
            self.TIME_UNIT = 1e18

            self.noise_seed = 101
            self.pinkNrows = 32

    class config(object):
        def __init__(self, param):
            self.param = param


# ===================  Local Auxiliary Modules  =================== #
if __name__ == "__main__":
    @block
    def clock_gen(o_clk, period_s = 1e-9, phase_offset_deg = 0):
        @instance
        def driver():
            period = period_s * param.TIME_UNIT
            if phase_offset_deg > 0:
                delay_offset = int(period * (phase_offset_deg/360))
                yield delay(delay_offset)  # one-time initial offset
            while True:
                yield delay(int(period // 2))
                o_clk.next = not o_clk
        return driver


# ===================  Local Test Bench  =================== #
if __name__ == "__main__":

    from integer_model_cppll.common.helpers.write_data_to_file_am import *
    from integer_model_cppll.common.helpers.driver import driver

    import os
    import time

    cfg   = config(parameters())
    param = cfg.param

    SIMULATION_CYCLES   = 500_000 # Number of reference clock cycles that the simulation will run

    file_name = "jitter_delay_tb"

    # Open the CSV file where the clock edges time-stamps will be saved
    div_fid = open( file_name + ".csv",'w')

    @block
    def jitter_delay_tb():

        # Clock Parameters:
        clk_freq_Hz = 12.4e9
        clk_period_s = 1/clk_freq_Hz
        clk_period_as = clk_period_s * param.TIME_UNIT

        w_inp_clk = Signal(bool(0))
        w_out_clk = Signal(bool(0))

        # define instance	:	jitter delay
        # brief				:	delay signal and add jitter
        inst_jitter_delay = jitter_delay_driver(cfg             = cfg,
                                                noiseEn         = True,
                                                rst_clear       = False,
                                                w_in            = w_inp_clk,
                                                o_out           = w_out_clk,
                                                prop_delay_s    = 1e-9,
                                                input_freq_Hz   = clk_freq_Hz,
                                                noise_floor_dBc = -160,
                                                cross_freq_Hz   = 10e6,
                                                noise_seed      = 385)

        
        # define instance	:	clk gen
        # brief				:	generate jitter less clk
        inst_clk_ideal = clock_gen(o_clk    = w_inp_clk,
                                   period_s = clk_period_s,
                                   phase_offset_deg = 0)

        # define instance	:	driver
        # brief				:	progress bar utility
        inst_driver = driver(i_clk = w_inp_clk,
                             i_SIMULATION_CYCLES = SIMULATION_CYCLES)      

        # function : write data
        # brief    : write data to csv file
        write_data_to_file_am_inst  = write_data_to_file_am(i_lop_RF   = w_out_clk,
                                                            enable = True,
                                                            dco_fid = div_fid)

        return instances()


    # Avoid repeatedly generating vcd file
    if os.path.exists(file_name + ".vcd"):
        os.remove(file_name + ".vcd")

    tb = jitter_delay_tb()

    traceSignals.timescale = '1as'
    traceSignals.name = file_name
    tb.config_sim(trace = True)

    t0 = time.time()

    tb.run_sim()
    
    elapsed = time.time() - t0

    print("Simulation time: %.3f seconds" % elapsed)


    # Closing the CSV registring file:
    div_fid.flush()
    div_fid.close()