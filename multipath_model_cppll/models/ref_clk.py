# Run from CMD (top dir) python -m basic_model_sspll.models.ref_clk

from myhdl import *
from math import sqrt, sin, pi


try:
    from integer_model_cppll.common.helpers.noise import noise
    from integer_model_cppll.models.jitter_delay_drvr import jitter_delay_driver
except ImportError:
    from common.helpers.noise import noise
    from models.jitter_delay_drvr import jitter_delay_driver

@block
def ref_model(cfg, noiseEn, o_clk):
    # Author: Adrian Ramos Bardin
    # Date of creation: 27/01/2026
    # Last Modification: 09/03/2026

    param = cfg.param

    wht_noisescale = sqrt( (10**(((param.REF_noise_floor)/10))) *  param.REF_period_expected/((2*pi)**2) )                  # Not used for noise floor (The noise floor is added later by a Delay_Jitter block)

    NOISESCALE_1F2 = (wht_noisescale*(2*pi*param.REF_1F2_crossover*(param.REF_period_expected)))                                                                                    # 1/f^2 Scaling of P. Noise
    NOISESCALE_1F3 = sqrt(param.REF_1F3_crossover**3*10**(((param.REF_noise_floor-3)/10.0))*((param.REF_1F2_crossover/param.REF_1F3_crossover))**2/(param.REF_freq)**4)    # 1/f^3 Scaling of P. Noise

    noiseSource = noise(param.noise_seed_REF, pinkNrows = param.pinkNrows)                                                  # Initialization of noise source

    # Arbritary 1 GHz initial condition for the sginals:
    period_ideal        = 1/(param.REF_freq)*param.TIME_UNIT
    freq_ideal          = param.REF_freq

    period_error        = Signal(int(0))        # Error in the freq of the REF caused by P.Noise

    w_clk_jitt_del      = Signal(bool(0))       # REF output after jitter_delay with added flat P.Noise floor
    w_clk_buffered      = Signal(bool(0))       # REF output after being buffered
    w_clk               = Signal(bool(0))       # REF output without flat P.Noise floor

    @instance
    def freqGen():
        start_delay_ref = int(1)                                # Optional startup delay
        yield delay(start_delay_ref)

        while True:
            w_clk.next = 1
            # Noise source
            if noiseEn:
                noise_1f2   = (NOISESCALE_1F2 * noiseSource.whiteNoiseGenerator()  * param.TIME_UNIT)       # This generates a flat spectrum (1/f2 after integrating)
                noise_1f3   = (NOISESCALE_1F3 * noiseSource.pinkNoiseGenerator()  * param.TIME_UNIT)        # This generates a flicker spectrum (1/f3 after integrating)

            else:
                noise_1f2   = 0
                noise_1f3   = 0

            total_noise = noise_1f2 + noise_1f3             # Here there is only 1/f2 and 1/f3 noise
            period_error.next = int(total_noise)        # Total variation on the nominal period effectively

            vco_noisy_period = period_ideal + total_noise   # Actual used VCO period

            T1 = int( vco_noisy_period/2 )                  # VCO LOW time
            T2 = int( vco_noisy_period - T1 )               # VCO UP time

            # Turn OFF and ON of the VCO internal 'w_lop' (Only 1F2 & 1F3 P.Noise profile)
            yield delay(T1)
            w_clk.next = 0
            yield delay(T2)

            #yield delay(T1)
            #w_clk.next = 1
            #yield delay(T2)
            #w_clk.next = 0
           
    # Use Tref/10
    prop_delay = (1/param.REF_freq)/10              

    # Instanciation of Jitter_Delay block: Input -> w_clk | Output -> w_clk_jitt_del
    jitter_delay =  jitter_delay_driver(cfg             = cfg,
                                        w_in            = w_clk,
                                        o_out           = w_clk_jitt_del,
                                        noiseEn         = noiseEn & param.REF_EnNoiseFloor,
                                        rst_clear       = False,
                                        prop_delay_s    = prop_delay, 
                                        input_freq_Hz   = param.REF_freq,
                                        noise_floor_dBc = param.REF_noise_floor,
                                        cross_freq_Hz   = 0,
                                        noise_seed      = param.noise_seed_REF_FLOOR)

    # Instanciation of Jitter_Delay block: Input -> w_clk_jitt_del | Output -> w_clk_buffered
    buffer_delay =  jitter_delay_driver(cfg             = cfg,
                                        w_in            = w_clk_jitt_del,
                                        o_out           = w_clk_buffered,
                                        noiseEn         = noiseEn & param.REF_BUFF_EnNoiseFloor,
                                        rst_clear       = False,
                                        prop_delay_s    = prop_delay, 
                                        input_freq_Hz   = param.REF_freq,
                                        noise_floor_dBc = param.REF_BUFF_noise_floor,
                                        cross_freq_Hz   = param.REF_BUFF_1F1_crossover,
                                        noise_seed      = param.noise_seed_REF_BUFF)
    
    # Assign signals to the output signal ports of the REF
    @always_comb
    def output_assign():
        o_clk.next = w_clk_buffered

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
            #   REF   #
            #=========#

            self.REF_freq        = 150e6                         # Center Frequency of REF [Hz]

            self.REF_period_expected    = 1/self.REF_freq        # [s]                   


            #self.REF_amplitude = 1                  # [V]

            # Set noise sources on the REF
            self.REF_noise_floor        = -160      # [dBc/Hz] Flat noise
            self.REF_1F2_crossover      = 1e6      # [Hz]     Crossover point between 1/f noise and white noise
            
            self.REF_1F3_crossover      = 100e3     # [Hz]     Crossover between 1/f2 and 1/f3 noise
            
            self.noise_seed_REF         = 4002      # Noise seed used for simulations

    class config(object):
        def __init__(self, param):
            self.param = param


# ===================  Local Test Bench  =================== #
if __name__ == "__main__":
    from integer_model_cppll.common.helpers.driver import driver
    from integer_model_cppll.common.helpers.write_data_to_file_am import *

    import os
    
    cfg   = config(parameters())
    param = cfg.param

    SIMULATION_CYCLES   = 1_000_000 # Number of reference clock cycles that the simulation will run

    file_name = "REF_model_tb"

    # Open the CSV file where the clock edges time-stamps will be saved
    ref_fid = open( file_name + ".csv",'w')

    @block
    def REF_model_tb():

        # REF Output Signals:
        w_REF_clk = Signal(bool(0))


        # define instance	:	Voltage Controlled Oscillator
        # brief				:	Non Ideal model of VCO.
        inst_PFD= ref_model(cfg         = cfg, 
                            noiseEn     = True,
                            o_clk       = w_REF_clk)

        
        # define instance	:	driver
        # brief				:	progress bar utility
        inst_driver = driver(i_clk = w_REF_clk,
                             i_SIMULATION_CYCLES = SIMULATION_CYCLES)      

        # function : write data
        # brief    : write data to csv file
        write_data_to_file_am_inst  = write_data_to_file_am(i_lop_RF    = w_REF_clk,
                                                            enable      = True,
                                                            dco_fid     = ref_fid)
   

        return instances()
        
    # Avoid repeatedly generating vcd file
    if os.path.exists(file_name + ".vcd"):
        os.remove(file_name + ".vcd")

    tb = REF_model_tb()

    traceSignals.timescale = '1as'
    traceSignals.name = file_name
    tb.config_sim(trace = False)                # There is not that much going on so no need to stote the .vcd

    tb.run_sim()
    
    # Closing the CSV registring file:
    ref_fid.flush()
    ref_fid.close()
