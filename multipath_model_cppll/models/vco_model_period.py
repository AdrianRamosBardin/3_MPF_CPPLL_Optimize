# Run from CMD (top dir) python -m multipath_model_cppll.models.vco_model_period
from myhdl import *
from math import sqrt, sin, pi

from myhdl import *
from math import sqrt, sin, pi

try:
    from multipath_model_cppll.common.helpers.noise import noise
    from multipath_model_cppll.models.jitter_delay_drvr import jitter_delay_driver
    from multipath_model_cppll.models.period_delay_drvr import period_delay_driver
    from multipath_model_cppll.models.lo_divider import lo_divider_jitter
except ImportError:
    from common.helpers.noise import noise
    from models.jitter_delay_drvr import jitter_delay_driver
    from models.period_delay_drvr import period_delay_driver
    from models.lo_divider import lo_divider_jitter
@block
def vco_model(cfg, noiseEn, i_Vctrl, o_lop, o_lon, o_period):
    # Author: Adrian Ramos Bardin
    # Date of creation: 23/01/2026
    # Last Modification: 09/03/2026

    param = cfg.param

    wht_noisescale = sqrt( (10**(((param.VCO_noise_floor)/10))) *  param.VCO_period_expected/((2*pi)**2) )                  # Not used for noise floor (The noise floor is added later by a Delay_Jitter block)

    NOISESCALE_1F2 = (wht_noisescale*(2*pi*param.VCO_1F2_crossover*(param.VCO_period_expected)))                                                                                    # 1/f^2 Scaling of P. Noise
    NOISESCALE_1F3 = sqrt(param.VCO_1F3_crossover**3*10**(((param.VCO_noise_floor-3)/10.0))*((param.VCO_1F2_crossover/param.VCO_1F3_crossover))**2/(param.VCO_freq_expected)**4)    # 1/f^3 Scaling of P. Noise

    noiseSource = noise(param.noise_seed_VCO, pinkNrows = param.pinkNrows)                                                  # Initialization of noise source

    freq_basic = param.VCO_center_freq # This is the central frequency -> Vcontrol is centered arround 0

    # Arbritary 1 GHz initial condition for the sginals:
    #period_ideal        = Signal(float((1/param.VCO_center_freq) * param.TIME_UNIT))    # Actual period of the VCO
    period_ideal        = Signal(int((1/param.VCO_center_freq) * param.TIME_UNIT))    # Actual period of the VCO
    freq_GHz            = Signal(float(param.VCO_center_freq/1e9))                      # Actual freq of the VCO

    freq_ideal          = Signal(int(param.VCO_center_freq))    # Frequency of VCO without Pnoise
    
    period_error        = Signal(int(0.0))        # Error in the freq of the VCO caused by P.Noise

    w_lop_jitt_del      = Signal(bool(0))       # VCO output after jitter_delay with added flat P.Noise floor
    w_lop               = Signal(bool(0))       # VCO output without flat P.Noise floor

    w_period_flick      = Signal(int(0))        # Period og the oscillation period in the simulation time unit (Not in seconds)
    w_period            = Signal(int(0))        # Period og the oscillation delayed with the jitter delay block

    @instance
    def freqGen():
        start_delay_vco = int(1)                                # Optional startup delay
        yield delay(start_delay_vco)

        while True:
            # Turn OFF and ON of the VCO internal 'w_lop' (Only 1F2 & 1F3 P.Noise profile)
            w_lop.next = 1
            # VCO Non Linearity in freq vs Vtune: Vctrl_range is (for expl) 400mV if Vctr c [300, 700] mV
            if param.VCO_nonLin:
                freq_control = param.kVCO * ( i_Vctrl + (param.K_nonLin*sin(pi* (i_Vctrl* (param.Vctrl_range)/2))) )
            else:
                freq_control = i_Vctrl*param.kVCO                  # Linear control

            net_freq = freq_basic + freq_control                    # [Hz]
            min_freq_Hz = param.VCO_center_freq * 0.05
            net_freq = max(min_freq_Hz, net_freq)

            net_period_time_unit = (1/net_freq)*param.TIME_UNIT

            freq_ideal.next = int(net_freq)                        # Saving signal for output .vcd visulalization and debug
            period_ideal.next = int(net_period_time_unit)          # Saving signal for output .vcd visulalization and debug

            freq_GHz.next = 1e-9 * net_freq                   # Saving signal for output .vcd visulalization and debug

            # Noise source
            if noiseEn:
                noise_1f2   = (NOISESCALE_1F2 * noiseSource.whiteNoiseGenerator()  * param.TIME_UNIT)       # This generates a flat spectrum (1/f2 after integrating)
                noise_1f3   = (NOISESCALE_1F3 * noiseSource.pinkNoiseGenerator()  * param.TIME_UNIT)        # This generates a flicker spectrum (1/f3 after integrating)

            else:
                noise_1f2   = 0
                noise_1f3   = 0

            total_noise = noise_1f2 + noise_1f3             # Here there is only 1/f2 and 1/f3 noise
            period_error.next = int(total_noise)        # Total variation on the nominal period effectively

            vco_noisy_period = net_period_time_unit + total_noise  # Actual used VCO period
            w_period_flick.next = int(vco_noisy_period)

            
            T1 = int(vco_noisy_period/2)     # VCO LOW time
            T2 = int(vco_noisy_period - T1)  # VCO UP time
            
            yield delay(T1)
            w_lop.next = 0
            yield delay(T2)
            

    # To apply flat noise floor we need a delay as jitter can be negative
    # Prop. Delay > 10 * sigma_jitter -> Prob. of negative delay ~ 7.6923e-23 -> Prob. of neg. delay on full simulation ~ 7.6923e-23 * (Tsim / Tvco)
    # For 10 KHz min freq. with x10 avg. Tsim = 1ms | Fvco (max) ~ 30 GHz -> Tvco (min) ~ 30 ps -> Prob. Error = 2.56e-15

    # Use Tvco/10
    prop_delay = (1/param.VCO_freq_expected)/10              

    # Instanciation of Jitter_Delay block: Input -> w_lop | Output -> w_lop_jitt_del
    jitter_delay =  jitter_delay_driver(cfg             = cfg,
                                        w_in            = w_lop,
                                        o_out           = w_lop_jitt_del,
                                        noiseEn         = noiseEn & param.VCO_EnNoiseFloor,
                                        rst_clear       = False,
                                        prop_delay_s    = prop_delay, 
                                        input_freq_Hz   = param.VCO_freq_expected,
                                        noise_floor_dBc = param.VCO_noise_floor,
                                        cross_freq_Hz   = 0,
                                        noise_seed      = param.noise_seed_VCO_FLOOR)
    
    period_delay =  period_delay_driver(cfg             = cfg,
                                        w_in            = w_period_flick,
                                        o_out           = w_period,
                                        noiseEn         = noiseEn & param.VCO_EnNoiseFloor,
                                        rst_clear       = False,
                                        prop_delay_s    = prop_delay, 
                                        input_freq_Hz   = param.VCO_freq_expected,
                                        noise_floor_dBc = param.VCO_noise_floor,
                                        cross_freq_Hz   = 0,
                                        noise_seed      = param.noise_seed_VCO_FLOOR)
    
    # Assign signals to the output signal ports of the VCO
    @always_comb
    def output_assign():
        o_lon.next = not bool(w_lop_jitt_del)
        o_lop.next = w_lop_jitt_del

        o_period.next = w_period

    return instances()

