from myhdl import *
from math import modf
import numpy as np

# Run from CMD (top dir) python -m multipath_model_cppll.models.accumulator_mpfb

try:
    from multipath_model_cppll.common.helpers.noise import noise
    from multipath_model_cppll.models.jitter_delay_drvr import jitter_delay_driver
    from multipath_model_cppll.models.lo_divider import lo_divider_jitter, lo_divider_ideal
    from multipath_model_cppll.models.vco_model import vco_model
    from multipath_model_cppll.models.multipath_selector import multipath_feedback
    from multipath_model_cppll.models.SD_modulator import mash_modulator
except ImportError:
    from common.helpers.noise import noise
    from models.jitter_delay_drvr import jitter_delay_driver
    from models.lo_divider import lo_divider_jitter, lo_divider_ideal
    from models.vco_model import vco_model
    from models.multipath_selector import multipath_feedback
    from models.SD_modulator import mash_modulator
    

# In the file one can find different implementations  of the same basic block, each for different use cases and tests


# This is the most basic implementaiton: No Requantization and works for only for the standard implementation + normal pulse extension 
@block
def multpfb_accumulator(cfg, i_clk, i_ce, i_rst, i_mash, i_alpha, o_sel_int, o_xtend, o_frac_Qnoise):

    param = cfg.param

    w_acc = Signal(float(0))            # Q-Error Accumulator Feedback
    w_acc_out = Signal(float(0))        # Q-Error Accumulator output
    w_error = Signal(float(0))          # MASH Modulator Error
    w_alpha_float = Signal(float(0))    # Floating-Point Version of the fractional part of the divide ratio


    # Cast Fixed-Point signal to Floating-Point:
    @always_comb
    def fxp2ftp():  
        w_alpha_float.next = i_alpha / (1 << param.frac_width)


    # Compute the difference between MASH output and the floating point value
    @always_comb
    def errorLogic():
            w_error.next = w_alpha_float - i_mash


    # Sumation of the accumulator (ACC) block 
    @always_comb
    def accumLogic():
            w_acc.next = w_acc_out + w_error


    # Save the ACC register (With RST)
    @always(i_clk.posedge)
    def accum_proc():
        if i_rst:
            w_acc_out.next = 0.0
        elif i_ce:
                w_acc_out.next = float(w_acc)


    # Main Seleecion Logic:
    #    In this sequential block the control signals for the FB-CLK selection are generated
    #    The input is the accumulator ouput : w_acc_out
    #    The outputs are o_sel_int and o_xtend
    #        o_sel_int  : Its essentialy the fixed point of the accumulator output
    #        o_xtend    : Its used for extending the range of the IDAC -> It serves as a x0 | x1 | x2 | x4
    @always(i_clk.posedge)
    def outputConversion():
        SEL_WIDTH = param.multpfb_order - 1

        # We are calculating the ACC Q-Error, so how much does the FB edge differs from the integer N case (Normalized by /Tvco)

        # Positive w_acc_out = Edge is delayed | Negative w_acc_out = Edge comes earlier than ideally
        # ACC Q-Error can be  therefore adding more charge, but the system can only add charge and not subtract that execess
        # We add an offset to make the fracQnoise > 0

        if param.SDM_order == 1:
            # For MASH 1 ACC Q-Noise [-1, 0] + 1 = [0, 1]
            Qnoise_offset = 0
        elif param.SDM_order == 2:
            # For MASH 1 ACC Q-Noise [-1, +1] + 1 = [0, 2]
            Qnoise_offset = 1
        else:
            # For MASH 1 ACC Q-Noise [-2, +2] + 1 = [0, 4]
            Qnoise_offset =  2

        # We have to inyect the negative of the ACC Q-Noise to cancell it thats why subtract
        fracQnoise = Qnoise_offset + float(w_acc_out)

        # Save and show the expected fracQnoise
        o_frac_Qnoise.next = float(fracQnoise)
        
        if i_ce and not i_rst:
            if fracQnoise <= 1.0:
                o_xtend.next = 0

                if fracQnoise < 0: # This case should not happen under correct opperation!
                    fracQnoise = 0
                    print(" Warning: fracQ_noise is negative!")
                
                if fracQnoise == 1: # Edge case when fracQnoise == 1
                    # This value is asymptotic and should technically not be reachable in fixed point...
                    tmp = ( (fracQnoise) * (1 << SEL_WIDTH) ) - 1       # This is the max representable value
                else:               # General case
                    tmp = (fracQnoise) * (1 << SEL_WIDTH)

                o_sel_int.next = int(tmp)

            elif fracQnoise < 2.0:
                o_xtend.next = 1
                tmp = (fracQnoise) * (1 << SEL_WIDTH)

                # As we expand the pulse by x2, we divide o_sel_int by half by doing a 1-bit shift
                o_sel_int.next  = (int(tmp)) >> 1

            else:

                if fracQnoise > 4:      # Overflow saturation
                    print(' "Warning: fracQ_noise is out of range!"')
                    fracQnoise = 4

                o_xtend.next = 2
                
                # As we expand the pulse by x4, we divide o_sel_int by 4 by doing a 2-bit shift
                o_sel_int.next  = (int(fracQnoise * (1 << SEL_WIDTH))) >> 2
                
        else:
            # Disable MPFB for Referance Test:
            o_sel_int.next = int(0)
            o_xtend.next = bool(0)

    return instances()

# This is the most basic implementaiton (as the above) but now in synthesizable fixed-point version:
from myhdl import block, always_comb, always, Signal, intbv


