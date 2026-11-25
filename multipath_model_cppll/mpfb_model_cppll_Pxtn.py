# Testbench of simple Integer Charge-Pump PLL

# Note: The code is being run from VS Code using the enviroment LowJitterPLL_env that runs Python 3.14.1
    # It also uses a IMEC branched version of the core package 'myhdl'

from myhdl import *
import os
import time
from math import floor

# Importing the models from their respective modules:
from models.vco_model import vco_model
from models.lo_divider import lo_divider_ideal
from models.CP_model_mpfb import CP_model
from models.PFD_model_mpfb import PFD_model
from models.sampled_loop_filter_model import loop_filter_model_swtchd_dynmic

from models.multipath_selector import multipath_feedback
from models.accumulator_mpfb import multpfb_accumulator, multpfb_accumulator_requantizer, multpfb_accumulator_fxp
from models.SD_modulator import mash_modulator



#-- Behaviour code ---------------------------------------------------------------------------------
@block
def cppll_top(cfg, i_ref_clk, o_vco_clk_p, i_MASH_en):

    param           = cfg.param                                     # Parameter object storing parameters for the simulation

    w_vco_control   = Signal(float(0.0))                            # Control voltage for the VCO [V]
    w_FLT_current   =  Signal(float(0))                             # Total current inyected in the filter [A]

    # o_vco_clk_p     = Signal(bool(0))                             # Not use this signal, use the CPPLL port one
    o_vco_clk_n     = Signal(bool(0))                               # Inverted output VCO

    w_ref_clk_n     = Signal(bool(0))                               # Inverted output VCO

    w_N             = Signal(int(param.Divide_N))                   # Instantaneous divider ratio  
    w_alpha = Signal(intbv(param.frac_alpha)[param.frac_width:])    # Fixed-Point fractional part

    w_div_clkp      = Signal(bool(0))                               # MMD divider Non-Inverting output signal
    w_div_clkn      = Signal(bool(0))                               # MMD divider Inverting output signal

    # Arrayed Signals:
    w_up  = [Signal(bool(0)) for _ in range(param.multpfb_order)]               # PFD UP signals
    w_dwn = [Signal(bool(0)) for _ in range(param.multpfb_order)]               # PFD DWN signals

    w_fb_clkp = [Signal(bool(0)) for _ in range(param.multpfb_order)]           # MPFB FB clocks

    w_CP_current = [Signal(float(0)) for _ in range(param.multpfb_order)]       # CP individual current signals


    # Output of MASH modulator
    w_MASH_out      = Signal(int(0))                            # This is integer
    w_MASH_out_dly  = Signal(int(0))                            # Delayed version

    w_MASH_en   = Signal(bool(0))                               # Status signal that shows weather the MASH is already active -> Controls the Q-Error Accumulator
    w_acc_en    = Signal(bool(0))                               # Eneable signal of the fractional accumulated quantization error

    # MPFB Command-Control
    w_pSel_int  = Signal(intbv(0)[param.multpfb_order-1:])      # MUX Command-Control Signal for MPFB -> Is the Fixed-Point complementary signal of the accumulated quantization error 
    w_xtend     = Signal(intbv(0)[2:])      # Pulse Extension Command-Control Signal for MPFB [ 00=0, 01=1, 10=2, 11=4 ]

    # Q Error compensation monitor sigals:
    w_frac_QErr_comp        = Signal(float(0.0))
    w_QErr_Compensation     = Signal(float(0))
    ACC_Qerr_comp_commanded = Signal(float(0))                  # Mathematical calculation on what the inyected charge would be for this cycle

    w_Qerr_mon1 = Signal(float(0))                              # Monitoring Signal
    w_Qerr_mon2 = Signal(float(0))                              # Monitoring Signal : This signal will show the INL curve when using MASH 1 as the ACC Q-Error is a ramp
    w_Qerr_mon3 = Signal(float(0))                              # Monitoring Signal


    # Top-Level assigns and logic  
    @always_comb
    def SDM_DivRatio():
        # Compute the total current of all the CP
        w_FLT_current.next = float(sum(w_CP_current))

        # Compute instantaneous integer divide ratio
        w_N.next = int(floor(param.Divide_N)) + w_MASH_out

        # Control signal for ENEABLE of MPFB system
        w_acc_en.next = w_MASH_en

    # Auxiliary inverted Reference CLK
    @always_comb
    def inverter_ref():
        w_ref_clk_n.next = not i_ref_clk

    # Used for potential realigment of the feed-forward compesation
    @always(w_div_clkp.posedge)
    def delayed_signals():
        w_MASH_out_dly.next = w_MASH_out

    @always_comb
    def Qerr_monitoring():

        # Compute the ideal ACC Q-Error compensation signal given w_xtend and w_pSel_int:
        if w_xtend == 0:
            pulse_factor = 1
        elif w_xtend == 1:
            pulse_factor = 2
        elif w_xtend == 2:
            pulse_factor = 4
        else:
            print("w_extend is out of range!")

        SEL_WIDTH = param.multpfb_order - 1

        ACC_Qerr_comp_commanded.next = pulse_factor * ( w_pSel_int / (1 << SEL_WIDTH) )

        # Recall: 'w_frac_QErr_comp' is the ACC Q-Error compensation signal previous to the quantization to M-1 bits
        # The signal 'w_fracQnoise_error' represents the difference between the ideal companded siganl (floating point) and the actual quatized commanded compensation signal
        w_Qerr_mon1.next = w_frac_QErr_comp - pulse_factor * ( w_pSel_int / (1 << SEL_WIDTH) )

        w_Qerr_mon3.next = w_frac_QErr_comp - w_QErr_Compensation



    # define instance	:	Phase Freq. Detector Array
    # brief				:	Non Ideal model of PFD.
    inst_PFD = [
        PFD_model(
            cfg             = cfg,
            noiseEN         = cfg.param.noise_on("PFD"),
            i_ref           = i_ref_clk,
            i_clk_feedback  = w_fb_clkp[i],
            o_up            = w_up[i],
            o_dwn           = w_dwn[i],
            ID              = i,
        )
        for i in range(param.multpfb_order)
    ]

    # define instance	:	Charge Pump Array
    # brief				:	Non Ideal model of CP.
    inst_CP = [
        CP_model(   
            cfg       = cfg, 
            noiseEn   = cfg.param.noise_on("CP"), 
            i_updt    = o_vco_clk_p, 
            i_up      = w_up[i], 
            i_dwn     = w_dwn[i],
            i_nomCurr = param.Icp_mismatch_weighted_vect[i],
            o_current = w_CP_current[i],
            ID        = i
        )
        for i in range(param.multpfb_order)
    ]

    # define instance	:	CP MPFB Current Monitor
    # brief				:	Measures the actual inyected compensation charge by the MPFB system to later be compared with varios other signals
    inst_curr_mnitor = curr_monitor(cfg                 = cfg,
                                    i_ref               = i_ref_clk,
                                    i_input_current     = w_FLT_current,
                                    i_xtend             = w_xtend,
                                    i_pSel_int          = w_pSel_int,
                                    o_Qerr_diff         = w_Qerr_mon2,
                                    o_Q_normalised      = w_QErr_Compensation)

    # define instance	:	Type-II Current Switched-Capacitor Loop Filter model (Exact Dynamics - No discrete time linear aproximation)
    # brief				:	Non Ideal model of Loop Filter.
    inst_swtchd_loop_Filter = loop_filter_model_swtchd_dynmic(  cfg               = cfg,
                                                                noiseEn           = cfg.param.noise_on("FLT"),
                                                                i_updt            = o_vco_clk_p,
                                                                i_switch          = w_ref_clk_n,
                                                                i_current_input   = w_FLT_current,
                                                                o_voltage_output  = w_vco_control)
                        
    # define instance	:	Voltage Controlled Oscillator
    # brief				:	Non Ideal model of VCO.                    
    inst_vco_ideal_model = vco_model   (cfg          = cfg,
                                        noiseEn      = cfg.param.noise_on("VCO"),
                                        i_Vctrl      = w_vco_control,
                                        o_lop        = o_vco_clk_p,
                                        o_lon        = o_vco_clk_n)
    
    # define instance	:	Integer Frequency Divider
    # brief				:	Non Ideal model of Divider.
    inst_vco_divider = lo_divider_ideal       (cfg         = cfg,
                                                noiseEn      = cfg.param.noise_on("DIV"),
                                                i_div        = w_N,
                                                i_LOP        = o_vco_clk_p,
                                                i_LON        = o_vco_clk_n,
                                                o_LOP_PD     = w_div_clkp,
                                                o_LON_PD     = w_div_clkn)

    inst_mash_modulatr = mash_modulator(cfg                 = cfg,
                                        i_clk               = w_div_clkp,
                                        i_rst               = False,            # Synchronous reset (active = False)
                                        i_ce                = i_MASH_en,        # Clock enable (1 => update on this clk)
                                        i_alpha             = w_alpha,          # Fractional input (Signal(intbv)[frac_width:])
                                        o_valid             = w_MASH_en,        # Signals when the MASH is working
                                        o_y                 = w_MASH_out)       # Integer output
    
    inst_DSM_error_accum = multpfb_accumulator_fxp( cfg             = cfg,
                                                i_clk           = w_div_clkp,
                                                i_ce            = w_acc_en,
                                                i_rst           = False,
                                                i_mash          = w_MASH_out,
                                                i_alpha         = w_alpha,
                                                o_sel_int       = w_pSel_int,
                                                o_xtend         = w_xtend,
                                                o_frac_Qnoise  = w_frac_QErr_comp)

    # DUT
    inst_multipath_clocks = multipath_feedback( cfg         = cfg,
                                                noiseEn     = cfg.param.noise_on("MPFB"),
                                                i_div       = w_div_clkp,
                                                i_xtend     = w_xtend,
                                                i_clk_vco   = o_vco_clk_p,
                                                i_pSel      = w_pSel_int,
                                                o_clk_FB    = w_fb_clkp)

    return instances()