# To run the test bench run in the correct enviroment: python -m basic_model_sspll.models.vco_model

# ===================  Local configuration and parameters  =================== #
if __name__ == "__main__":
    class parameters(object):
        # Parameters are always specified in SI units
        def __init__(self):

            # Simulation time resolution: Attoseconds
            self.TIME_UNIT = 1e18
            self.pinkNrows = 32

            #=========#
            #   VCO   #
            #=========#

            self.VCO_center_freq = 1e6              # Center Frequency of VCO [Hz]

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

            self.VCO_EnNoiseFloor       = True


            #=======================#
            #   FREQUENCY DIVIDER   #
            #=======================#
                
            # Frequency Divider Settings:
            self.noise_seed_DIV = 566     # Noise seed used for simulations
            self.Divide_N = 20

            self.DIV_PROP_DELAY     = 0   #(self.VCO_period_expected * self.Divide_N )/10    # [s]

            # Set noise sources on the Frequency Divider:
            self.dBcpHzf0_DIV       = -160 # -145 [dBc/Hz] Flat noise
            self.DIV_fcross         = 10   # 90e3 [Hz]     Crossover point between 1/f noise and white noise

            # This is basically the input frequency of the divider: Has this name cos in the PLL simulation takes the refer
            self.DIV_freq = self.VCO_freq_expected/ self.Divide_N

    class config(object):
        def __init__(self, param):
            self.param = param


