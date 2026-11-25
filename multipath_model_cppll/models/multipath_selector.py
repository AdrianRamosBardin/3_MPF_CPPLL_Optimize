from myhdl import *
import math
import numpy as np

# Run from CMD (top dir) python -m multipath_model_cppll.models.multipath

N = 10

try:
    from multipath_model_cppll.common.helpers.noise import noise
    from multipath_model_cppll.models.jitter_delay_drvr import jitter_delay_driver
    from multipath_model_cppll.models.lo_divider import lo_divider_jitter, lo_divider_ideal
    from multipath_model_cppll.models.vco_model import vco_model
except ImportError:
    from common.helpers.noise import noise
    from models.jitter_delay_drvr import jitter_delay_driver
    from models.lo_divider import lo_divider_jitter, lo_divider_ideal
    from models.vco_model import vco_model



@block
def multipath_feedback(cfg, noiseEn, i_div, i_xtend, i_clk_vco, i_pSel, o_clk_FB):

    param = cfg.param

    mux_out = [Signal(bool(0)) for _ in range(param.multpfb_order)]

    # Number of retiming stages needed for each SDM order.
    def N_retims(x):
        try:
            return [None, 2, 3, 5][x]
        except (IndexError, TypeError):
            raise ValueError(
                f"Unsupported SDM order: {x}. "
                "SDM_order must be 1, 2, or 3."
            )

    w_clk_retime = [Signal(bool(0)) for _ in range(5)]

    inst_retimer = mpfb_retimer(cfg             = cfg,
                                noiseEn         = noiseEn,
                                i_div           = i_div,
                                i_clk_vco       = i_clk_vco,
                                o_retim         = w_clk_retime,
                                n_retims        = N_retims(param.SDM_order))

    @always_comb
    def muxes():
        mux_out[param.multpfb_order-1].next = w_clk_retime[0]

        for i in range(param.multpfb_order - 1):
            if i_pSel[(param.multpfb_order - 2) - i]:
                if i_xtend:
                    if i_xtend == 1:
                        mux_out[i].next = w_clk_retime[2]
                    elif i_xtend == 2:
                        mux_out[i].next = w_clk_retime[4]
                    else:
                        print("FATAL ERROR: i_xtend out of range")
                    
                else:
                    mux_out[i].next = w_clk_retime[1]
            else:
                mux_out[i].next = w_clk_retime[0]

    inst_output_FF = [
        out_jitter_FF(
            cfg     = cfg,
            noiseEn = noiseEn,
            ID      = i,
            i_D     = mux_out[i],
            i_clk   = i_clk_vco,
            o_Q     = o_clk_FB[i],
        )
        for i in range(0, param.multpfb_order)
    ]
    return instances()


@block
def mpfb_retimer(cfg, noiseEn, i_div, i_clk_vco, o_retim, n_retims):

    param = cfg.param

    # First stage samples i_div.
    inst_FF_first = retim_jitter_FF(
        cfg     = cfg,
        noiseEn = noiseEn,
        ID      = 0,
        i_D     = i_div,
        i_clk   = i_clk_vco,
        o_Q     = o_retim[0],
    )

    # Every following stage samples the previous stage.
    inst_FF_chain = [
        retim_jitter_FF(
            cfg     = cfg,
            noiseEn = noiseEn,
            ID      = i,
            i_D     = o_retim[i - 1],
            i_clk   = i_clk_vco,
            o_Q     = o_retim[i],
        )
        for i in range(1, n_retims)
    ]

    return instances()


@block
def retim_jitter_FF(cfg, noiseEn, ID, i_D, i_clk, o_Q):

    param = cfg.param

    w_raw_ff = Signal(bool(0))

    # D flip-flop sampling i_D on i_clk posedges. Instead of waking on every clock edge, it sleeps
    # until D differs from the stored Q, then waits for the next clock edge and samples D.
    # Equivalent to an @always(i_clk.posedge) FF (Q can only change when D != Q).
    @instance
    def ff_retim():
        q = bool(w_raw_ff._val)
        while True:
            while bool(i_D._val) == q:
                yield i_D
            yield i_clk.posedge
            d = bool(i_D._val)
            if d != q:
                w_raw_ff.next = d
                q = d

    jitter_delay =  jitter_delay_driver(cfg             = cfg,
                                        w_in            = w_raw_ff,
                                        o_out           = o_Q,
                                        noiseEn         = noiseEn,
                                        rst_clear       = False,
                                        prop_delay_s    = param.retim_prop_dly[ID], 
                                        input_freq_Hz   = param.VCO_freq_expected,
                                        noise_floor_dBc = param.retim_noise_floor,
                                        cross_freq_Hz   = param.retim_cross_freq,
                                        noise_seed      = param.retim_Nseed[ID])
    
    return instances()  

