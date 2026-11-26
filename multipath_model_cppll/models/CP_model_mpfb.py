# python -m integer_model_cppll.models.CP_model
from myhdl import *
from math import sqrt, exp

if __name__ == "__main__":
    from integer_model_cppll.common.helpers.noise import noise
else: 
    from common.helpers.noise import noise

try:
    from integer_model_cppll.models.jitter_delay_drvr import jitter_delay_driver
except ImportError:
    from models.jitter_delay_drvr import jitter_delay_driver

import numpy as np

if __name__ == "__main__":              # Modules used in the test bench
    import matplotlib.pyplot as plt
    from matplotlib import rc, mlab
    from scipy.stats import norm
    from scipy.signal import welch
    
    import random

    from math import isfinite, pi

    rc('font', family='Sans')

    NOISE_MODE = "Folded"   # Connects UP and DWN to the PDF
    #NOISE_MODE = "Fixed"   # Connects UP and DWN both to logic '1'

    TEST = 'noise'          # Plots PSD of the output current of the CP
    TEST = 'trans_func'     # Iout vs. Phase Difference
    #TEST = 'impulse'       # Impulse response of the RC filter


@block
def CP_model(cfg, noiseEn, ID, i_updt, i_up, i_dwn, i_nomCurr, o_current):
    
    param = cfg.param

    # This CP's own seed is noise_seed_up[ID]; its sub-blocks derive their seeds from it
    cp_seed = param.noise_seed_up[ID]
    noiseSource_up  = noise(param.noise_seed_up[ID],  pinkNrows = param.pinkNrows)
    noiseSource_dwn = noise(param.noise_seed_dwn[ID], pinkNrows = param.pinkNrows)

    # sigma_tot = sqrt( (sigma_i_up**2) + (sigma_i_dwn**2) + (sigma_1f_up**2) + (sigma_1f_up**2) )

    dead_time = param.tau[ID] * param.TIME_UNIT # [as]

    # --- Internal states ---
    w_v_up  = Signal(bool(0))
    w_v_dwn = Signal(bool(0))

    w_missmatch =  Signal(bool(0))

    w_dly_clear_up = Signal(bool(0))
    w_dly_clear_dwn = Signal(bool(0))
    w_dly_clear_mss = Signal(bool(0))

    w_v_up_dly = Signal(bool(0))
    w_v_dwn_dly = Signal(bool(0))
    w_missmatch_dly =  Signal(bool(0))

    last_time_up    = Signal(int(0))
    last_time_dwn   = Signal(int(0))

    i_noise_up   = Signal(float(0.0))
    i_noise_dwn = Signal(float(0.0))

    up_norm =  Signal(float(0))
    dwn_norm =  Signal(float(0))

    # --- Parameters (SI units) ---
    tau = float(param.tau[ID])

    Inom_up  = float(i_nomCurr * (1- (param.CP_missmatch[ID]/2) ))
    Inom_dwn = float(i_nomCurr * (1+ (param.CP_missmatch[ID]/2) ))

    gm_up = param.gmId * Inom_up
    gm_dwn = param.gmId * Inom_dwn

    sigma_i_up  = sqrt((4*param.k_B*param.TEMP_K*gm_up*param.gamma) * (param.sampleNoise_CP_Freq / 2.0))
    sigma_1f_up = sqrt((4*param.k_B*param.TEMP_K*gm_up*param.gamma) * (param.sampleNoise_CP_Freq / 2.0))

    sigma_i_dwn  = sqrt((4*param.k_B*param.TEMP_K*gm_dwn*param.gamma) * (param.sampleNoise_CP_Freq / 2.0))
    sigma_1f_dwn = sqrt((4*param.k_B*param.TEMP_K*gm_dwn*param.gamma) * (param.sampleNoise_CP_Freq / 2.0))



    # Basic sanity
    if (tau < 0.0):
        raise ValueError(" tau must be positive real numbers.")

    # Latest drawn noise currents [up, dwn]. Noise is drawn on every i_updt edge (same random
    # sequence as before), but only pushed into the i_noise_* Signals while the CP conducts:
    # when all branches are off the output is 0 whatever the noise, so updating the Signals (and
    # re-evaluating current_out) at every VCO edge was pure overhead. current_out reads the
    # latest values from `nz`; the Signals only act as re-evaluation triggers.
    nz = [0.0, 0.0]

    # Noise process only exists when noise is on (when off, the noise stays 0.0)
    if noiseEn and (param.TEMP_K > 0):
        @always(i_updt.posedge)
        def updateNoise():
            # Only update Noise with i_updt signal as is more or less constant in frequency, this gives an expected noise bandwidth
            wht_noise_up = sigma_i_up * noiseSource_up.whiteNoiseGenerator()
            pnk_noise_up = sigma_1f_up * noiseSource_up.pinkNoiseGenerator()
            nz[0] = wht_noise_up + pnk_noise_up

            wht_noise_dwn = sigma_i_dwn * noiseSource_dwn.whiteNoiseGenerator()
            pnk_noise_dwn = sigma_1f_dwn * noiseSource_dwn.pinkNoiseGenerator()
            nz[1] = wht_noise_dwn + pnk_noise_dwn

            if w_v_up_dly._val or w_v_dwn_dly._val or w_missmatch_dly._val:
                i_noise_up.next = nz[0]
                i_noise_dwn.next = nz[1]

    UP_jitter_delay =   jitter_delay_driver(cfg             = cfg,
                                            w_in            = w_v_up,
                                            o_out           = w_v_up_dly,
                                            noiseEn         = False,                # No jitter (Only Delay)
                                            rst_clear       = w_dly_clear_up,
                                            prop_delay_s    = tau,
                                            input_freq_Hz   = param.REF_freq,
                                            noise_floor_dBc = -200,
                                            cross_freq_Hz   = 0,
                                            noise_seed      = param.sub_seed(cp_seed, "dly_up"))
    
    DWN_jitter_delay =  jitter_delay_driver(cfg             = cfg,
                                            w_in            = w_v_dwn,
                                            o_out           = w_v_dwn_dly,
                                            noiseEn         = False,                # No jitter (Only Delay)
                                            rst_clear       = w_dly_clear_dwn,
                                            prop_delay_s    = tau,
                                            input_freq_Hz   = param.REF_freq,
                                            noise_floor_dBc = -200,
                                            cross_freq_Hz   = 10e6,
                                            noise_seed      = param.sub_seed(cp_seed, "dly_dwn"))
    
    MSS_jitter_delay =  jitter_delay_driver(cfg             = cfg,
                                            w_in            = w_missmatch,
                                            o_out           = w_missmatch_dly,
                                            noiseEn         = False,                # No jitter (Only Delay)
                                            rst_clear       = w_dly_clear_mss,
                                            prop_delay_s    = tau,
                                            input_freq_Hz   = param.REF_freq,
                                            noise_floor_dBc = -200,
                                            cross_freq_Hz   = 0,
                                            noise_seed      = param.sub_seed(cp_seed, "dly_mss"))
    
    @instance
    def update_up():
        while True:
            yield w_v_up
            up_norm.next = 1.0
            now_unit_up = now()
            dt_units = now_unit_up - last_time_up
            if dt_units <= 0:
                dt_units = 1

            last_time_up.next = now_unit_up

            if dt_units < dead_time:
                up_norm.next = dt_units/dead_time

    @instance
    def update_dwn():
        while True:
            yield w_v_dwn
            dwn_norm.next = 1.0
            now_unit_dwn = now()
            dt_units = now_unit_dwn - last_time_dwn
            if dt_units <= 0:
                dt_units = 1

            last_time_dwn.next = now_unit_dwn

            if dt_units < dead_time:
                dwn_norm.next = dt_units/dead_time

    @always_comb
    def updt_dly():
        w_v_up.next         = (i_up != i_dwn) and i_up 
        w_v_dwn.next        = (i_up != i_dwn) and i_dwn

        w_missmatch.next     = i_up and i_dwn

        w_dly_clear_mss.next = w_dly_clear_up | w_dly_clear_dwn

    @always(w_v_up_dly, up_norm, w_v_dwn_dly, dwn_norm, w_missmatch_dly, i_noise_up, i_noise_dwn)
    def current_out():
        n_up, n_dwn = nz
        up_current    = w_v_up_dly  * (up_norm * (Inom_up  + n_up))
        dwn_current   = w_v_dwn_dly  * (dwn_norm * (Inom_dwn + n_dwn))
        mss_current   = w_missmatch_dly * ( (Inom_up  + n_up) - (Inom_dwn + n_dwn))

        o_current.next = up_current - dwn_current + mss_current

    return instances()