@block
def multpfb_accumulator_fxp(cfg, i_clk, i_ce, i_rst, i_mash, i_alpha, o_sel_int, o_xtend, o_frac_Qnoise):
    """
    Fixed-point implementation of multpfb_accumulator.

    Fixed-point convention
    ----------------------
    i_alpha:
        Unsigned pure fractional value with FRAC_WIDTH fractional bits.

        alpha = i_alpha / 2**FRAC_WIDTH

    w_acc_q:
        Signed accumulator with FRAC_WIDTH fractional bits.

        accumulator_float = w_acc_q / 2**FRAC_WIDTH

    w_error_q:
        Signed error with FRAC_WIDTH fractional bits.

        error = alpha - i_mash

    w_frac_qnoise_q:
        Signed Q-noise command with FRAC_WIDTH fractional bits.

        fracQnoise = Qnoise_offset + accumulator

    Notes
    -----
    o_frac_Qnoise is a floating-point monitoring output and is not
    synthesizable in normal Verilog/VHDL conversion. The rest of the
    implementation uses integer fixed-point arithmetic.
    """

    param = cfg.param

    FRAC_WIDTH = int(param.frac_width)
    SEL_WIDTH = int(param.multpfb_order - 1)

    assert FRAC_WIDTH > 0
    assert SEL_WIDTH > 0
    assert param.SDM_order >= 1

    SCALE = 1 << FRAC_WIDTH
    SEL_SCALE = 1 << SEL_WIDTH
    SEL_MAX = SEL_SCALE - 1

    # ------------------------------------------------------------------
    # Fixed-point Q-noise offset
    #
    # Current floating-point implementation:
    #
    # SDM order 1: offset = 0
    # SDM order 2: offset = 1
    # SDM order 3+: offset = 2
    # ------------------------------------------------------------------

    if param.SDM_order == 1:
        QNOISE_OFFSET_Q = 0
    elif param.SDM_order == 2:
        QNOISE_OFFSET_Q = SCALE
    elif param.SDM_order == 3:
        QNOISE_OFFSET_Q = 2 * SCALE
    else:
        print (" ERROR: ACC_MPFB block is not designed for higher than MASH 111 orders")

    # Maximum supported normalized Q-noise command is 4.
    MAX_FRAC_QNOISE_Q = 4 * SCALE

    # ------------------------------------------------------------------
    # Error range
    #
    # i_mash belongs to [-3, 3].
    # i_alpha belongs to [0, SCALE - 1].
    #
    # error_q = i_alpha - i_mash * SCALE
    #
    # Minimum:
    #     i_alpha = 0, i_mash = 3
    #     error_q = -3*SCALE
    #
    # Maximum:
    #     i_alpha = SCALE-1, i_mash = -3
    #     error_q = 4*SCALE - 1
    # ------------------------------------------------------------------

    ERROR_MIN = -3 * SCALE
    ERROR_MAX = 4 * SCALE - 1

    w_error_q = Signal( intbv(0, min=ERROR_MIN, max=ERROR_MAX + 1) )

    # ------------------------------------------------------------------
    # Accumulator range
    #
    # For valid operation, the expected accumulator ranges are:
    #
    # SDM order 1: [-1, 0]
    # SDM order 2: [-1, 1]
    # SDM order 3: [-2, 2]
    #
    # All values above are normalized values. Four signed integer bits,
    # including sign, provide the normalized range [-8, 8).
    #
    # This is sufficient for the expected valid MASH trajectories and
    # gives margin for transient excursions.
    #
    # It cannot protect against an arbitrary unbounded i_mash sequence.
    # No finite-width accumulator can exactly reproduce an unbounded floating-point accumulator.
    # ------------------------------------------------------------------

    ACC_INTEGER_BITS = 4                            # Technically can be lower to 3 if needed
    ACC_WIDTH = FRAC_WIDTH + ACC_INTEGER_BITS

    ACC_MIN = -(1 << (ACC_WIDTH - 1))
    ACC_MAX = 1 << (ACC_WIDTH - 1)

    w_acc_q = Signal( intbv(0, min=ACC_MIN, max=ACC_MAX) )

    # Next accumulator value. This preserves the same explicit
    # combinational-plus-register organization as the floating model.
    w_acc_next_q = Signal( intbv(0, min=ACC_MIN, max=ACC_MAX) )

    # ------------------------------------------------------------------
    # Fractional Q-noise range
    #
    # w_frac_qnoise_q is the raw, unclamped value:
    #
    #     offset + accumulator
    #
    # With accumulator range [-8, 8) and maximum offset 2, the resulting
    # range is approximately [-8, 10). Use one additional integer bit.
    # ------------------------------------------------------------------

    QNOISE_WIDTH = ACC_WIDTH + 1

    QNOISE_MIN = -(1 << (QNOISE_WIDTH - 1))
    QNOISE_MAX = 1 << (QNOISE_WIDTH - 1)

    w_frac_qnoise_q = Signal( intbv(0, min=QNOISE_MIN, max=QNOISE_MAX) )

    # Combinational fixed-point arithmetic

    @always_comb
    def fixedPointError():
        w_error_q.next = int(i_alpha) - ( int(i_mash) * SCALE )

    @always_comb
    def fixedPointLogic():
        # Floating-point equivalent:
        # w_error = w_alpha_float - i_mash
        
        # Since both terms are represented with FRAC_WIDTH fractional bits:
        # w_error_q = i_alpha - i_mash * SCALE

        # Floating-point equivalent:
        # w_acc = w_acc_out + w_error

        w_acc_next_q.next = int(w_acc_q) + int(w_error_q)

        # Floating-point equivalent:
        # fracQnoise = Qnoise_offset + w_acc_out

        w_frac_qnoise_q.next = QNOISE_OFFSET_Q + int(w_acc_q)

    # ------------------------------------------------------------------
    # Accumulator register
    #
    # This exactly follows the floating-point enable behavior:
    #
    # if reset:
    #     accumulator = 0
    # elif clock-enable:
    #     accumulator = accumulator + error
    # else:
    #     hold accumulator
    # ------------------------------------------------------------------

    @always(i_clk.posedge)
    def accumulatorRegister():
        if i_rst:
            w_acc_q.next = 0

        elif i_ce:
            w_acc_q.next = w_acc_next_q

    # ------------------------------------------------------------------
    # Output conversion
    #
    # This is a separate clocked process intentionally. Both this process
    # and accumulatorRegister read the old value of w_acc_q at each edge.
    #
    # Therefore, the fixed-point block preserves the same one-cycle
    # accumulator-to-output timing as the floating-point block.
    # ------------------------------------------------------------------

    @always(i_clk.posedge)
    def outputConversion():
        frac_q = int(w_frac_qnoise_q)

        # --------------------------------------------------------------
        # Auxiliary floating-point monitor
        #
        # This reproduces the raw, unclamped floating-point monitor:
        #
        # o_frac_Qnoise = Qnoise_offset + accumulator
        #
        # IMPORTANT:
        # This assignment is simulation-only.
        # A floating-point Signal is not convertible into synthesizable Verilog or VHDL.
        # --------------------------------------------------------------

        o_frac_Qnoise.next = ( float(frac_q) / float(SCALE) )

        if i_ce and not i_rst:

            if frac_q <= SCALE:     # Range: fracQnoise <= 1
                o_xtend.next = 0

                # Negative command saturation.
                if frac_q < 0:
                    applied_frac_q = 0
                    print(" Warning: fracQ_noise is negative!")
                else:
                    applied_frac_q = frac_q

                # Floating-point behavior:
                #
                # if fracQnoise == 1:
                #     tmp = fracQnoise * 2**SEL_WIDTH - 1
                # else:
                #     tmp = fracQnoise * 2**SEL_WIDTH

                if applied_frac_q == SCALE:
                    o_sel_int.next = SEL_MAX

                else:
                    o_sel_int.next = ( applied_frac_q << SEL_WIDTH ) >> FRAC_WIDTH

            elif frac_q < (2 * SCALE):      # Range: 1 < fracQnoise < 2
                o_xtend.next = 1

                # Floating-point equivalent:
                # tmp = fracQnoise * 2**SEL_WIDTH
                # o_sel_int = int(tmp) >> 1
                #
                # frac_q is positive here, so the right shift implements the same floor/truncation behavior

                o_sel_int.next = ( frac_q << SEL_WIDTH ) >> (FRAC_WIDTH + 1)

            else:       # Range: fracQnoise >= 2
                o_xtend.next = 2

                if frac_q >= MAX_FRAC_QNOISE_Q:
                    applied_frac_q = MAX_FRAC_QNOISE_Q
                    o_sel_int.next = SEL_MAX

                    if frac_q > MAX_FRAC_QNOISE_Q:
                        print(" Warning: fracQ_noise is out of range!")

                else:
                    applied_frac_q = frac_q

                    # Floating-point equivalent: o_sel_int = int( fracQnoise * 2**SEL_WIDTH ) >> 2
                    o_sel_int.next = ( applied_frac_q << SEL_WIDTH ) >> (FRAC_WIDTH + 2)

        else:
            # Disable MPFB during reset and reference testing.
            o_sel_int.next = 0
            o_xtend.next = 0

    return instances()




def Qval_from_sel_xten(param, w_pSel_int, w_xtend):

    if param.SDM_order == 1:
        # For MASH 1 ACC Q-Noise [-1, 0] + 1 = [0, 1]
        Qnoise_offset = 1
    elif param.SDM_order == 2:
        # For MASH 1 ACC Q-Noise [-1, +1] + 1 = [0, 2]
        Qnoise_offset = 1 + (2**-4)                     # IDK why i need a bit more, the MASH11 seems to have a small higher range than expected :/
    else:
        # For MASH 1 ACC Q-Noise [-2, +2] + 1 = [0, 4]
        Qnoise_offset = 2
            
    if w_xtend == 0:
        pulse_factor = 1
    elif w_xtend == 1:
        pulse_factor = 2
    elif w_xtend == 2:
        pulse_factor = 4
    else:
        print("w_extend is out of range!")

    SEL_WIDTH = param.multpfb_order - 1

    return -float( ( pulse_factor * ( w_pSel_int / (1 << SEL_WIDTH) ) ) - Qnoise_offset)




