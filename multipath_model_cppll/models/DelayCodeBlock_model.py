from myhdl import *
import math
import numpy as np
try:                                    # only needed by the local testbenches
    import matplotlib.pyplot as plt
except ImportError:
    plt = None
from scipy import signal

@block
def mash_modulator(i_clk,
                   i_rst,          # synchronous reset (active=1)
                   i_ce,           # clock enable (1 => update on this clk)
                   i_alpha,        # fractional input (Signal(intbv)[frac_width:])
                   o_y,            # output: integer in [0 .. order]
                   order=3,        # MASH order (e.g., 1, 2, 3 for 1-1, 1-1-1, ...)
                   frac_width=20,  # bits of fractional input
                   dither_enable=False,
                   dither_width=3, # number of LSBs of dither to add
                   dither_seed=0xACE1):
    """
    Parameterizable MASH (Multi-Stage Noise Shaping) delta-sigma modulator.

    Behavior:
      - Cascades 'order' first-order accumulators (N-bit) with 1-bit quantizers.
      - Stage k input is the previous stage RESIDUE (lower N bits), stage 1 input is i_alpha.
      - Outputs summed carries with increasing delays:
            y[n] = c1[n] + c2[n-1] + c3[n-2] + ... + c_order[n-(order-1)] {This is wrong!}
        where c_k ∈ {0,1} is the carry of stage k.

    Ports:
      - i_alpha: unsigned fractional input, intbv [frac_width:]
      - o_y: unsigned intbv large enough to represent [0..order]

    Notes:
      - i_rst is synchronous; when 1, all state is cleared.
      - i_ce gates updates; when 0, state holds.

    Typical use in Fractional-N PLL:
      - Instantaneous divide value = Nint + o_y
      - Ensure your MMD can handle increments in [0..order].

    Limitations:
      - Uses wrap-around arithmetic (mod 2^N), per classical MASH theory.
      - If dither is enabled, small LSB dither is injected at stage 1.

    """
    # --------- Sanity checks (host-side) ---------
    if order < 1:
        raise ValueError("order must be >= 1")
    if frac_width < 1:
        raise ValueError("frac_width must be >= 1")
    # Ensure o_y can represent [0..order]
    try:
        if int(o_y.max) < (order + 1):
            raise ValueError("o_y width/range too small: must represent [0..%d]" % order)
    except Exception:
        # If o_y has no max (rare), we skip the check.
        pass

    # --------- Internal constants ---------
    TWO_N = 1 << frac_width # ( = 2**frac_width)
    RES_MASK = TWO_N - 1



    carries_shifted = [Signal(intbv(0)) for _ in range(order-1)] # The sizes of these two signals can be shrinked
    carries_mid = [Signal(intbv(0)) for _ in range(order)]

    # --------- Stage state: accumulators (residues) and carries ---------
    # accum[k]: residue (lower N bits) for stage k (0-based index)
    accum = [Signal(intbv(0, min=0, max=TWO_N)) for _ in range(order)]
    # Carries computed each cycle
    carries_now = [Signal(bool(0)) for _ in range(order)]
    


    # --------- Carry delay pipelines (for y = sum c_k delayed by k-1) ---------
    # For stage s (0-based), need delay of s samples => pipeline length s
    carry_pipes = []
    for s in range(order):
        pipe_len = s           # stage 0 => len 0; stage 1 => len 1; ...
        pipe = [Signal(bool(0)) for _ in range(pipe_len)]
        carry_pipes.append(pipe)

    # --------- Optional LFSR for dither (16-bit) ---------
    # Simple taps for maximal-length LFSR: x^16 + x^14 + x^13 + x^11 + 1 (0xB400)
    lfsr = Signal(intbv(dither_seed & 0xFFFF)[16:])

    @always(i_clk.posedge)
    def prng_proc():
        if i_rst:
            lfsr.next = dither_seed & 0xFFFF
        elif i_ce and dither_enable:
            s = int(lfsr)
            # Compute feedback bit (xor taps) and shift
            fb = ((s >> 15) ^ (s >> 13) ^ (s >> 12) ^ (s >> 10)) & 1
            s = ((s << 1) & 0xFFFF) | fb
            lfsr.next = s
        # If CE low or dither disabled, hold state

    def _dither_value():
        """Return a small dither integer to be added at stage 1 (LSBs)."""
        if not dither_enable or dither_width == 0:
            return 0
        mask = (1 << min(dither_width, frac_width)) - 1 # 2**min(dither_width, frac_width) -1
        #print(int(lfsr))
        return int(lfsr & mask)
    
    # Sensitivity list for event-driven block: I flatten the Signal arrays
    sens = tuple(carries_now) + tuple(carries_mid) + tuple(carries_shifted)
    @always(*sens)
    def signals_assign():
        for k in range(order): # Esto es lo que esta dando por culo, carries_mid[k+1] siempre es 0
            if k == order-1:
                carries_mid[k].next = carries_now[k] # Esto funciona cnd carries_mid es una variable
            else:
                carries_mid[k].next = int(carries_now[k]) + int(carries_mid[k+1]) - int(carries_shifted[k])

    @always(i_clk.posedge)
    def core_proc():
        if i_rst:
            # Clear all state
            for k in range(order):
                accum[k].next = 0
                carries_now[k].next = 0
                # Clear delay pipes
                for d in range(len(carry_pipes[k])):
                    carry_pipes[k][d].next = 0
            o_y.next = 0
        elif i_ce:
            # --------- Compute carries/residues stage by stage (using integers locally) ---------
            rin = int(i_alpha) + _dither_value()   # stage-1 input
            rin &= RES_MASK                        # keep within N bits

            # temp storages for new residues and carries (ints/bools)
            new_res = [0] * order
            new_car = [0] * order

            #carries_mid = [0] * order


            for k in range(order):
                s = int(accum[k]) + rin
                if s >= TWO_N:
                    new_car[k] = 1
                    s = s - TWO_N   # wrap (mod 2^N)
                else:
                    new_car[k] = 0
                new_res[k] = s
                rin = s  # residue becomes input to next stage

            # Update registers
            for k in range(order):
                accum[k].next = new_res[k]
                carries_now[k].next = bool(new_car[k])

            for k in range(order-1):
                carries_shifted[k].next = int(carries_mid[k+1])

            o_y.next = int(carries_mid[0])
        # else: CE low -> hold all state

    return instances()