# This auxiary block measures the charge inyected in the MPFB extra pulse and outputs the equivalent normalized output ACC Q-Error compensation signal that has been applied
# Usefull to compare if the comanded charge to be inyected is actually working and can serve to measure the non linearity error too.
@block
def curr_monitor(cfg, i_ref, i_input_current, i_xtend, i_pSel_int, o_Q_normalised, o_Qerr_diff):

    param = cfg.param

    w_charge_integration_C = Signal(float(0))
    w_current_now           = Signal(float(0))
    w_time_begin            = Signal(int(0))

    firstPulse_skiped =     Signal(bool(0))
    w_Qerr_diff_LSB_Scale = Signal(float(0))

    @always(i_ref.posedge)
    def reset_integrator():
        w_charge_integration_C.next = 0.
        firstPulse_skiped.next = False

    @always(i_input_current)
    def integration():
        if firstPulse_skiped:
            time_now = now()
            dt = time_now - w_time_begin
            dt_s = dt / param.TIME_UNIT

            w_charge_integration_C.next += dt_s * w_current_now

            w_current_now.next = i_input_current
            w_time_begin.next = time_now
        else:
            firstPulse_skiped.next = True

    @always(i_ref.negedge)
    def output():
        Qunity = param.Icp * param.VCO_period_expected
        o_Q_normalised.next = w_charge_integration_C / Qunity

    @always(i_ref.negedge)
    def differenceMonitor():
        # Compute the ideal ACC Q-Error compensation signal given w_xtend and w_pSel_int:
        if i_xtend == 0:
            pulse_factor = 1
        elif i_xtend == 1:
            pulse_factor = 2
        elif i_xtend == 2:
            pulse_factor = 4
        else:
            print("w_extend is out of range!")

        SEL_WIDTH = param.multpfb_order - 1

        Qerr_comp_commanded = pulse_factor * ( i_pSel_int / (1 << SEL_WIDTH) )

        Qunity = param.Icp * param.VCO_period_expected

        # LSB Scale INL = ( Measured output charge - Comanded Output charge ) / LSB_Scaling
        o_Qerr_diff.next =  ( (w_charge_integration_C / Qunity) - Qerr_comp_commanded ) / 2**-SEL_WIDTH

    return instances()