# CURRENTLY NON WORKING -> NEEDS TO BE WRITTEN (ideally directly in Fixed Point)
# This is the most basic implementaiton (as the above) but now with MASH requantiazation of the ACC Q-Error: 
@block
def multpfb_accumulator_requantizer(cfg, i_clk, i_ce, i_rst, i_mash, i_alpha, o_sel_int, o_xtend, o_frac_Qnoise):

    param = cfg.param

    SEL_WIDTH = param.multpfb_order - 1
    SEL_MAX   = (1 << SEL_WIDTH) - 1

    # Main accumulator
    w_acc          = Signal(float(0))
    w_acc_out      = Signal(float(0))
    w_error        = Signal(float(0))
    w_alpha_float  = Signal(float(0))

    # Requantizer
    w_quantized_output = Signal(float(0))
    w_residual         = Signal(float(0))
    w_residual_next    = Signal(float(0))

    # Internal output registers
    w_sel_int = Signal(intbv(0)[SEL_WIDTH:])
    w_xtend   = Signal(intbv(0)[2:])

    # ---------------------------------------------------------
    # Output cast
    # ---------------------------------------------------------

    @always_comb
    def cast_output():
        o_sel_int.next = w_sel_int
        o_xtend.next   = w_xtend

    # ---------------------------------------------------------
    # Fixed point -> float
    # ---------------------------------------------------------

    @always_comb
    def fxp2ftp():
        w_alpha_float.next = (
            float(i_alpha) /
            float(1 << param.frac_width)
        )

    # ---------------------------------------------------------
    # MASH quantization error
    # ---------------------------------------------------------

    @always_comb
    def errorLogic():
        w_error.next = float(i_mash) - w_alpha_float

    # ---------------------------------------------------------
    # Main ACC
    # ---------------------------------------------------------

    @always_comb
    def accumLogic():
        w_acc.next = w_acc_out + w_error

    # ---------------------------------------------------------
    # Reconstruct quantized output
    # ---------------------------------------------------------

    @always_comb
    def quantizedOutputLogic():
        w_quantized_output.next = Qval_from_sel_xten(
            param,
            int(w_sel_int),
            int(w_xtend)
        )

    # ---------------------------------------------------------
    # First-order error feedback
    #
    # residual[n] = input[n] - quantized[n]
    # ---------------------------------------------------------

    @always_comb
    def residualLogic():
        w_residual_next.next = (
            w_acc_out -
            w_quantized_output
        )

    # ---------------------------------------------------------
    # Registers
    # ---------------------------------------------------------

    @always(i_clk.posedge)
    def registers():

        if i_rst:

            w_acc_out.next   = 0.0
            w_residual.next  = 0.0

        elif i_ce:

            w_acc_out.next  = float(w_acc)
            w_residual.next = float(w_residual_next)

    # ---------------------------------------------------------
    # Output conversion
    # ---------------------------------------------------------

    @always(i_clk.posedge)
    def outputConversion():

        if param.SDM_order == 1:
            Qnoise_offset = 1.0

        elif param.SDM_order == 2:
            Qnoise_offset = 1.0 + (2**-4)

        else:
            Qnoise_offset = 2.0

        #
        # Requantizer input
        #
        if param.enRequantizer:

            fracQnoise = (
                Qnoise_offset
                - float(w_acc_out)
                + float(w_residual)
            )

        else:

            fracQnoise = (
                Qnoise_offset
                - float(w_acc_out)
            )

        o_frac_Qnoise.next = fracQnoise

        if not i_ce:

            w_sel_int.next = 0
            w_xtend.next   = 0

        else:

            if fracQnoise < 0.0:
                fracQnoise = 0.0

            if fracQnoise <= 1.0:

                w_xtend.next = 0

                tmp = int(
                    fracQnoise *
                    (1 << SEL_WIDTH)
                )

                tmp = min(tmp, SEL_MAX)

                w_sel_int.next = tmp

            elif fracQnoise < 2.0:

                w_xtend.next = 1

                tmp = (
                    int(
                        fracQnoise *
                        (1 << SEL_WIDTH)
                    ) >> 1
                )

                tmp = min(tmp, SEL_MAX)

                w_sel_int.next = tmp

            else:

                w_xtend.next = 2

                tmp = (
                    int(
                        fracQnoise *
                        (1 << SEL_WIDTH)
                    ) >> 2
                )

                tmp = min(tmp, SEL_MAX)

                w_sel_int.next = tmp

    return instances()






from collections import defaultdict
from itertools import product

from collections import defaultdict
from itertools import product

# Dictionary KEY:
CODE_TO_FACTOR = {
    "00": 0,
    "01": 1,
    "10": 2,
    "11": 4,
}

# LUT Auxiliary Generator Function:
def enumerate_combinations(M):
    """Return (codes, summed_value) for M-1 weighted signals."""

    if M < 2:
        raise ValueError(
            "M must be at least 2, since the number of signals is M-1."
        )

    number_of_signals = M - 1
    results = []

    for codes in product(CODE_TO_FACTOR, repeat=number_of_signals):

        value = sum(
            CODE_TO_FACTOR[code] / (2 ** signal_number)
            for signal_number, code in enumerate(codes, start=1)
        )

        results.append((codes, value))

    return results

# LUT Main Generator Function:
def create_fixed_point_LUT(results, M):
    
    # Create a LUT addressed using the integer representation of a fixed-point number with M-1 fractional bits.

    FRAC_WIDTH = M - 1
    LUT = defaultdict(list)

    for codes, weighted_sum in results:

        fixed_point_value = int(
            round(weighted_sum * (1 << FRAC_WIDTH))
        )

        output_combination = tuple(
            int(code, 2)
            for code in codes
        )

        LUT[fixed_point_value].append(output_combination)

    return dict(LUT)

def quantize_to_valid_lut_address(value, valid_addresses, prefer_upper=False):

    """
    Quantize value to the closest address that actually exists in the LUT.

    If two addresses are equally close:
        prefer_upper=False selects the lower address.
        prefer_upper=True selects the upper address.
    """

    if value <= valid_addresses[0]:
        return valid_addresses[0]

    if value >= valid_addresses[-1]:
        return valid_addresses[-1]

    if prefer_upper:
        return min( valid_addresses, key=lambda address: ( abs(float(address) - value), -address,) )

    return min(
        valid_addresses,
        key=lambda address: (
            abs(float(address) - value),
            address,
        )
    )



@block
def multpfb_accumulator_V3(
    cfg,
    i_clk,
    i_ce,
    i_rst,
    i_mash,
    i_alpha,
    i_lut_sel,
    o_sel_int,
    o_frac_Qnoise,
):

    param = cfg.param

    M = param.multpfb_order
    SEL_WIDTH = M - 1

    # Generate the LUT once, during block elaboration.
    results = enumerate_combinations(M)
    LUT = create_fixed_point_LUT(results, M)

    VALID_LUT_ADDRESSES = sorted(LUT.keys())

    MIN_LUT_ADDRESS = VALID_LUT_ADDRESSES[0]
    MAX_LUT_ADDRESS = VALID_LUT_ADDRESSES[-1]

    w_acc = Signal(float(0))
    w_acc_out = Signal(float(0))
    w_error = Signal(float(0))
    w_alpha_float = Signal(float(0))

    # Error states used by the error-feedback SDM.
    w_requant_error_1 = Signal(float(0))
    w_requant_error_2 = Signal(float(0))

    # Optional debug/observation signals.
    w_fixed_point_input = Signal(float(0))
    w_lut_address = Signal( intbv(MIN_LUT_ADDRESS)[max(1, MAX_LUT_ADDRESS.bit_length()):] )


    @always_comb
    def errorLogic():
        w_error.next = i_mash - w_alpha_float

    @always_comb
    def accumLogic():
        w_acc.next = w_acc_out + w_error

    @always(i_clk.posedge)
    def outputConversion():

        if param.SDM_order == 1:
            Qnoise_offset = 1.0

        elif param.SDM_order == 2:
            Qnoise_offset = 1.0 + (2.0 ** -4)

        else:
            Qnoise_offset = 2.0

        fracQnoise = Qnoise_offset - float(w_acc_out)

        o_frac_Qnoise.next = fracQnoise

        # Desired LUT address before requantization.
        #
        # Do not round here. The LUT-address selection below is
        # the quantizer inside the error-feedback loop.
        desired_address = (
            fracQnoise * float(1 << SEL_WIDTH)
        )

        w_fixed_point_input.next = desired_address

        if i_rst:
            # Reset requantizer state.
            w_requant_error_1.next = 0.0
            w_requant_error_2.next = 0.0
            w_lut_address.next = MIN_LUT_ADDRESS

            for signal_number in range(SEL_WIDTH):
                o_sel_int[signal_number].next = 0

        elif i_ce:

            if not param.enRequantizer:
                # No noise shaping.
                quantizer_input = desired_address

            elif param.requantizer_order == 1:
                # First-order error-feedback requantizer:
                #
                # v[n] = x[n] + e[n-1]
                quantizer_input = (
                    desired_address
                    + float(w_requant_error_1)
                )

            elif param.requantizer_order == 2:
                # Second-order error-feedback requantizer:
                #
                # v[n] = x[n] + 2e[n-1] - e[n-2]
                quantizer_input = (
                    desired_address
                    + 2.0 * float(w_requant_error_1)
                    - float(w_requant_error_2)
                )

            else:
                raise ValueError(
                    "param.requantizer_order must be 0, 1, or 2"
                )

            # This is the only quantization operation.
            #
            # The resulting address is guaranteed to exist in LUT.
            lut_address = quantize_to_valid_lut_address(
                value=quantizer_input,
                valid_addresses=VALID_LUT_ADDRESSES,
                prefer_upper=False,
            )

            # Actual error after selecting the LUT address.
            #
            # The feedback therefore includes:
            #   1. Integer/fixed-point quantization
            #   2. Missing LUT levels
            #   3. Saturation at the minimum/maximum LUT address
            current_error = (
                quantizer_input - float(lut_address)
            )

            w_lut_address.next = lut_address

            if param.enRequantizer:
                if param.requantizer_order == 1:
                    w_requant_error_1.next = current_error
                    w_requant_error_2.next = 0.0

                elif param.requantizer_order == 2:
                    # Shift the error history:
                    #
                    # e[n-2] <- e[n-1]
                    # e[n-1] <- e[n]
                    w_requant_error_2.next = (
                        float(w_requant_error_1)
                    )
                    w_requant_error_1.next = current_error

            else:
                w_requant_error_1.next = 0.0
                w_requant_error_2.next = 0.0

            # The address is always valid because the quantizer selected
            # it directly from VALID_LUT_ADDRESSES.
            combinations = LUT[lut_address]

            combination_index = Signal( int(
                int(i_lut_sel) % len(combinations)
            ) )

            selected_combination = combinations[
                combination_index
            ]

            for signal_number in range(SEL_WIDTH):
                o_sel_int[signal_number].next = (
                    selected_combination[signal_number]
                )

        else:
            # MPFB disabled.
            #
            # Freeze the requantizer state. This means no SDM time
            # advances while clock enable is low.
            for signal_number in range(SEL_WIDTH):
                o_sel_int[signal_number].next = 0




    @always(i_clk.posedge)
    def accum_proc():

        w_alpha_float.next = (
            i_alpha / float(1 << param.frac_width)
        )

        if i_rst:
            w_acc_out.next = 0.0

        else:
            w_acc_out.next = float(w_acc)

    return instances()