@block
def out_jitter_FF(cfg, noiseEn, ID, i_D, i_clk, o_Q):

    param = cfg.param

    w_raw_ff = Signal(bool(0))

    # D flip-flop sampling i_D on i_clk posedges. Instead of waking on every clock edge, it sleeps
    # until D differs from the stored Q, then waits for the next clock edge and samples D.
    # Equivalent to an @always(i_clk.posedge) FF (Q can only change when D != Q).
    @instance
    def ff_retim():
        q = bool(w_raw_ff._val)
        while True:
            while bool(i_D._val) == q:
                yield i_D
            yield i_clk.posedge
            d = bool(i_D._val)
            if d != q:
                w_raw_ff.next = d
                q = d

    jitter_delay =  jitter_delay_driver(cfg             = cfg,
                                        w_in            = w_raw_ff,
                                        o_out           = o_Q,
                                        noiseEn         = noiseEn,
                                        rst_clear       = False,
                                        prop_delay_s    = param.output_FF_prop_dly[ID], 
                                        input_freq_Hz   = param.VCO_freq_expected,
                                        noise_floor_dBc = param.output_FF_noise_floor,
                                        cross_freq_Hz   = param.output_FF_cross_freq,
                                        noise_seed      = param.output_FF_Nseed[ID])
    
    return instances()




# This is the multipath Selector for the 'Smart' pulse extension block:
@block
def multipath_feedback_V2(cfg, noiseEn, i_div, i_pSel, i_clk_vco, o_clk_FB):

    # In V2 the signal i_pSel now has M-1 signals inside, each has 2 bits (4 posible combinations)
    # Each of those 2 bits choses the pulse extension for each PFD/CP inseated of having a general one for every MUX

    param = cfg.param

    mux_out = [Signal(bool(0)) for _ in range(param.multpfb_order)]


    # Number of retiming stages needed for each SDM order.
    def N_retims(x):
        try:
            return [None, 2, 3, 5][x]
        except (IndexError, TypeError):
            raise ValueError(
                f"Unsupported SDM order: {x}. "
                "SDM_order must be 1, 2, or 3."
            )

    w_clk_retime = [Signal(bool(0)) for _ in range(N_retims(3))]

    inst_retimer = mpfb_retimer(cfg             = cfg,
                                noiseEn         = noiseEn,
                                i_div           = i_div,
                                i_clk_vco       = i_clk_vco,
                                o_retim         = w_clk_retime,
                                n_retims        = N_retims(3))

    @always_comb
    def muxes():
        # MUX OUT [M-1] corresponds to the PFD/CP with the LSB current (Is the fixed)
        mux_out[param.multpfb_order-1].next = w_clk_retime[0]

        # MUX OUT [0]   corresponds to the PFD/CP with the MSB current

        #mux_out[2].next = w_clk_retime[4]
        #mux_out[1].next = w_clk_retime[4]
        #mux_out[0].next = w_clk_retime[4]

        #mux_out[0].next = w_clk_retime[0]

        #print(f'Length ipsel: {len(i_pSel)}')
        #print(f'ipsel: {i_pSel}')

         
        for i in range(param.multpfb_order - 1):

            #print(mux_out[i])
            clk_id = int(i_pSel[i])
            if clk_id == 3:
                clk_id = 4

            mux_out[i].next =  w_clk_retime[clk_id]
        

    inst_output_FF = [
        out_jitter_FF(
            cfg     = cfg,
            noiseEn = noiseEn & param.outputFF_noiseEn,
            ID      = i,
            i_D     = mux_out[i],
            i_clk   = i_clk_vco,
            o_Q     = o_clk_FB[i],
        )
        for i in range(0, param.multpfb_order)
    ]
    return instances()


