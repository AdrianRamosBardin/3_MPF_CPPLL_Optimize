# Run from CMD (top dir) python -m integer_model_cppll.models.jitter_delay_drvr

from myhdl import *
from math import sqrt, pi
import heapq

try:
    from multipath_model_cppll.common.helpers.noise import noise
except ImportError:
    from common.helpers.noise import noise

INF = 10**18

# ===================  Module  =================== #
@block
def period_delay_driver(cfg, w_in, o_out, noiseEn, rst_clear, prop_delay_s, input_freq_Hz, noise_floor_dBc, cross_freq_Hz, noise_seed):

    """
    w_in:      Signal(bool)  -> ideal internal edge source (e.g., from divider)
    o_out:     Signal(bool)  -> delayed/jittered output
    """
    param = cfg.param

    signal_period_as = ( 1/input_freq_Hz ) * param.TIME_UNIT

    WHT_NOISESCALE = sqrt( (10**(((noise_floor_dBc)/10))) *  signal_period_as / param.TIME_UNIT/((2*pi)**2) )

    if cross_freq_Hz == 0: # In case we only want to add a noise floor:
        PNK_NOISESCALE = 0
    else:
        PNK_NOISESCALE = WHT_NOISESCALE * sqrt(cross_freq_Hz / input_freq_Hz)

    # Both sources deliberately replay the stream of the jitter_delay that uses the same seed
    # (the 'future' one is shifted by one edge), hence replica=True.
    noiseSource_current = noise(noise_seed, pinkNrows = param.pinkNrows, replica=True)
    noiseSource_future  = noise(noise_seed, pinkNrows = param.pinkNrows, replica=True)

    # Edge shift the future jitter source
    for _ in range(2):
        noiseSource_future.whiteNoiseGenerator()
        noiseSource_future.pinkNoiseGenerator()

    # Min-heap of (scheduled_time, value)
    event_queue = []
    heapq.heapify(event_queue)

    # Wakeup signal to interrupt the executor when an earlier event is pushed
    kick = Signal(bool(0))

    f0_noise_white_curr = Signal(int(0))
    f1_noise_pink_curr  = Signal(int(0))

    f0_noise_white_ftur = Signal(int(0))
    f1_noise_pink_ftur  = Signal(int(0))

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
            yield w_in

            prop_delay = int(prop_delay_s * cfg.param.TIME_UNIT)

            # Compute per-edge jitter
            if noiseEn:
                # Ignore the falling edge jitter:
                noiseSource_current.whiteNoiseGenerator()
                noiseSource_current.pinkNoiseGenerator()

                # Use the rising edge jitter to sincronize both signals
                f0_noise_white_curr.next = int(WHT_NOISESCALE * noiseSource_current.whiteNoiseGenerator() * cfg.param.TIME_UNIT)
                f1_noise_pink_curr.next  = int(PNK_NOISESCALE * noiseSource_current.pinkNoiseGenerator() * cfg.param.TIME_UNIT)

                noiseSource_future.whiteNoiseGenerator()
                noiseSource_future.pinkNoiseGenerator()

                f0_noise_white_ftur.next = int(WHT_NOISESCALE * noiseSource_future.whiteNoiseGenerator() * cfg.param.TIME_UNIT)
                f1_noise_pink_ftur.next  = int(PNK_NOISESCALE * noiseSource_future.pinkNoiseGenerator() * cfg.param.TIME_UNIT)
            else:
                f0_noise_white_curr.next = 0
                f1_noise_pink_curr.next  = 0

                f0_noise_white_ftur.next = 0
                f1_noise_pink_ftur.next  = 0

            jitter_signed = (f0_noise_white_curr + f1_noise_pink_curr)    # Variation on the delay due to jitter
            jitter_signed_future = (f0_noise_white_ftur + f1_noise_pink_ftur)
            
            tdelay = prop_delay + jitter_signed                 # Actual delay of the edge

            #print(f1_noise_pink)

            t_sched = now() + max(0, tdelay)                    # Ensure positive delay as jitter can be negative (Ensure std_dev of jitter is lower that delay)
            period_val = w_in - jitter_signed + jitter_signed_future
            val = int(period_val)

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
                o_out.next = int(val)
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

    from multipath_model_cppll.common.helpers.write_data_to_file_am import *
    from multipath_model_cppll.common.helpers.driver import driver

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
        inst_jitter_delay = period_delay_driver(cfg             = cfg,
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