@block
def multpfb_accumulator_V4(
    cfg,
    i_clk,
    i_ce,
    i_rst,
    i_mash,
    i_alpha,
    i_lut_sel,
    o_sel_int,
    o_frac_Qnoise,
):
    param = cfg.param

    M = int(param.multpfb_order)
    SEL_WIDTH = M - 1

    if M < 2:
        raise ValueError(
            "param.multpfb_order must be at least 2"
        )

    if param.requantizer_order not in (0, 1, 2):
        raise ValueError(
            "param.requantizer_order must be 0, 1, or 2"
        )

    # --------------------------------------------------------------
    # Generate the LUT once during block elaboration.
    # --------------------------------------------------------------

    results = enumerate_combinations(M)
    LUT = create_fixed_point_LUT(results, M)

    VALID_LUT_ADDRESSES = sorted(LUT.keys())

    MIN_LUT_ADDRESS = VALID_LUT_ADDRESSES[0]
    MAX_LUT_ADDRESS = VALID_LUT_ADDRESSES[-1]

    LUT_ADDRESS_WIDTH = max(
        1,
        MAX_LUT_ADDRESS.bit_length(),
    )

    # --------------------------------------------------------------
    # Accumulator signals
    # --------------------------------------------------------------

    w_acc = Signal(float(0.0))
    w_acc_out = Signal(float(0.0))
    w_error = Signal(float(0.0))
    w_alpha_float = Signal(float(0.0))

    # --------------------------------------------------------------
    # Requantizer error states
    # --------------------------------------------------------------

    w_requant_error_1 = Signal(float(0.0))
    w_requant_error_2 = Signal(float(0.0))

    # --------------------------------------------------------------
    # Optional observation/debug signals
    # --------------------------------------------------------------

    w_fixed_point_input = Signal(float(0.0))

    w_lut_address = Signal(
        intbv(MIN_LUT_ADDRESS)[LUT_ADDRESS_WIDTH:]
    )

    # --------------------------------------------------------------
    # Convert the fixed-point alpha input to floating point.
    #
    # This is combinational to match multpfb_accumulator.
    # --------------------------------------------------------------

    @always_comb
    def fxp2ftp():
        w_alpha_float.next = (
            i_alpha / float(1 << param.frac_width)
        )

    # --------------------------------------------------------------
    # MASH quantization error
    #
    # Same sign convention as multpfb_accumulator:
    #
    # error = alpha - MASH_output
    # --------------------------------------------------------------

    @always_comb
    def errorLogic():
        w_error.next = (
            w_alpha_float - i_mash
        )

    # --------------------------------------------------------------
    # Accumulator next-state logic
    # --------------------------------------------------------------

    @always_comb
    def accumLogic():
        w_acc.next = (
            w_acc_out + w_error
        )

    # --------------------------------------------------------------
    # Accumulator register
    #
    # Reset:
    #     Clear accumulator.
    #
    # Enabled:
    #     Advance accumulator by one MASH sample.
    #
    # Disabled:
    #     Hold accumulator.
    # --------------------------------------------------------------

    @always(i_clk.posedge)
    def accum_proc():
        if i_rst:
            w_acc_out.next = 0.0

        elif i_ce:
            w_acc_out.next = float(w_acc)

    # --------------------------------------------------------------
    # LUT conversion and error-feedback requantizer
    # --------------------------------------------------------------

    @always(i_clk.posedge)
    def outputConversion():

        # Same offsets as the finalized basic block.
        if param.SDM_order == 1:
            # Expected accumulator range approximately [-1, 0].
            Qnoise_offset = 0.0

        elif param.SDM_order == 2:
            # Expected accumulator range approximately [-1, +1].
            Qnoise_offset = 1.0

        else:
            # Expected accumulator range approximately [-2, +2].
            Qnoise_offset = 2.0

        # Same sign convention as the finalized basic block:
        #
        # fracQnoise = offset + accumulated(alpha - MASH)
        fracQnoise = (
            Qnoise_offset + float(w_acc_out)
        )

        # Raw, unclamped monitoring value.
        o_frac_Qnoise.next = float(fracQnoise)

        # Desired LUT address before requantization.
        #
        # Do not round here. Selection of a valid LUT address is the
        # actual quantization operation inside the error-feedback loop.
        desired_address = (
            fracQnoise * float(1 << SEL_WIDTH)
        )

        w_fixed_point_input.next = desired_address

        if i_rst:
            # Reset all requantizer states.
            w_requant_error_1.next = 0.0
            w_requant_error_2.next = 0.0

            w_lut_address.next = MIN_LUT_ADDRESS

            # Disable all MPFB weighted paths during reset.
            for signal_number in range(SEL_WIDTH):
                o_sel_int[signal_number].next = 0

        elif i_ce:

            # ------------------------------------------------------
            # Requantizer input
            # ------------------------------------------------------

            if not param.enRequantizer:
                # Direct quantization without error feedback.
                quantizer_input = desired_address

            elif param.requantizer_order == 1:
                # First-order error-feedback requantizer:
                #
                # v[n] = x[n] + e[n-1]
                quantizer_input = (
                    desired_address
                    + float(w_requant_error_1)
                )

            elif param.requantizer_order == 2:
                # Second-order error-feedback requantizer:
                #
                # v[n] = x[n] + 2e[n-1] - e[n-2]
                quantizer_input = (
                    desired_address
                    + 2.0 * float(w_requant_error_1)
                    - float(w_requant_error_2)
                )

            else:
                # This should already have been caught during
                # elaboration.
                raise ValueError(
                    "param.requantizer_order must be 0, 1, or 2"
                )

            # ------------------------------------------------------
            # Quantize to an address that actually exists in the LUT
            # ------------------------------------------------------

            lut_address = quantize_to_valid_lut_address(
                value=quantizer_input,
                valid_addresses=VALID_LUT_ADDRESSES,
                prefer_upper=False,
            )

            # Quantizer error includes:
            #
            # 1. Integer address quantization
            # 2. Missing LUT levels
            # 3. Minimum/maximum address saturation
            current_error = (
                quantizer_input - float(lut_address)
            )

            w_lut_address.next = lut_address

            # ------------------------------------------------------
            # Update requantizer state
            # ------------------------------------------------------

            if param.enRequantizer:

                if param.requantizer_order == 1:
                    w_requant_error_1.next = current_error
                    w_requant_error_2.next = 0.0

                elif param.requantizer_order == 2:
                    # Shift error history:
                    #
                    # e[n-2] <- e[n-1]
                    # e[n-1] <- e[n]
                    w_requant_error_2.next = float(
                        w_requant_error_1
                    )

                    w_requant_error_1.next = current_error

            else:
                w_requant_error_1.next = 0.0
                w_requant_error_2.next = 0.0

            # ------------------------------------------------------
            # Select one DEM combination associated with the address
            # ------------------------------------------------------

            combinations = LUT[lut_address]

            combination_index = (
                int(i_lut_sel) % len(combinations)
            )

            selected_combination = combinations[
                combination_index
            ]

            for signal_number in range(SEL_WIDTH):
                o_sel_int[signal_number].next = (
                    selected_combination[signal_number]
                )

        else:
            # MPFB disabled:
            #
            # - Accumulator is held by accum_proc.
            # - Requantizer states are held because they receive no
            #   assignments in this branch.
            # - Output commands are forced to zero.
            for signal_number in range(SEL_WIDTH):
                o_sel_int[signal_number].next = 0

    return instances()

















