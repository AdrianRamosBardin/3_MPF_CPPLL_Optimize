# Testbench of simple Integer Charge-Pump PLL

# Note: The code is being run from VS Code using the enviroment LowJitterPLL_env that runs Python 3.14.1
    # It also uses a IMEC branched version of the core package 'myhdl'

from myhdl import *
import os
import time

# Importing the models from their respective modules:
from models.vco_model import vco_model
from models.lo_divider import lo_divider_jitter
from models.CP_model_event import CP_model
from models.PFD_model import PFD_model
from models.loop_filter_model import loop_filter_model_exact_dynamic


#-- Behaviour code ---------------------------------------------------------------------------------
@block
def cppll_top(cfg, i_ref_clk, o_vco_clk_p, w_noise_vec):

    param         = cfg.param                           # Parameter object storing parameters for the simulation

    w_vco_control = Signal(float(0.0))                  # Control voltage for the VCO [V]

    w_CP_current = Signal(float(0.0))                   # Charge-Pump output current [A]
 
    w_div_clkp      = Signal(bool(0))                   # Non-Inverting Divider output signal
    w_div_clkn      = Signal(bool(0))                   # Inverting Divider output signal

    # o_vco_clk_p     = Signal(bool(0))                 # Not use this signal, use the CPPLL port one
    o_vco_clk_n     = Signal(bool(0))                   # Inverted output VCO

    w_up       = Signal(bool(0))                        # PFD UP signal
    w_dwn      = Signal(bool(0))                        # PFD DWN signal

    w_N = Signal(int(param.Divide_N))                   # INTEGER Divider Ratio


    # define instance	:	Phase Freq. Detector
    # brief				:	Non Ideal model of PFD.
    inst_PFD = PFD_model(cfg            = cfg, 
                        noiseEN         = False, # w_noise_vec["PFD"],
                        i_ref           = i_ref_clk,
                        i_clk_feedback  = w_div_clkp,
                        o_up            = w_up,
                        o_dwn           = w_dwn)
    
    # define instance	:	Charge Pump
    # brief				:	Non Ideal model of CP.
    inst_CP = CP_model (cfg       = cfg, 
                        noiseEn   = False, # w_noise_vec["CP"], 
                        i_updt    = o_vco_clk_p, 
                        i_up      = w_up, 
                        i_dwn     = w_dwn, 
                        o_current = w_CP_current)

    # define instance	:	Type-II Current Loop Filter model (Exact Dynamics - No discrete time linear aproximation)
    # brief				:	Non Ideal model of Loop Filter.
    inst_Aloop_Filter_exact_dyn = loop_filter_model_exact_dynamic(cfg               = cfg,
                                                                  noiseEn           = False, # w_noise_vec["FLT"],
                                                                  i_updt            = o_vco_clk_p,
                                                                  i_current_input   = w_CP_current,
                                                                  o_voltage_output  = w_vco_control)
                        
    # define instance	:	Voltage Controlled Oscillator
    # brief				:	Non Ideal model of VCO.                    
    inst_vco_ideal_model = vco_model   (cfg          = cfg,
                                        noiseEn      = w_noise_vec["VCO"],
                                        i_Vctrl      = w_vco_control,
                                        o_lop        = o_vco_clk_p,
                                        o_lon        = o_vco_clk_n)
    
    # define instance	:	Integer Frequency Divider
    # brief				:	Non Ideal model of Divider.
    inst_lo_divider_ideal = lo_divider_jitter  (cfg          = cfg,
                                                noiseEn      = False, # w_noise_vec["DIV"],
                                                i_div        = w_N,
                                                i_LOP        = o_vco_clk_p,
                                                i_LON        = o_vco_clk_n,
                                                o_LOP_PD     = w_div_clkp,
                                                o_LON_PD     = w_div_clkn)


    return instances()

# local testbench
def runSim(noiseSource):

    from myhdl import traceSignals
    from config.parameters import parameters
    from config.config import config

    from models.ref_clk import ref_model
    
    from common.helpers.driver import driver
    from common.helpers.write_data_to_file_am import write_data_to_file_am
    #from common.helpers.write_data_to_file_value import write_data_to_file_value

    cfg   = config(parameters())
    param = cfg.param

    SIMULATION_CYCLES   = 100_000             # Number of reference clock cycles that the simulation will run

    file_name = "basic_int_cppll_" + noiseSource

    # Open the CSV file where the clock edges time-stamps will be saved
    vco_fid = open(file_name + ".csv",'w')


    # Dictionary with the enabled sources:
    noiseDict = {
        "VCO": False,
        "FLT": False,
        "PFD": False,
        "CP":  False,
        "PFD": False,
        "DIV": False
    }

    # Update the noise source dictionary:
    if noiseSource == "FULL":   # Run simulation with every noise source active
        for key in noiseDict:
            noiseDict[key] = True
    else:                       # Specific noise source
        noiseDict.update({noiseSource: True})

    # Main TestBench
    @block
    def model_int_cp_pll_top_tb():

        w_clk    = Signal(bool(0))          # REFERENCE OSC Signal

        w_vco_p  = Signal(bool(0))          # VCO Positive OSC Signal
        
        # function : clkgen
        # brief    : Generate the reference clock for the PLL
        enableREF = ( noiseSource == "REF" or noiseSource == "FULL" )
        inst_clk =ref_model(cfg     = cfg,
                            noiseEn = enableREF,
                            o_clk   = w_clk)
        

        # function : entire CPPLL
        # brief    : Charhe Pump PLL TOP Level testbench
        inst_cppll_top =cppll_top(cfg           = cfg,
                                  i_ref_clk       = w_clk,
                                  o_vco_clk_p     = w_vco_p,
                                  w_noise_vec     = noiseDict)

        # define instance	:	driver
        # brief				:	generate the stimuli for the DUT
        inst_driver = driver(i_clk = w_clk,
                             i_SIMULATION_CYCLES = SIMULATION_CYCLES)

        # function : write data
        # brief    : write data to csv file
        write_data_to_file_am_inst  = write_data_to_file_am(i_lop_RF = w_vco_p,
                                                            enable = True,
                                                            dco_fid = vco_fid)        

        return instances()


    # replace existing vcd file
    if os.path.exists(file_name + ".vcd"):
        os.remove(file_name + ".vcd" )

    # Creating the testbench:
    tb = model_int_cp_pll_top_tb()

    traceSignals.timescale = '1as'
    traceSignals.name = file_name
    tb.config_sim(trace= (noiseSource == "FULL"))

    t0 = time.time()

    tb.run_sim()

    elapsed = time.time() - t0
    print("Simulation " + noiseSource + " time: %.3f seconds" % elapsed)

    # Closing the CSV registring file:
    vco_fid.flush()
    vco_fid.close()