# local testbench
if __name__ == "__main__":

    from myhdl import traceSignals
    from config.parameters import parameters
    from config.config import config

    from models.ref_clk import ref_model
    
    from common.helpers.driver import driver
    from common.helpers.write_data_to_file_am import *
    from common.helpers.write_data_to_file_value import *

    cfg   = config(parameters())
    param = cfg.param

    SIMULATION_CYCLES   = 50_000             # Number of reference clock cycles that the simulation will run

    file_name = "mpfb_cppll"

    # Open the CSV file where the clock edges time-stamps will be saved
    vco_fid = open(file_name + ".csv",'w')

        
        
    @block
    def model_int_cp_pll_top_tb():

        w_clk    = Signal(bool(0))          # Reference OSC Signal
        w_vco_p  = Signal(bool(0))          # VCO Positive OSC Signal
        w_MASH_en = Signal(bool(0))

        @instance
        def stim():
            w_MASH_en.next = 0
            yield delay( int(2.5e-6 * param.TIME_UNIT) )     # wait 10 us
            print(' MASH Modulator ON')
            w_MASH_en.next = 1                              # assert enable


        
        # function : clkgen
        # brief    : Generate the reference clock for the PLL
        inst_clk =ref_model(cfg     = cfg,
                            noiseEn = cfg.param.noise_on("REF"),
                            o_clk   = w_clk)
        

        # function : entire CPPLL
        # brief    : Charhe Pump PLL TOP Level testbench
        inst_cppll_top =cppll_top(cfg             = cfg,
                                i_ref_clk       = w_clk,
                                o_vco_clk_p     = w_vco_p,
                                i_MASH_en       = w_MASH_en)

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

    # Avoid repeatedly generating vcd file
    if __name__ == '__main__':
        # replace existing vcd file
        if os.path.exists(file_name + ".vcd"):
            os.remove(file_name + ".vcd" )

    # Creating the testbench:
    tb = model_int_cp_pll_top_tb()

    traceSignals.timescale = '1as'
    traceSignals.name = file_name
    tb.config_sim(trace=True)

    t0 = time.time()

    tb.run_sim()

    elapsed = time.time() - t0
    print("Simulation time: %.3f seconds" % elapsed)

    # Closing the CSV registring file:
    vco_fid.flush()
    vco_fid.close()