'''
def enumerate_combinations(M):
    """Return (codes, summed_value) for M-1 weighted signals."""

    if M < 2:
        raise ValueError(
            "M must be at least 2, since the number of signals is M-1."
        )

    number_of_signals = M - 1
    results = []

    for codes in product(
        CODE_TO_FACTOR,
        repeat=number_of_signals,
    ):
        value = sum(
            CODE_TO_FACTOR[code] / (2 ** signal_number)
            for signal_number, code in enumerate(
                codes,
                start=1,
            )
        )

        results.append((codes, value))

    return results
'''

def create_fixed_point_LUT(results, M):
    """
    Create a LUT addressed using an integer representation with
    M-1 fractional bits.
    """

    FRAC_WIDTH = M - 1
    lut = defaultdict(list)

    for codes, weighted_sum in results:
        fixed_point_value = int(
            round(weighted_sum * (1 << FRAC_WIDTH))
        )

        output_combination = tuple(
            int(code, 2)
            for code in codes
        )

        lut[fixed_point_value].append(output_combination)

    return dict(lut)


def pack_combination(combination):
    """
    Pack a tuple of two-bit MPFB commands into one integer.

    combination[0] occupies bits [1:0].
    combination[1] occupies bits [3:2].
    etc.
    """

    packed_value = 0

    for signal_number, code in enumerate(combination):
        packed_value |= (
            int(code) & 0x3
        ) << (2 * signal_number)

    return packed_value


# ------------------------------------------------------------------
# Elaboration-time tables for multpfb_accumulator_V4_fxp
# ------------------------------------------------------------------

# Galois LFSR feedback masks (maximal length) for param.lfsr_width.
LFSR_GALOIS_MASKS = {
    4: 0xC,
    5: 0x14,
    6: 0x30,
    7: 0x60,
    8: 0xB8,
    9: 0x110,
    10: 0x240,
    11: 0x500,
    12: 0x829,
    13: 0x100D,
    14: 0x2015,
    15: 0x6000,
    16: 0xB400,
}


def build_V4_fxp_tables(M):
    """
    Flatten the DEM LUT into constant ROMs. All of them are addressed
    directly by the integer LUT address:

        LUT_BASE_ROM[address]    first flat index of the address
        LUT_COUNT_ROM[address]   number of equivalent combinations
        COMBINATION_ROM[flat]    packed MPFB command
                                 (zero padded up to a power of two)

    Rounding can land on an address without combinations. Those holes
    are always isolated, so the nearest valid address only depends on
    which side of the hole the input is:

        LUT_NEAREST_ROM[(address << 1) | round_up]

    DEM_MODULO_ROM replaces the "dem_sel % count" hardware divider:

        DEM_MODULO_ROM[(count << DEM_SEL_WIDTH) | dem_sel]
    """

    lut = create_fixed_point_LUT(enumerate_combinations(M), M)

    max_address = max(lut)

    base_rom = []
    count_rom = []
    combination_rom = []

    for address in range(max_address + 1):
        combinations = lut.get(address, [])

        base_rom.append(len(combination_rom))
        count_rom.append(len(combinations))

        combination_rom.extend(
            pack_combination(combination)
            for combination in combinations
        )

    nearest_rom = []

    for address in range(1 << (max_address.bit_length() + 1)):
        rounded_address, round_up = address >> 1, address & 1

        if rounded_address > max_address or count_rom[rounded_address]:
            nearest_rom.append(min(rounded_address, max_address))

        elif count_rom[rounded_address - 1 + 2 * round_up]:
            nearest_rom.append(rounded_address - 1 + 2 * round_up)

        else:
            raise ValueError("Adjacent LUT holes are not supported")

    max_count = max(count_rom)

    count_width = max_count.bit_length()
    dem_sel_width = count_width + 1

    # base + index can transiently pass the last entry between deltas.
    flat_index_width = (
        len(combination_rom) - 1 + max_count
    ).bit_length()

    combination_rom.extend(
        [0] * ((1 << flat_index_width) - len(combination_rom))
    )

    dem_modulo_rom = tuple(
        (dem_sel % count) if count else 0
        for count in range(1 << count_width)
        for dem_sel in range(1 << dem_sel_width)
    )

    return dict(
        MAX_ADDRESS     = max_address,
        ADDRESS_WIDTH   = max_address.bit_length(),
        MAX_COUNT       = max_count,
        COUNT_WIDTH     = count_width,
        FLAT_WIDTH      = flat_index_width,
        DEM_SEL_WIDTH   = dem_sel_width,
        LUT_NEAREST_ROM = tuple(nearest_rom),
        LUT_BASE_ROM    = tuple(base_rom),
        LUT_COUNT_ROM   = tuple(count_rom),
        COMBINATION_ROM = tuple(combination_rom),
        DEM_MODULO_ROM  = dem_modulo_rom,
    )


def V4_fxp_qnoise_width(param):
    # Accumulator width + offset headroom. Shared by core and wrapper.
    return (
        int(param.frac_width)
        + int(param.mash_width)
        + int(getattr(param, "acc_guard_bits", 10))
        + 2
    )


