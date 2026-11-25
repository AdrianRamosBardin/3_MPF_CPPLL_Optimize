from myhdl import *
import numpy as np
import os
import time

try:
    from multipath_model_cppll.models.jitter_delay_drvr import jitter_delay_driver
except ImportError:
    from models.jitter_delay_drvr import jitter_delay_driver



    
@block
def lo_divider_ideal(cfg, i_div, noiseEn, i_LOP, i_LON, o_LOP_PD, o_LON_PD):

    """ LO divider model

    Python based LO divider model

    """

    param = cfg.param

    cnt_pd            = Signal(int(0))
    i_div_local       = Signal(int(param.Divide_N))
    i_div_local_delay = Signal(int(1))


    # DCO to PD


    # Counter state in Python variables (only this process uses it): [cnt_pd, i_div_local]
    # Same semantics as the former Signals: values read are those committed by the previous edge.
    st = [0, int(param.Divide_N)]

    @always(i_LOP.posedge, i_LOP.negedge)
    def dividerDCO2PDLogic():
        cnt, div = st

        if div == 1 or div == 0:
            o_LOP_PD.next = i_LOP
            o_LON_PD.next = not i_LOP
        else:
            if cnt == 0:
                st[1] = int(i_div)              # new ratio takes effect from the next edge

            st[0] = (cnt + 1) % (div*2)

            # Outputs only assigned when they change (an equal assignment is a no-op in myhdl,
            # but still costs a kernel update)
            if cnt >= div:
                if o_LOP_PD._val != 0:
                    o_LOP_PD.next = 0
                    o_LON_PD.next = 1
            else:
                if o_LOP_PD._val != 1:
                    o_LOP_PD.next = 1
                    o_LON_PD.next = 0



    return instances()


#-- behaviour code ---------------------------------------------------------------------------------
@block
def lo_divider_jitter(cfg, noiseEn, i_div, i_LOP, i_LON, o_LOP_PD, o_LON_PD):
    # Author: Adrian Ramos Bardin
    # Date: 22/01/2026

    param = cfg.param

    w_div_raw   = Signal(bool(0))   # Ideal divided clock
    w_div_jitt  = Signal(bool(0))

    div_cnt     = Signal(int(0))
    w_div       = Signal(int(param.Divide_N))

    @always(i_LOP.posedge)
    def divider_counter():
        if div_cnt == i_div - 1:
            div_cnt.next = 0
        else:
            div_cnt.next = div_cnt + 1
        
        if div_cnt == 0 or div_cnt == (i_div // 2):
                w_div_raw.next = not w_div_raw

    jitter_delay =  jitter_delay_driver(cfg             = cfg,
                                        w_in            = w_div_raw,
                                        o_out           = w_div_jitt,
                                        noiseEn         = noiseEn,
                                        rst_clear       = False,
                                        prop_delay_s    = param.DIV_PROP_DELAY,
                                        input_freq_Hz   = param.DIV_freq,
                                        noise_floor_dBc = param.dBcpHzf0_DIV,
                                        cross_freq_Hz   = param.DIV_fcross,
                                        noise_seed      = param.noise_seed_DIV)
    
    @always_comb
    def negated_out():
        o_LOP_PD.next = w_div_jitt
        o_LON_PD.next = not w_div_jitt

    return instances()


#===================================================================================================================================================================================

# local testbench
if __name__ == "__main__":

    from basic_model_sspll.config.parameters import parameters
    from basic_model_sspll.config.config import config

    
    from basic_model_sspll.common.helpers.driver import driver
    from basic_model_sspll.common.helpers.noise import noise
    from basic_model_sspll.common.helpers.write_data_to_file_am import *

    cfg   = config(parameters())
    param = cfg.param

    SIMULATION_CYCLES   = 10_000_000 # Number of reference clock cycles that the simulation will run
    # Ref CLK is 1GHz -> Tsim = 1ns * SIMULATION_CYCLES = 50 us -> FFT lowest freq ~ 0.1 MHz

    cfg.noiseSource_DIV = noise(param.noise_seed_DIV, pinkNrows=param.pinkNrows )

    # Open the CSV file where the clock edges time-stamps will be saved
    div_fid = open("vectors.csv",'w')

    @block
    def lo_divider_ideal_tb():

        w_clk    = Signal(bool(0))
        w_clk_p  = Signal(bool(0))
        w_LOP_PD = Signal(bool(0))
        w_LON_PD = Signal(bool(0))

        # I dont use the reference clock module for the testbech as I want onw without inherent jitter
        inst_clk = clock_gen(w_clk, period= int(1e9), phase_offset=int(0))  # Period is in attoseconds

        '''
        inst_lo_divider_ideal = lo_divider_ideal(i_div = 7,
                                            i_LOP = w_clk,
                                            i_LON = not w_clk,
                                            o_LOP_PD = w_LOP_PD,
                                            o_LON_PD = w_LON_PD
                                            )
        '''
        inst_lo_divider_ideal = lo_divider_fast (cfg = cfg,
                                                 noiseEn = True,
                                                 i_div = 10, # For correct phaise noise calculator N = 10 (Fout_div = 100 MHz) -> If Pnoise at another frequency wants to be tested change: REF_DIV_PERIOD in parameter file
                                                 i_LOP = w_clk,
                                                 i_LON = not w_clk,
                                                 o_LOP_PD = w_LOP_PD,
                                                 o_LON_PD = w_LON_PD
                                                 )

        # define instance	:	driver
        # brief				:	generate the stimuli for the DUT
        inst_driver = driver(i_clk = w_clk,
                             i_SIMULATION_CYCLES = SIMULATION_CYCLES
                             )

        # function : write data
        # brief    : write data to csv file
        write_data_to_file_am_inst  = write_data_to_file_am(i_lop_RF   = w_LOP_PD,
                                                               amp     = 0.0,
                                                               dco_fid = div_fid )

        return instances()



    # Avoid repeatedly generating vcd file
    if os.path.exists("lo_divider_ideal_tb.vcd"):
        os.remove("lo_divider_ideal_tb.vcd")

    tb = lo_divider_ideal_tb()

    traceSignals.timescale = '1as'
    traceSignals.name = "lo_divider_ideal_tb"
    tb.config_sim(trace=True)

    t0 = time.time()

    tb.run_sim()
    
    elapsed = time.time() - t0

    print("Simulation time: %.3f seconds" % elapsed)


    # Closing the CSV registring file:
    div_fid.flush()
    div_fid.close()