#-- behaviour code ---------------------------------------------------------------------------------
@block
def DelayCode_blck(cfg,
                   i_clk,
                   i_ce,            # Clock enable (1 => update on this clk)
                   i_N,             # Full floating point N: Ex -> N = 150.34
                   o_DTC_code):            

    DS_out      = Signal(int(0))        # Bounded between 0 or 1
    diff_out    = Signal(float(0.0))    # Should Average 0
    acc         = Signal(float(0.0))    # Should be a bounded ramp between 0 and 1

    accum_en    = Signal(bool(False))
    w_alpha     = Signal(int(0))

    w_fracPart  = Signal(float(0.0))
    w_Nint      = Signal(int(0))

    #w_alpha = int((cfg.param.Divide_N - int(cfg.param.Divide_N)) * (1 << cfg.param.frac_width))        # Pass it to fixed-point bit vector

    inst_DS_mod = mash_modulator(i_clk              = i_clk,
                                i_rst               = False,                                    # synchronous reset (active=??)
                                i_ce                = i_ce,                                     # clock enable (1 => update on this clk)
                                i_alpha             = w_alpha,                              # fractional input (Signal(intbv)[frac_width:])
                                o_y                 = DS_out,                               # output: integer in [0 .. order]
                                order               = 1,                                         # MASH order (e.g., 1, 2, 3 for 1-1, 1-1-1, ...)
                                frac_width          = 20,                                        # bits of fractional input
                                dither_enable       = False,
                                dither_width        = 10,                                         # number of LSBs of dither to add
                                dither_seed         = 0x0000)
    
    @always_comb
    def CombLogic():

        diff_out.next = DS_out - w_fracPart

        # I put Tvco calculation here in case in the future N is as signal that can change with time and not a parameter
        Tvco = (cfg.param.REF_CLK_PERIOD / cfg.param.TIME_UNIT)/cfg.param.Divide_N      # [s]

        delayTime =  acc * (Tvco/cfg.param.T_LSB_DTC)

        o_DTC_code.next = int( acc * (Tvco/cfg.param.T_LSB_DTC) )       # Where T_LSB_DTC [s]

    @always(i_clk.posedge)
    def SeqLogic():
        
        # Update local divide ratio in case it changed:
        w_Nint = int(i_N)
        w_fracPart.next = i_N - w_Nint
        w_alpha.next = int(w_fracPart * (1 << cfg.param.frac_width))

        # The MASH takes a few clk cycles to start
        # We wait for its output to go 'high' (MASH Started) to start the integrator.
        if not accum_en:
            if DS_out and i_ce: 
                accum_en.next = True
                acc.next = acc + diff_out  
        else:
            if i_ce:
                acc.next = acc + diff_out
        
        

    return instances()