# Synthesizable part of multpfb_accumulator_V4_fxp: integers only, flat
# ports, and every ROM is a plain constant tuple. Convert THIS block.
@block
def multpfb_accumulator_V4_fxp_core(
    cfg,
    i_clk,
    i_ce,
    i_rst,
    i_mash,
    i_alpha,
    i_dem_sel,
    o_sel_packed,
    o_frac_qnoise_q,
):
    """
    Fixed-point core of multpfb_accumulator_V4.

    Data path (everything between the state registers and o_sel_packed
    is combinational, as in V4):

        i_alpha, i_mash -> accumulator -> address scaling
            -> error-feedback input -> rounder -> hole fix -> LUT address
            -> DEM index -> combination ROM -> o_sel_packed

    Fixed-point convention
    ----------------------
    Accumulator, Q-noise, address and error values all carry FRAC_WIDTH
    fractional bits: value = signal / 2**FRAC_WIDTH.

    DEM modes
    ---------
    param.dem_mode == 0: i_dem_sel % count (V4 behavior)
    param.dem_mode == 1: multiply-high of an internal LFSR by count
    param.dem_mode == 2: per-address round-robin
    """

    param = cfg.param

    # ==============================================================
    # Configuration
    # ==============================================================

    M = int(param.multpfb_order)
    SEL_WIDTH = M - 1

    FRAC_WIDTH = int(param.frac_width)
    SCALE = 1 << FRAC_WIDTH

    if not (4 <= M <= 8):
        raise ValueError(
            "This implementation expects multpfb_order "
            "between 4 and 8"
        )

    if FRAC_WIDTH < 1:
        raise ValueError(
            "param.frac_width must be at least 1"
        )

    if param.requantizer_order not in (0, 1, 2):
        raise ValueError(
            "param.requantizer_order must be 0, 1, or 2"
        )

    DEM_EXTERNAL = 0
    DEM_MULTIPLY_HIGH = 1
    DEM_ROUND_ROBIN = 2

    DEM_MODE = int(getattr(param, "dem_mode", DEM_EXTERNAL))

    if DEM_MODE not in (
        DEM_EXTERNAL,
        DEM_MULTIPLY_HIGH,
        DEM_ROUND_ROBIN,
    ):
        raise ValueError(
            "param.dem_mode must be 0, 1, or 2"
        )

    REQUANT_ORDER = (
        int(param.requantizer_order) if param.enRequantizer else 0
    )

    ACC_GUARD_BITS = int(getattr(param, "acc_guard_bits", 10))

    if ACC_GUARD_BITS < 1:
        raise ValueError(
            "param.acc_guard_bits must be at least 1"
        )

    REQUANT_GUARD_BITS = int(getattr(param, "requant_guard_bits", 4))

    LFSR_WIDTH = int(getattr(param, "lfsr_width", 16))

    if LFSR_WIDTH not in LFSR_GALOIS_MASKS:
        raise ValueError(
            "param.lfsr_width must be between 4 and 16"
        )

    LFSR_MASK = LFSR_GALOIS_MASKS[LFSR_WIDTH]
    LFSR_SEED = int(getattr(param, "lfsr_seed", 1)) & ((1 << LFSR_WIDTH) - 1)

    if LFSR_SEED == 0:
        LFSR_SEED = 1

    # ==============================================================
    # Constant ROMs
    # ==============================================================

    tables = build_V4_fxp_tables(M)

    MAX_ADDRESS     = tables["MAX_ADDRESS"]
    ADDRESS_WIDTH   = tables["ADDRESS_WIDTH"]
    MAX_COUNT       = tables["MAX_COUNT"]
    COUNT_WIDTH     = tables["COUNT_WIDTH"]
    FLAT_WIDTH      = tables["FLAT_WIDTH"]
    DEM_SEL_WIDTH   = tables["DEM_SEL_WIDTH"]
    LUT_NEAREST_ROM = tables["LUT_NEAREST_ROM"]
    LUT_BASE_ROM    = tables["LUT_BASE_ROM"]
    LUT_COUNT_ROM   = tables["LUT_COUNT_ROM"]
    COMBINATION_ROM = tables["COMBINATION_ROM"]
    DEM_MODULO_ROM  = tables["DEM_MODULO_ROM"]

    PACKED_WIDTH = 2 * SEL_WIDTH

    # ==============================================================
    # Q-noise offset
    # ==============================================================

    if param.SDM_order == 1:
        QNOISE_OFFSET_Q = 0

    elif param.SDM_order == 2:
        QNOISE_OFFSET_Q = SCALE

    else:
        QNOISE_OFFSET_Q = 2 * SCALE

    # ==============================================================
    # Word lengths
    # ==============================================================

    def signed_signal(limit):
        # Signed signal with range [-limit, limit)
        return Signal(intbv(0, min=-limit, max=limit))

    # error = alpha - i_mash. i_mash uses the full mash_width range.
    ERROR_LIMIT = 1 << (FRAC_WIDTH + int(param.mash_width))

    ACC_LIMIT = ERROR_LIMIT << (ACC_GUARD_BITS - 1)
    ACC_MIN = -ACC_LIMIT
    ACC_MAX = ACC_LIMIT - 1

    # Address domain: fracQnoise * 2**SEL_WIDTH
    ADDRESS_GAIN = 1 << SEL_WIDTH
    ADDRESS_INTEGER_BITS = ADDRESS_WIDTH + REQUANT_GUARD_BITS + 2

    ADDRESS_LIMIT = 1 << (FRAC_WIDTH + ADDRESS_INTEGER_BITS - 1)
    ADDRESS_MIN = -ADDRESS_LIMIT
    ADDRESS_MAX = ADDRESS_LIMIT - 1

    # The error is saturated so that an overloaded quantizer cannot
    # overflow the feedback path. V4 has no limit here, so both only
    # match while abs(error) < 2**REQUANT_GUARD_BITS address LSBs.
    REQUANT_ERROR_LIMIT = 1 << (FRAC_WIDTH + REQUANT_GUARD_BITS)
    REQUANT_ERROR_MIN = -REQUANT_ERROR_LIMIT
    REQUANT_ERROR_MAX = REQUANT_ERROR_LIMIT - 1

    # x + 2*e1 - e2
    REQUANT_INPUT_LIMIT = ADDRESS_LIMIT + 3 * REQUANT_ERROR_LIMIT

    # Round half down, as the "lower address wins" tie of V4:
    # address = ceil(v - 0.5) = floor(v + 0.5 - 1 LSB)
    ROUND_OFFSET_Q = (SCALE >> 1) - 1
    ROUND_BIT = FRAC_WIDTH - 1

    # ==============================================================
    # Registers
    # ==============================================================

    r_acc_q = signed_signal(ACC_LIMIT)

    r_requant_error_1_q = signed_signal(REQUANT_ERROR_LIMIT)
    r_requant_error_2_q = signed_signal(REQUANT_ERROR_LIMIT)

    r_lfsr = Signal(intbv(LFSR_SEED)[LFSR_WIDTH:])

    # One pointer per LUT address. Pointers of holes are never touched.
    r_round_robin = [
        Signal(intbv(0, min=0, max=MAX_COUNT))
        for _ in range(MAX_ADDRESS + 1)
    ]

    # ==============================================================
    # Combinational signals, in data path order
    # ==============================================================

    w_error_q = signed_signal(ERROR_LIMIT)
    w_acc_sum_q = signed_signal(ACC_LIMIT << 1)
    w_acc_next_q = signed_signal(ACC_LIMIT)

    w_frac_qnoise_q = signed_signal(ACC_LIMIT << 2)
    w_scaled_qnoise_q = signed_signal(ACC_LIMIT << (2 + SEL_WIDTH))
    w_desired_address_q = signed_signal(ADDRESS_LIMIT)

    w_requant_input_q = signed_signal(REQUANT_INPUT_LIMIT)
    w_rounded_q = signed_signal(REQUANT_INPUT_LIMIT << 1)

    w_rounded_address = signed_signal(
        (REQUANT_INPUT_LIMIT << 1) >> FRAC_WIDTH
    )
    w_round_up = Signal(bool(0))

    w_saturated_address = Signal(intbv(0, min=0, max=MAX_ADDRESS + 1))
    w_nearest_rom_address = Signal(intbv(0)[ADDRESS_WIDTH + 1:])

    w_lut_address = Signal(intbv(0, min=0, max=MAX_ADDRESS + 1))
    w_lut_address_q = signed_signal(ADDRESS_LIMIT)

    w_requant_error_q = signed_signal(REQUANT_INPUT_LIMIT + ADDRESS_LIMIT)
    w_requant_error_sat_q = signed_signal(REQUANT_ERROR_LIMIT)

    w_combination_base = Signal(intbv(0)[FLAT_WIDTH:])
    w_combination_count = Signal(intbv(0)[COUNT_WIDTH:])

    w_dem_index = Signal(intbv(0, min=0, max=MAX_COUNT))
    w_dem_modulo_address = Signal(
        intbv(0)[COUNT_WIDTH + DEM_SEL_WIDTH:]
    )
    w_dem_product = Signal(intbv(0)[LFSR_WIDTH + COUNT_WIDTH:])
    w_round_robin_ptr = Signal(intbv(0, min=0, max=MAX_COUNT))
    w_round_robin_next = Signal(intbv(0, min=0, max=MAX_COUNT))

    w_flat_index = Signal(intbv(0)[FLAT_WIDTH:])
    w_packed_combination = Signal(intbv(0)[PACKED_WIDTH:])

    # ==============================================================
    # Stage 1: accumulator next state
    # ==============================================================

    @always_comb
    def errorLogic():
        w_error_q.next = i_alpha - (i_mash * SCALE)

    @always_comb
    def accumulatorSum():
        w_acc_sum_q.next = r_acc_q + w_error_q

    # Saturation, not wrap. Dither or HK_a give the MASH output a small
    # DC offset from alpha, which makes the accumulator ramp slowly.
    @always_comb
    def accumulatorSaturation():
        if w_acc_sum_q > ACC_MAX:
            w_acc_next_q.next = ACC_MAX

        elif w_acc_sum_q < ACC_MIN:
            w_acc_next_q.next = ACC_MIN

        else:
            w_acc_next_q.next = w_acc_sum_q

    # ==============================================================
    # Stage 2: Q-noise command in the address domain
    # ==============================================================

    @always_comb
    def qnoiseLogic():
        w_frac_qnoise_q.next = r_acc_q + QNOISE_OFFSET_Q

    @always_comb
    def monitorOutput():
        o_frac_qnoise_q.next = w_frac_qnoise_q

    @always_comb
    def addressScaling():
        w_scaled_qnoise_q.next = w_frac_qnoise_q * ADDRESS_GAIN

    @always_comb
    def addressSaturation():
        if w_scaled_qnoise_q > ADDRESS_MAX:
            w_desired_address_q.next = ADDRESS_MAX

        elif w_scaled_qnoise_q < ADDRESS_MIN:
            w_desired_address_q.next = ADDRESS_MIN

        else:
            w_desired_address_q.next = w_scaled_qnoise_q

    # ==============================================================
    # Stage 3: error-feedback requantizer
    #
    # Only the selected order is elaborated. This loop has to close in
    # one sample, so it cannot be pipelined.
    # ==============================================================

    if REQUANT_ORDER == 2:
        # v[n] = x[n] + 2e[n-1] - e[n-2]
        @always_comb
        def requantizerInput():
            w_requant_input_q.next = (
                w_desired_address_q
                + (r_requant_error_1_q * 2)
                - r_requant_error_2_q
            )

    elif REQUANT_ORDER == 1:
        # v[n] = x[n] + e[n-1]
        @always_comb
        def requantizerInput():
            w_requant_input_q.next = (
                w_desired_address_q + r_requant_error_1_q
            )

    else:
        @always_comb
        def requantizerInput():
            w_requant_input_q.next = w_desired_address_q

    @always_comb
    def roundingAdder():
        w_rounded_q.next = w_requant_input_q + ROUND_OFFSET_Q

    # Integer bits are the rounded address. The MSB of the discarded
    # bits tells if v is above (1) or at/below (0) that address.
    @always_comb
    def roundingSplit():
        w_rounded_address.next = w_rounded_q >> FRAC_WIDTH
        w_round_up.next = w_rounded_q[ROUND_BIT]

    @always_comb
    def addressClamp():
        if w_rounded_address < 0:
            w_saturated_address.next = 0

        elif w_rounded_address > MAX_ADDRESS:
            w_saturated_address.next = MAX_ADDRESS

        else:
            w_saturated_address.next = w_rounded_address

    @always_comb
    def nearestRomAddress():
        w_nearest_rom_address.next = (
            (w_saturated_address << 1) | w_round_up
        )

    @always_comb
    def nearestValidAddress():
        w_lut_address.next = LUT_NEAREST_ROM[w_nearest_rom_address]

    @always_comb
    def addressToFixedPoint():
        w_lut_address_q.next = w_lut_address * SCALE

    # Covers rounding, missing LUT levels and LUT range saturation.
    @always_comb
    def requantizerError():
        w_requant_error_q.next = w_requant_input_q - w_lut_address_q

    @always_comb
    def requantizerErrorSaturation():
        if w_requant_error_q > REQUANT_ERROR_MAX:
            w_requant_error_sat_q.next = REQUANT_ERROR_MAX

        elif w_requant_error_q < REQUANT_ERROR_MIN:
            w_requant_error_sat_q.next = REQUANT_ERROR_MIN

        else:
            w_requant_error_sat_q.next = w_requant_error_q

    # ==============================================================
    # Stage 4: DEM index and combination ROM
    # ==============================================================

    @always_comb
    def lutBaseRom():
        w_combination_base.next = LUT_BASE_ROM[w_lut_address]

    @always_comb
    def lutCountRom():
        w_combination_count.next = LUT_COUNT_ROM[w_lut_address]

    if DEM_MODE == DEM_MULTIPLY_HIGH:
        @always_comb
        def demProduct():
            w_dem_product.next = r_lfsr * w_combination_count

        @always_comb
        def demIndex():
            w_dem_index.next = w_dem_product >> LFSR_WIDTH

    elif DEM_MODE == DEM_ROUND_ROBIN:
        @always_comb
        def demPointerRead():
            w_round_robin_ptr.next = r_round_robin[w_lut_address]

        @always_comb
        def demIndex():
            w_dem_index.next = w_round_robin_ptr

        @always_comb
        def demPointerNext():
            if w_round_robin_ptr + 1 >= w_combination_count:
                w_round_robin_next.next = 0

            else:
                w_round_robin_next.next = w_round_robin_ptr + 1

    else:
        @always_comb
        def demModuloAddress():
            w_dem_modulo_address.next = (
                (w_combination_count << DEM_SEL_WIDTH) | i_dem_sel
            )

        @always_comb
        def demIndex():
            w_dem_index.next = DEM_MODULO_ROM[w_dem_modulo_address]

    @always_comb
    def flatIndex():
        w_flat_index.next = w_combination_base + w_dem_index

    @always_comb
    def combinationRom():
        w_packed_combination.next = COMBINATION_ROM[w_flat_index]

    # ==============================================================
    # Registers
    #
    # All of them read the old r_acc_q, which keeps the one-cycle
    # accumulator-to-output timing of V4.
    # ==============================================================

    @always(i_clk.posedge)
    def accumulatorRegister():
        if i_rst:
            r_acc_q.next = 0

        elif i_ce:
            r_acc_q.next = w_acc_next_q

    if REQUANT_ORDER > 0:
        @always(i_clk.posedge)
        def requantizerRegisters():
            if i_rst:
                r_requant_error_1_q.next = 0
                r_requant_error_2_q.next = 0

            elif i_ce:
                r_requant_error_1_q.next = w_requant_error_sat_q

                if REQUANT_ORDER == 2:
                    r_requant_error_2_q.next = r_requant_error_1_q

    if DEM_MODE == DEM_MULTIPLY_HIGH and getattr(param, "enLFSR", True):
        @always(i_clk.posedge)
        def lfsrRegister():
            if i_rst:
                r_lfsr.next = LFSR_SEED

            elif i_ce:
                if r_lfsr[0]:
                    r_lfsr.next = (r_lfsr >> 1) ^ LFSR_MASK

                else:
                    r_lfsr.next = r_lfsr >> 1

    if DEM_MODE == DEM_ROUND_ROBIN:
        @always(i_clk.posedge)
        def roundRobinRegisters():
            if i_rst:
                for address in range(MAX_ADDRESS + 1):
                    r_round_robin[address].next = 0

            elif i_ce:
                r_round_robin[w_lut_address].next = w_round_robin_next

    # Commands are zero during reset and while disabled. Internal states
    # hold while disabled.
    @always(i_clk.posedge)
    def outputRegister():
        if i_rst or not i_ce:
            o_sel_packed.next = 0

        else:
            o_sel_packed.next = w_packed_combination

    return instances()