# ===================  Local configuration and parameters  =================== #

if __name__ == "__main__":
    class parameters(object):
        # Parameters are always specified in SI units
        def __init__(self):

            # -------------------------------------------------------------
            # Global simulation parameters
            # -------------------------------------------------------------
            self.TIME_UNIT = 1e18        # Attoseconds
            self.noise_seed = 101
            self.pinkNrows = 32

            self.k_B = 1.38e-23     # [J/K]
            self.TEMP_K = 300
            
            
            self.gamma = 2/3
            self.gm_up = 1e-3
            self.gm_dwn = 0
            self.sampleNoise_CP_Freq = 150e6
            self.CP_fcross = 1 # Just make white noise

            self.noise_seed_up = 102
            self.noise_seed_dwn = 103

            self.tau = 1e-12

            # -------------------------------------------------------------
            # Charge pump electrical parameters
            # -------------------------------------------------------------
            # Nominal UP and DOWN current (A)
            self.Inom_up = 0 # 50e-6          # 50 μA
            self.Inom_dwn = 0
            
            self.rstDelay = 10e-12
            self.PFD_prop_delay = 20e-12

            self.REF_freq = 150e6

    class config(object):
        def __init__(self, param):
            self.param = param


# ===================  Local Auxiliary Modules  =================== #
if __name__ == "__main__":
    print("No auxiliary modules avalible")


# ===================  Local Test Bench  =================== #
if __name__ == "__main__":
    print("No testbench avalible")
    