# ===================  Local Test Bench  =================== #
if __name__ == "__main__":
    from multipath_model_cppll.common.helpers.driver import driver
    from multipath_model_cppll.common.helpers.write_data_to_file_am import *

    import os
    
    cfg   = config(parameters())
    param = cfg.param

    SIMULATION_CYCLES   = 10_000 # Number of reference clock cycles that the simulation will run

    file_name = "VCO_model_tb"

    # Open the CSV file where the clock edges time-stamps will be saved
    vco_fid = open( file_name + ".csv",'w')

    @block
    def VCO_model_tb():

        # VCO Output Signals:
        w_VCO_clkp = Signal(bool(0))
        w_VCO_clkn = Signal(bool(0))

        w_DIV_clkp = Signal(bool(0))
        w_DIV_clkn = Signal(bool(0))

        # VCO Control Voltage
        w_Vctrl    = Signal(float(0.0))

        # Period of the VCO
        w_vco_period    = Signal(int(0))
        w_vco_period_dly    = Signal(int(0))
        w_period_meas  = Signal(int(0))

        @always(w_VCO_clkp.negedge)
        def period_capture():
            w_vco_period_dly.next = w_vco_period

        @instance
        def period_measure():
            t_prev = 0

            while True:
                yield w_VCO_clkp.posedge
                t_now = now()

                # Compute period (skip first measurement if needed)
                t_meas = t_now - t_prev
                w_period_meas.next = t_meas
                t_prev = t_now


        


        # Frequency modulation freq. [Hz]
        FM_freq = 0                                                    # If FM_freq = 0 -> No moduulation applied -> Vctrl =  0 (cte.)
        FM_period =  1/FM_freq if FM_freq else 0
        FM_sampling_period = int( (FM_period/50) * param.TIME_UNIT )    # [attoseconds]

        @instance
        def FM_modulation():
            while FM_freq:
                yield delay(FM_sampling_period)
                t_now_sec = now() / param.TIME_UNIT
                w_Vctrl.next = 0.1 * sin( 2*pi*FM_freq * t_now_sec)

        # define instance	:	Voltage Controlled Oscillator
        # brief				:	Non Ideal model of VCO.
        inst_VCO= vco_model(cfg         = cfg, 
                            noiseEn     = True,
                            i_Vctrl     = w_Vctrl,
                            o_lop       = w_VCO_clkp,
                            o_lon       = w_VCO_clkn,
                            o_period    = w_vco_period)

        inst_lo_divider_ideal = lo_divider_jitter  (cfg          = cfg,
                                                    noiseEn      = False,
                                                    i_div        = param.Divide_N,
                                                    i_LOP        = w_VCO_clkp,
                                                    i_LON        = w_VCO_clkp,
                                                    o_LOP_PD     = w_DIV_clkp,
                                                    o_LON_PD     = w_DIV_clkn)


        # define instance	:	driver
        # brief				:	progress bar utility
        inst_driver = driver(i_clk = w_DIV_clkp,
                             i_SIMULATION_CYCLES = SIMULATION_CYCLES)      

        # function : write data
        # brief    : write data to csv file
        write_data_to_file_am_inst  = write_data_to_file_am(i_lop_RF    = w_DIV_clkp,
                                                            enable      = True,
                                                            dco_fid     = vco_fid)
   

        return instances()
        
    # Avoid repeatedly generating vcd file
    if os.path.exists(file_name + ".vcd"):
        os.remove(file_name + ".vcd")

    tb = VCO_model_tb()

    traceSignals.timescale = '1as'
    traceSignals.name = file_name
    tb.config_sim(trace = True)                # There is not that much going on so no need to stote the .vcd

    tb.run_sim()
    
    # Closing the CSV registring file:
    vco_fid.flush()
    vco_fid.close()