# Simulation wrapper of the core: same ports and timing as
# multpfb_accumulator_V4, so both can be swapped in the PLL models.
@block
def multpfb_accumulator_V4_fxp(
    cfg,
    i_clk,
    i_ce,
    i_rst,
    i_mash,
    i_alpha,
    i_lut_sel,
    o_sel_int,
    o_frac_Qnoise,
):
    """
    Adapts the core to the model signals:

    - o_sel_int: unpacks the command vector into the list of 2-bit signals.
    - o_frac_Qnoise: float monitor. Simulation-only.
    - i_lut_sel: only its DEM_SEL_WIDTH low bits reach the core. Selectors
      above that range would not match V4 in dem_mode 0.
    """

    param = cfg.param

    SEL_WIDTH = int(param.multpfb_order) - 1
    SCALE = 1 << int(param.frac_width)

    tables = build_V4_fxp_tables(int(param.multpfb_order))

    DEM_SEL_WIDTH = tables["DEM_SEL_WIDTH"]
    DEM_SEL_MASK = (1 << DEM_SEL_WIDTH) - 1

    QNOISE_LIMIT = 1 << (V4_fxp_qnoise_width(param) - 1)

    w_dem_sel = Signal(intbv(0)[DEM_SEL_WIDTH:])
    w_sel_packed = Signal(intbv(0)[2 * SEL_WIDTH:])
    w_frac_qnoise_q = Signal(intbv(0, min=-QNOISE_LIMIT, max=QNOISE_LIMIT))

    inst_core = multpfb_accumulator_V4_fxp_core(
        cfg             = cfg,
        i_clk           = i_clk,
        i_ce            = i_ce,
        i_rst           = i_rst,
        i_mash          = i_mash,
        i_alpha         = i_alpha,
        i_dem_sel       = w_dem_sel,
        o_sel_packed    = w_sel_packed,
        o_frac_qnoise_q = w_frac_qnoise_q,
    )

    @always_comb
    def demSelCast():
        w_dem_sel.next = int(i_lut_sel) & DEM_SEL_MASK

    @always_comb
    def unpackOutput():
        for signal_number in range(SEL_WIDTH):
            o_sel_int[signal_number].next = (
                int(w_sel_packed) >> (2 * signal_number)
            ) & 0x3

    @always(i_clk.posedge)
    def monitorOutput():
        o_frac_Qnoise.next = float(w_frac_qnoise_q) / float(SCALE)

    return instances()


















