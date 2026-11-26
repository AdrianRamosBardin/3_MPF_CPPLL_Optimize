# python -m basic_model_sspll.models.PFD_model
from myhdl import *

try:
    from integer_model_cppll.models.jitter_delay_drvr import jitter_delay_driver
except ImportError:
    from models.jitter_delay_drvr import jitter_delay_driver

@block
def PFD_model(cfg, noiseEN, ID, i_ref, i_clk_feedback, o_up, o_dwn):
    param = cfg.param

    w_up  = Signal(bool(0))                               # UP Signal from Reference ideal Flip-Flop
    w_dwn = Signal(bool(0))                               # DWN Signal from FreqDivider ideal Flip-Flop

    w_up_jitt  = Signal(bool(0))                               # UP Signal from Reference ideal Flip-Flop
    w_dwn_jitt = Signal(bool(0))                               # DWN Signal from FreqDivider ideal Flip-Flop

    w_rst       = Signal(bool(0))                               # RST Signal
    w_rst_dly   = Signal(bool(0))                               # RST Delayed Signal

    @always(i_ref.posedge)
    def register_ref():
        w_up.next = True

    @always(i_clk_feedback.posedge)
    def register_feedback_clk():
        w_dwn.next = True

    @instance
    def reset_logic_with_delay():
        while True:
            yield w_up_jitt.posedge, w_dwn_jitt.posedge

            if w_up_jitt and w_dwn_jitt: # This case shouldnt ever ocurr
                #yield delay(int(param.rstDelay * param.TIME_UNIT))
                w_up.next  = False
                w_dwn.next = False
                continue

            if w_up_jitt and not w_dwn_jitt:      # UP Pulse ocurred first
                yield w_dwn_jitt.posedge   # Wait for the DWN pulse, then delay and reset
            elif w_dwn_jitt and not w_up_jitt:    # DWN Pulse ocurred first
                yield w_up_jitt.posedge    # Wait for the UP pulse, then delay and reset

            #yield delay(int(param.rstDelay * param.TIME_UNIT))
            #w_up.next  = False
            #w_dwn.next = False
    
    
    @always_comb
    def output_assign():
        o_up.next   = w_up_jitt
        o_dwn.next  = w_dwn_jitt

        w_rst.next   = w_up_jitt * w_dwn_jitt

    @always(w_rst_dly.posedge)
    def reset_event():
            w_up.next  = False
            w_dwn.next = False


    # define instance	:	jitter delay
    # brief				:	delay UP signal and add jitter
    UP_jitter_delay =   jitter_delay_driver(cfg             = cfg,
                                            w_in            = w_up,
                                            o_out           = w_up_jitt,
                                            noiseEn         = noiseEN,
                                            rst_clear       = False,
                                            prop_delay_s    = param.PFD_prop_delay,
                                            input_freq_Hz   = param.REF_freq,
                                            noise_floor_dBc = param.dBcpHzf0_PFD,
                                            cross_freq_Hz   = param.PFD_fcross,
                                            noise_seed      = param.noise_seed_PFD_UP[ID])
    
    DWN_jitter_delay =  jitter_delay_driver(cfg             = cfg,
                                            w_in            = w_dwn,
                                            o_out           = w_dwn_jitt,
                                            noiseEn         = noiseEN,
                                            rst_clear       = False,
                                            prop_delay_s    = param.PFD_prop_delay,
                                            input_freq_Hz   = param.REF_freq,
                                            noise_floor_dBc = param.dBcpHzf0_PFD,
                                            cross_freq_Hz   = param.PFD_fcross,
                                            noise_seed      = param.noise_seed_PFD_DWN[ID])

    RST_jitter_delay =  jitter_delay_driver(cfg             = cfg,
                                            w_in            = w_rst,
                                            o_out           = w_rst_dly,
                                            noiseEn         = False,
                                            rst_clear       = False,
                                            prop_delay_s    = param.rstDelay,
                                            input_freq_Hz   = param.REF_freq,
                                            noise_floor_dBc = 0,
                                            cross_freq_Hz   = 0,
                                            noise_seed      = param.sub_seed(param.noise_seed_PFD_UP[ID], "rst_dly"))
    
    return instances()




# ===================  Local configuration and parameters  =================== #
if __name__ == "__main__":
    class parameters(object):
        # Parameters are allways specified in SI units
        def __init__(self):

            # Simulation time resolution: Attoseconds
            self.TIME_UNIT = 1e18

            self.pinkNrows = 32

            self.rstDelay = 300e-12
            self.PFD_prop_delay = 250e-12

            self.REF_freq = 150e6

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
    from integer_model_cppll.common.helpers.noise import noise
    from integer_model_cppll.common.helpers.driver import driver

    import os
    
    cfg   = config(parameters())
    param = cfg.param

    SIMULATION_CYCLES   = 1_000 # Number of reference clock cycles that the simulation will run

    file_name = "PFD_model_tb"

    @block
    def PFD_model_tb():

        # Clock Parameters:
        ref_freq_Hz = param.REF_freq
        ref_period_s = 1/ref_freq_Hz

        # Divider Signal Parameters:
        div_freq_Hz = ref_freq_Hz * 0.95
        div_period_s = 1/ref_freq_Hz

        w_ref_clk = Signal(bool(0))
        w_div_clk = Signal(bool(0))

        w_up = Signal(bool(0))
        w_dwn = Signal(bool(0))

        # define instance	:	Phase Freq. Detector
        # brief				:	Non Ideal model of PFD.
        inst_PFD = PFD_model(cfg            = cfg, 
                            noiseEN         = True,
                            i_ref           = w_ref_clk,
                            i_clk_feedback  = w_div_clk,
                            o_up            = w_up,
                            o_dwn           = w_dwn)

        
        # define instance	:	ref gen
        # brief				:	generate jitter less reference signal
        inst_ref_ideal = clock_gen(o_clk    = w_ref_clk,
                                   period_s = ref_period_s,
                                   phase_offset_deg = 90)
        
        # define instance	:	div gen
        # brief				:	generate jitter less divider signal
        inst_div_ideal = clock_gen(o_clk    = w_div_clk,
                                   period_s = div_period_s,
                                   phase_offset_deg = 0)

        # define instance	:	driver
        # brief				:	progress bar utility
        inst_driver = driver(i_clk = w_ref_clk,
                             i_SIMULATION_CYCLES = SIMULATION_CYCLES)      

        return instances()
    
    
    # Avoid repeatedly generating vcd file
    if os.path.exists(file_name + ".vcd"):
        os.remove(file_name + ".vcd")

    tb = PFD_model_tb()

    traceSignals.timescale = '1as'
    traceSignals.name = file_name
    tb.config_sim(trace = True)

    tb.run_sim()