# ===================  Local configuration and parameters  =================== #
if __name__ == "__main__":
    class parameters(object):
        # Parameters are always specified in SI units
        def __init__(self):

            # Simulation time resolution: Attoseconds
            self.TIME_UNIT = 1e18
            self.pinkNrows = 32

            #=======================#
            #   MULTIPATH FEEBACK   #
            #=======================#

            self.multpfb_order = 8

            #=========#
            #   VCO   #
            #=========#

            self.VCO_center_freq = 250e6 * N              # Center Frequency of VCO [Hz]

            # Used for Open Loop simulations: Expected Steady-State period and freq are the iniatial parameters
            self.VCO_period_expected    = 1/self.VCO_center_freq    # [s]                  
            self.VCO_freq_expected      = self.VCO_center_freq      # [Hz]

            self.VCO_amplitude = 1                  # [V]

            self.kVCO = 100e6                       # [Hz/V]
            self.VCO_nonLin = False                 # Enables the non-linear control of the VCO
            self.Vctrl_range = 0                    # Irrelevant if VCO_nonLin is False
            self.K_nonLin = 0                       # Parameter from non-lin VCO ctrl function

            # Set noise sources on the Reference and the VCO
            self.VCO_noise_floor        = -105.9176      # [dBc/Hz] Flat noise
            self.VCO_1F2_crossover      = 1e4     # [Hz]     Crossover point between 1/f noise and white noise
            
            self.VCO_1F3_crossover      = 1       # [Hz]     Crossover between 1/f2 and 1/f3 noise
            
            self.noise_seed_VCO         = 4001      # Noise seed used for simulations

            self.VCO_EnNoiseFloor       = False


            #=======================#
            #   FREQUENCY DIVIDER   #
            #=======================#
                
            # Frequency Divider Settings:
            self.noise_seed_DIV = 566     # Noise seed used for simulations
            self.Divide_N = N

            self.DIV_PROP_DELAY     = 0   #(self.VCO_period_expected * self.Divide_N )/10    # [s]

            # Set noise sources on the Frequency Divider:
            self.dBcpHzf0_DIV       = -160 # -145 [dBc/Hz] Flat noise
            self.DIV_fcross         = 10   # 90e3 [Hz]     Crossover point between 1/f noise and white noise

            # This is basically the input frequency of the divider: Has this name cos in the PLL simulation takes the refer
            self.DIV_freq = self.VCO_freq_expected/ self.Divide_N

    class config(object):
        def __init__(self, param):
            self.param = param

























# ============================================================
# TESTBENCH
# ============================================================


if __name__ == "__main__":
    from multipath_model_cppll.common.helpers.driver import driver

    cfg   = config(parameters())
    param = cfg.param

    SIMULATION_CYCLES = 100_000



    @block
    def multipath_feedback_tb():

        # VCO
        w_Vctrl   = Signal(float(0))
        w_VCO_clkp = Signal(bool(0))
        w_VCO_clkn = Signal(bool(0))

        # Divider output
        w_N = Signal(int(50))
        w_DIV_clkp = Signal(bool(0))
        w_DIV_clkn = Signal(bool(0))

        # Static pSel
        i_pSel = Signal(intbv(1)[param.multpfb_order-1:])  # 5 = 0b101


        # Feedback outputs
        clk_FB = [Signal(bool(0)) for _ in range(param.multpfb_order)]

        # define instance : Voltage Controlled Oscillator
        inst_VCO = vco_model(
            cfg=cfg,
            noiseEn=False,
            i_Vctrl=w_Vctrl,
            o_lop=w_VCO_clkp,
            o_lon=w_VCO_clkn
        )

        inst_lo_divider_ideal = lo_divider_ideal(
            cfg=cfg,
            noiseEn=False,
            i_div=w_N,
            i_LOP=w_VCO_clkp,
            i_LON=w_VCO_clkp,
            o_LOP_PD=w_DIV_clkp,
            o_LON_PD=w_DIV_clkn
        )

        # DUT
        inst_dut = multipath_feedback(
            cfg         = cfg,
            i_div       = w_DIV_clkp,
            i_clk_vco   = w_VCO_clkp,
            i_pSel      = i_pSel,
            clk_FB      = clk_FB
        )

        # define instance : driver
        inst_driver = driver(
            i_clk=w_DIV_clkp,
            i_SIMULATION_CYCLES=SIMULATION_CYCLES
        )


        return instances()


# ============================================================
# Run
# ============================================================

if __name__ == "__main__":

    import os

    file_name = "multipath_feedback_tb"

    # Avoid repeatedly generating vcd file
    if os.path.exists(file_name + ".vcd"):
        os.remove(file_name + ".vcd")

    tb = multipath_feedback_tb()

    traceSignals.timescale = '1as'

    traceSignals.name = file_name

    tb.config_sim(trace=True)
    tb.run_sim()