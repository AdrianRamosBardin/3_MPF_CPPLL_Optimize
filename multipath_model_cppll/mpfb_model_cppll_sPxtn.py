# Testbench of simple Integer Charge-Pump PLL

# Note: The code is being run from VS Code using the enviroment LowJitterPLL_env that runs Python 3.14.1
    # It also uses a IMEC branched version of the core package 'myhdl'

from myhdl import *
import os
import time
from math import floor
import random
import numpy as np

# Importing the models from their respective modules:
from models.vco_model import vco_model
from models.lo_divider import lo_divider_ideal
from models.CP_model_mpfb import CP_model
from models.PFD_model_mpfb import PFD_model
from models.sampled_loop_filter_model import loop_filter_model_swtchd_dynmic
from models.loop_filter_model import loop_filter_model_exact_dynamic

from models.multipath_selector import multipath_feedback_V2
from models.accumulator_mpfb import multpfb_accumulator_V4, multpfb_accumulator_V3, multpfb_accumulator_V4_fxp
from models.SD_modulator import mash_modulator

MASH_seq = []
frac_Qnoise_seq = []



#-- Behaviour code ---------------------------------------------------------------------------------
@block
def cppll_top(cfg, i_ref_clk, o_vco_clk_p, i_MASH_en):

    param         = cfg.param                           # Parameter object storing parameters for the simulation

    w_vco_control = Signal(float(0.0))                  # Control voltage for the VCO [V]

    # o_vco_clk_p     = Signal(bool(0))                 # Not use this signal, use the CPPLL port one
    o_vco_clk_n     = Signal(bool(0))                   # Inverted output VCO

    w_ref_clk_n     = Signal(bool(0))                   # Inverted output VCO

    w_div_clkp = Signal(bool(0)) 
    w_div_clkn = Signal(bool(0)) 

    w_up  = [Signal(bool(0)) for _ in range(param.multpfb_order)]
    w_dwn = [Signal(bool(0)) for _ in range(param.multpfb_order)]

    w_up_tst = Signal(bool(0))
    w_dwn_tst = Signal(bool(0))

    w_fb_clkp = [Signal(bool(0)) for _ in range(param.multpfb_order)]

    w_CP_current = [Signal(float(0)) for _ in range(param.multpfb_order)]
    w_FLT_current =  Signal(float(0))
    w_FLT_current_sw = Signal(float(0))

    w_vco_control_cont = Signal(float(0))


    w_pSel_int = [Signal(intbv(0)[2:]) for _ in range(param.multpfb_order-1)]


    w_accum_out = Signal(int(0))

    w_N = Signal(int(param.Divide_N))                   # Divider Ratio

    
    mash_max =  (1 << (param.mash_width - 1)) - 1
    mash_min = -(1 << (param.mash_width - 1))

    w_MASH_out = Signal(intbv(0, min=mash_min, max=mash_max + 1)) # This is signed integer    
    w_MASH_out_dly = Signal(intbv(0, min=mash_min, max=mash_max + 1)) # This is signed integer        
    w_MASH_float_out = Signal(float(0))

    w_alpha = Signal(intbv(param.frac_alpha)[param.frac_width:])  # This is not signed Fixed-Point

    w_MASH_en = Signal(bool(0))
    w_acc_en = Signal(bool(0))

    w_frac_Qnoise = Signal(float(0.0))
    w_frac_Qnoise_fxp = Signal(float(0.0))


    w_lut_sel =  Signal(int(1))



    Icp = []
    begin = 0
    for i in range(param.multpfb_order - 1):
        size = 2**i
        Icp.append((np.sum(param.Icp_unit_mismatch_vect[begin:begin+size])))
        begin += size

    Icp = Icp[::-1]
    Icp.append(param.Icp_unit_mismatch_vect[-1])

    print(Icp)


    w_fracQnoise_error = Signal(float(0))
    actualQnoise  = Signal(float(0))
    @always_comb
    def SDM_DivRatio():
        w_FLT_current.next = float(sum(w_CP_current)) - (350e-6)
        w_FLT_current_sw.next = float(sum(w_CP_current))

        SEL_WIDTH = param.multpfb_order - 1

        sum_tmp = 0
        for i in range(param.multpfb_order - 1):
            #print(w_pSel_int[i])
            if w_pSel_int[i] ==  3:
                multiplier = 4
            else:
                multiplier = w_pSel_int[i]

            val = multiplier * ( 2**-(i+1) )
            sum_tmp += val
        
        actualQnoise.next = sum_tmp
        w_fracQnoise_error.next = w_frac_Qnoise - sum_tmp

        w_N.next = int(floor(param.Divide_N)) + w_MASH_out

        

        w_acc_en.next = w_MASH_en

        w_MASH_float_out.next = float(w_MASH_out)

    @always_comb
    def inverter_ref():
        w_ref_clk_n.next = not i_ref_clk

    #prev = Signal(float(0))
    #rng_mash = random.Random(12345)
    @always(w_div_clkp.posedge)
    def saveSeq():
        if w_MASH_en:
            MASH_seq.append(float(w_MASH_out))
            frac_Qnoise_seq.append(float(w_frac_Qnoise))

        w_MASH_out_dly.next = w_MASH_out

        #w_lut_sel.next = random.randint(0, 1)



    # define instance	:	Phase Freq. Detector
    # brief				:	Non Ideal model of PFD.

    inst_PFD = [
        PFD_model(
            cfg             = cfg,
            noiseEN         = cfg.param.noise_on("PFD"),
            ID              = i,
            i_ref           = i_ref_clk,
            i_clk_feedback  = w_fb_clkp[i],
            o_up            = w_up[i],
            o_dwn           = w_dwn[i]
        )
        for i in range(param.multpfb_order)
    ]

    inst_CP = [
        CP_model(   
            cfg       = cfg, 
            noiseEn   = cfg.param.noise_on("CP"),
            ID        = i,
            i_updt    = o_vco_clk_p, 
            i_up      = w_up[i], 
            i_dwn     = w_dwn[i],
            i_nomCurr = Icp[i],
            o_current = w_CP_current[i]
        )
        for i in range(param.multpfb_order)
    ]


    w_Qmonitor = Signal(float(0))
    inst_current_monitor = curr_monitor(cfg                 = cfg,
                                        i_ref               = i_ref_clk,
                                        i_input_current     = w_FLT_current_sw,
                                        o_Q_normalised      = w_Qmonitor)
    
    # define instance	:	Type-II Current Loop Filter model (Exact Dynamics - No discrete time linear aproximation)
    # brief				:	Non Ideal model of Loop Filter.    
    inst_Aloop_Filter_exact_swc = loop_filter_model_swtchd_dynmic(cfg               = cfg,
                                                                  noiseEn           = cfg.param.noise_on("FLT"),
                                                                  i_updt            = o_vco_clk_p,
                                                                  i_switch          = w_ref_clk_n,
                                                                  i_current_input   = w_FLT_current_sw,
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
    inst_vco_divider = lo_divider_ideal       (cfg           = cfg,
                                                noiseEn      = cfg.param.noise_on("DIV"),
                                                i_div        = w_N,
                                                i_LOP        = o_vco_clk_p,
                                                i_LON        = o_vco_clk_n,
                                                o_LOP_PD     = w_div_clkp,
                                                o_LON_PD     = w_div_clkn)
    
    inst_mash_modulatr = mash_modulator(cfg                 = cfg,
                                        i_clk               = w_div_clkp,
                                        i_rst               = False,                                    # synchronous reset (active=??)
                                        i_ce                = i_MASH_en,                                     # clock enable (1 => update on this clk)
                                        i_alpha             = w_alpha,                              # fractional input (Signal(intbv)[frac_width:])
                                        o_valid             = w_MASH_en,
                                        o_y                 = w_MASH_out)                               # output: integer in [0 .. order]

    
    accumulator_inst = multpfb_accumulator_V4_fxp(  cfg             = cfg,
                                                i_clk           = w_div_clkp,
                                                i_ce            = w_acc_en,
                                                i_rst           = False,
                                                i_mash          = w_MASH_out,
                                                i_alpha         = w_alpha,
                                                i_lut_sel       = w_lut_sel,
                                                o_sel_int       = w_pSel_int,
                                                o_frac_Qnoise   = w_frac_Qnoise)
    

    # DUT
    inst_mpfb = multipath_feedback_V2(
        cfg         = cfg,
        noiseEn     = cfg.param.noise_on("MPFB"),
        i_div       = w_div_clkp,
        i_clk_vco   = o_vco_clk_p,
        i_pSel      = w_pSel_int,
        o_clk_FB    = w_fb_clkp
    )

    return instances()


@block
def curr_monitor(cfg, i_ref, i_input_current, o_Q_normalised):
    param = cfg.param                   # (was the module-level `param` of the old __main__ block)
    w_charge_integration_C = Signal(float(0))
    w_current_now           = Signal(float(0))
    w_time_begin            = Signal(int(0))

    @always(i_ref.posedge)
    def reset_integrator():
        w_charge_integration_C.next = 0.0

    @always(i_input_current)
    def integration():
        if i_input_current != param.Icp:
            time_now = now()
            dt = time_now - w_time_begin
            dt_s = dt / param.TIME_UNIT

            w_charge_integration_C.next += dt_s * w_current_now

            w_current_now.next = i_input_current
            w_time_begin.next = time_now

    @always(i_ref.negedge)
    def output():
        Qunity = param.Icp * param.VCO_period_expected
        o_Q_normalised.next = w_charge_integration_C / Qunity

    return instances()

# local testbench
if __name__ == "__main__":
    import argparse
    from common.helpers.run_top import run_top

    # ---- Run settings (defaults; each can also be changed on the command line, see --help) ----
    SIMULATION_CYCLES = 100_000         # Number of reference clock cycles that the simulation will run
    NOISE_ON          = True            # All noise sources on (per-block switches: noiseEn_<BLOCK> in parameters.py)
    TRACE_VCD         = False           # Also write a .vcd waveform file (much slower, large file)
    NOISE_SEED        = 0               # Master noise seed: change it for another noise realisation
    OVERRIDES         = {}              # Parameter overrides, e.g. {"multpfb_order": 6, "SDM_order": 2}
    file_name         = "mpfb_cppll"    # Output: <file_name>.csv (VCO edge timestamps) + <file_name>.json (run info)

    ap = argparse.ArgumentParser(description="MPF-CPPLL simulation (smart pulse extension)")
    ap.add_argument("--cycles", type=int, default=SIMULATION_CYCLES, help="reference clock cycles")
    ap.add_argument("--noise", action=argparse.BooleanOptionalAction, default=NOISE_ON, help="all noise sources on/off")
    ap.add_argument("--trace", action=argparse.BooleanOptionalAction, default=TRACE_VCD, help="write a .vcd file")
    ap.add_argument("--seed", type=int, default=NOISE_SEED, help="master noise seed")
    ap.add_argument("--set", nargs="*", default=[], metavar="KEY=VAL", help="parameter overrides (python literals)")
    ap.add_argument("--name", default=file_name, help="output file name (without extension)")
    args = ap.parse_args()

    overrides = dict(OVERRIDES)
    for kv in args.set:
        k, v = kv.split("=", 1)
        try:
            overrides[k] = eval(v, {}, {})
        except Exception:
            overrides[k] = v                                # plain string
    overrides.setdefault("noiseEn_ALL", args.noise)
    overrides.setdefault("noise_seed_master", args.seed)

    run_top(cppll_top, overrides=overrides, cycles=args.cycles, file_name=args.name, trace=args.trace)

    if MASH_seq:
        print(len(MASH_seq))
        print(f'MASH AVG: {sum(MASH_seq)/len(MASH_seq)}')
        print(f'Qn AVG: {sum(frac_Qnoise_seq)/len(frac_Qnoise_seq)}')