def calculate_pll_sensitivity_coefficients(
    Icp,
    Kvco,
    N,
    Rz,
    Cz,
    Cp,
    fref,
):
    """
    Calculate the floating-point discrete-time coefficients for

        H(s) = 1 / (1 + L(s))

    where

        L(s) = Kd * F(s) * Kvco / (N * s)

        Kd = Icp / (2*pi)

    and the loop-filter impedance is

        F(s) = (Rz + 1/(s*Cz)) || 1/(s*Cp)

    The continuous-time sensitivity function is

                            A*s^3 + B*s^2
        H(s) = -------------------------------------------
                 A*s^3 + B*s^2 + C*s + D

    where

        A = Rz*Cz*Cp
        B = Cz + Cp
        C = K*Rz*Cz
        D = K
        K = Kd*Kvco/N

    A bilinear transform is used:

        s = 2*fref * (1 - z^-1)/(1 + z^-1)

    Returns
    -------
    b : numpy.ndarray
        Numerator coefficients [b0, b1, b2, b3].

    a : numpy.ndarray
        Denominator coefficients [1, a1, a2, a3].

    Notes
    -----
    Kvco must be provided in rad/s/V.

    If Kvco is specified in Hz/V, convert it before calling:

        Kvco_rad = 2*pi*Kvco_Hz
    """

    Icp = float(Icp)
    Kvco = float(Kvco)
    N = float(N)
    Rz = float(Rz)
    Cz = float(Cz)
    Cp = float(Cp)
    fref = float(fref)

    if Icp <= 0.0:
        raise ValueError("Icp must be greater than zero.")

    if Kvco <= 0.0:
        raise ValueError("Kvco must be greater than zero.")

    if N <= 0.0:
        raise ValueError("N must be greater than zero.")

    if Rz <= 0.0:
        raise ValueError("Rz must be greater than zero.")

    if Cz <= 0.0:
        raise ValueError("Cz must be greater than zero.")

    if Cp <= 0.0:
        raise ValueError("Cp must be greater than zero.")

    if fref <= 0.0:
        raise ValueError("fref must be greater than zero.")

    # Charge-pump / phase-detector gain
    Kd = Icp / (2.0 * np.pi)

    # Combined loop gain
    Kpll = (Kd * Kvco) / N

    # Continuous-time polynomial coefficients
    A = Rz * Cz * Cp
    B = Cz + Cp
    C = Kpll * Rz * Cz
    D = Kpll

    # Bilinear-transform constant
    k = 2.0 * fref

    # A general third-order polynomial
    #
    #     p3*s^3 + p2*s^2 + p1*s + p0
    #
    # transforms into a polynomial in z^-1 using
    #
    #     s = k*(1-z^-1)/(1+z^-1)
    #
    # after multiplying numerator and denominator by
    # (1 + z^-1)^3.

    def bilinear_polynomial(p3, p2, p1, p0):
        k2 = k * k
        k3 = k2 * k

        q0 = (
            p3 * k3
            + p2 * k2
            + p1 * k
            + p0
        )

        q1 = (
            -3.0 * p3 * k3
            - p2 * k2
            + p1 * k
            + 3.0 * p0
        )

        q2 = (
            3.0 * p3 * k3
            - p2 * k2
            - p1 * k
            + 3.0 * p0
        )

        q3 = (
            -p3 * k3
            + p2 * k2
            - p1 * k
            + p0
        )

        return np.array([q0, q1, q2, q3], dtype=float)

    # Continuous-time numerator:
    #
    #     A*s^3 + B*s^2
    b = bilinear_polynomial(
        p3=A,
        p2=B,
        p1=0.0,
        p0=0.0,
    )

    # Continuous-time denominator:
    #
    #     A*s^3 + B*s^2 + C*s + D
    a = bilinear_polynomial(
        p3=A,
        p2=B,
        p1=C,
        p0=D,
    )

    # Normalize denominator so a[0] = 1
    b = b / a[0]
    a = a / a[0]

    if not np.all(np.isfinite(b)):
        raise ValueError("Non-finite numerator coefficients obtained.")

    if not np.all(np.isfinite(a)):
        raise ValueError("Non-finite denominator coefficients obtained.")

    # Check discrete-time stability
    poles = np.roots(a)

    if np.any(np.abs(poles) >= 1.0):
        print("Warning: PLL sensitivity filter is unstable.")
        print("Discrete-time poles:", poles)
        print("Pole magnitudes:", np.abs(poles))

    return b, a


@block
def Psel_filter(
    cfg,
    i_clk,
    i_ce,
    i_rst,
    i_data,
    o_data,
):
    param = cfg.param

    # Coefficients are calculated from the simulation parameters
    # when the MyHDL block is instantiated.
    b, a = calculate_pll_sensitivity_coefficients(
        Icp=param.Icp,
        Kvco=param.kVCO,
        N=param.Divide_N,
        Rz=param.Rz,
        Cz=param.Cz,
        Cp=param.Cp,
        fref=param.REF_freq,
    )

    b0 = float(b[0])
    b1 = float(b[1])
    b2 = float(b[2])
    b3 = float(b[3])

    # a[0] has already been normalized to 1
    a1 = float(a[1])
    a2 = float(a[2])
    a3 = float(a[3])

    # Previous input samples
    x_z1 = Signal(float(0.0))
    x_z2 = Signal(float(0.0))
    x_z3 = Signal(float(0.0))

    # Previous output samples
    y_z1 = Signal(float(0.0))
    y_z2 = Signal(float(0.0))
    y_z3 = Signal(float(0.0))

    print("PLL sensitivity filter coefficients:")
    print("b =", b)
    print("a =", a)
    print("Discrete-time poles =", np.roots(a))
    print("Pole magnitudes =", np.abs(np.roots(a)))

    @always(i_clk.posedge)
    def filter_proc():

        if i_rst:
            x_z1.next = 0.0
            x_z2.next = 0.0
            x_z3.next = 0.0

            y_z1.next = 0.0
            y_z2.next = 0.0
            y_z3.next = 0.0

            o_data.next = 0.0

        elif i_ce:
            x0 = float(i_data)

            # Direct-form I difference equation
            y0 = (
                b0 * x0
                + b1 * float(x_z1)
                + b2 * float(x_z2)
                + b3 * float(x_z3)
                - a1 * float(y_z1)
                - a2 * float(y_z2)
                - a3 * float(y_z3)
            )

            # Shift input history
            x_z3.next = float(x_z2)
            x_z2.next = float(x_z1)
            x_z1.next = x0

            # Shift output history
            y_z3.next = float(y_z2)
            y_z2.next = float(y_z1)
            y_z1.next = y0

            # Register the output
            o_data.next = y0

            

        # If i_ce is low, the output and all states hold their value.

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

            self.multpfb_order = 4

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

            #============================#
            #   Sigma-Delta MMODULATOR   #
            #============================#
            self.SDM_order = 2            
            self.frac_width = 12
            self.dither_enable = False
            self.ditherShapping = False  # Dither Shapping is a first order derivator
            self.HK_a = 3               # If 0 it operates as a standard MASH
            self.dither_seed = 0xFA14

            self.fracPart = self.Divide_N - int(self.Divide_N)
            self.frac_alpha = int(self.fracPart * (1 << self.frac_width))        # Pass it to fixed-point bit vector
            print(f"Fractional Part: {self.fracPart}")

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
        w_pSel_int = Signal(intbv(0)[param.multpfb_order-1:])  # 5 = 0b101


        w_carry =  Signal(int(0))
        w_MASH_out =  Signal(int(0))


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

        inst_mash_modulatr = mash_modulator(
            i_clk=w_DIV_clkp,
            i_rst=False,
            i_ce=True,
            i_alpha=param.frac_alpha,
            o_y=w_MASH_out,
            order=param.SDM_order,
            frac_width=param.frac_width,
            dither_enable=True,
            dither_width=param.dither_width,
            dither_seed=0xACE1
        )
        
        inst_DSM_error_accum = multpfb_accumulator( cfg         = cfg,
                                                    i_clk       = w_DIV_clkp,
                                                    i_rst       = False,
                                                    i_mash      = w_MASH_out,
                                                    i_alpha     = param.frac_alpha,
                                                    o_sel_int   = w_pSel_int,
                                                    o_carry     = w_carry)

        # DUT
        inst_dut = multipath_feedback(
            cfg         = cfg,
            i_div       = w_DIV_clkp,
            i_clk_vco   = w_VCO_clkp,
            i_pSel      = w_pSel_int,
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

    file_name = "accumulator_mpfb_tb"

    # Avoid repeatedly generating vcd file
    if os.path.exists(file_name + ".vcd"):
        os.remove(file_name + ".vcd")

    tb = multipath_feedback_tb()

    traceSignals.timescale = '1as'

    traceSignals.name = file_name

    tb.config_sim(trace=True)
    tb.run_sim()




