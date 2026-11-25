from myhdl import *
import math
import numpy as np
try:                                    # only needed by the local testbenches
    import matplotlib.pyplot as plt
except ImportError:
    plt = None
# (unused) from scipy import signal
import os

TB = "MASH_STATS" # "MASH_COUNTER" 


# Run from CMD (top dir) python -m multipath_model_cppll.models.SD_modulator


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

# Notas: Ahora mismo el MASH s'olo parece funcionar cuendo se instancia de orden 1, es decir salida single-bit

from myhdl import *

Nfrac = 2**-8
Nint = 5

#-- behaviour code ---------------------------------------------------------------------------------
@block
def mash_modulator(cfg,
                   i_clk,
                   i_rst,          # synchronous reset (active=1)
                   i_ce,           # clock enable (1 => update on this clk)
                   i_alpha,        # fractional input (Signal(intbv)[frac_width:])
                   o_valid,
                   o_y):            # output: integer in [0 .. order]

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

    param = cfg.param

    # --------- Sanity checks (host-side) ---------
    if param.SDM_order < 1:
        raise ValueError("order must be >= 1")
    if param.frac_width < 1:
        raise ValueError("frac_width must be >= 1")
    # Ensure o_y can represent [0..order]
    try:
        if int(o_y.max) < (param.SDM_order + 1):
            raise ValueError("o_y width/range too small: must represent [0..%d]" % param.SDM_order)
    except Exception:
        # If o_y has no max (rare), we skip the check.
        pass

    # --------- Internal constants ---------
    TWO_N = 1 << param.frac_width # ( = 2**frac_width)
    RES_MASK = TWO_N - 1



    carries_shifted = [Signal(intbv(0)) for _ in range(param.SDM_order-1)] # The sizes of these two signals can be shrinked
    carries_mid = [Signal(intbv(0)) for _ in range(param.SDM_order)]

    # --------- Stage state: accumulators (residues) and carries ---------
    # accum[k]: residue (lower N bits) for stage k (0-based index)
    #accum = [Signal(intbv(0, min=0, max=TWO_N)) for _ in range(order)]
    accum = [Signal(int(0)) for _ in range(param.SDM_order)]
    # Carries computed each cycle
    carries_now = [Signal(bool(0)) for _ in range(param.SDM_order)]

    HK_fb = [Signal(int(0)) for _ in range(param.SDM_order)]

    startup_cnt = Signal(intbv(0, min=0, max= 10 * param.SDM_order))
    
    rand_bit = Signal(bool(0))
    dlyd_rand_bit = Signal(bool(0))
    dither_val = Signal(int(0))


    # --------- Carry delay pipelines (for y = sum c_k delayed by k-1) ---------
    # For stage s (0-based), need delay of s samples => pipeline length s
    carry_pipes = []
    for s in range(param.SDM_order):
        pipe_len = s           # stage 0 => len 0; stage 1 => len 1; ...
        pipe = [Signal(bool(0)) for _ in range(pipe_len)]
        carry_pipes.append(pipe)

    # --------- Optional LFSR for dither (16-bit) ---------
    # Simple taps for maximal-length LFSR: x^16 + x^14 + x^13 + x^11 + 1 (0xB400)
    lfsr = Signal(intbv(param.dither_seed & 0xFFFF)[16:])


    @always(i_clk.posedge)
    def prng_proc():
        if i_rst:
            lfsr.next = param.dither_seed & 0xFFFF
            o_valid.next = 0

        elif i_ce and param.dither_enable:
            s = int(lfsr)
            # Compute feedback bit (xor taps) and shift
            fb = ((s >> 15) ^ (s >> 13) ^ (s >> 12) ^ (s >> 10)) & 1
            new_lfsr = ((s << 1) & 0xFFFF) | fb
            lfsr.next = new_lfsr

            rand_bit.next = fb
            dlyd_rand_bit.next = rand_bit

    @always_comb
    def dither_value():
        if param.dither_enable:
            if param.ditherShapping:
                dither_val.next = int(rand_bit) - int(dlyd_rand_bit)
            else:
                dither_val.next = int(rand_bit)


    
    # Sensitivity list for event-driven block: I flatten the Signal arrays
    sens = tuple(carries_now) + tuple(carries_mid) + tuple(carries_shifted)
    @always(*sens)
    def signals_assign():
        for k in range(param.SDM_order): # Esto es lo que esta dando por culo, carries_mid[k+1] siempre es 0
            if k == param.SDM_order-1:
                carries_mid[k].next = carries_now[k] # Esto funciona cnd carries_mid es una variable
            else:
                carries_mid[k].next = int(carries_now[k]) + int(carries_mid[k+1]) - int(carries_shifted[k])

    @always(i_clk.posedge)
    def core_proc():
        if i_rst:
            # Clear all state
            for k in range(param.SDM_order):
                accum[k].next = 0
                carries_now[k].next = 0
                # Clear delay pipes
                for d in range(len(carry_pipes[k])):
                    carry_pipes[k][d].next = 0
            o_y.next = 0
        elif i_ce:
            # --------- Compute carries/residues stage by stage (using integers locally) ---------
            rin = int(i_alpha)   # stage-1 input
            rin &= RES_MASK                        # keep within N bits

            # temp storages for new residues and carries (ints/bools)
            new_res = [0] * param.SDM_order
            new_car = [0] * param.SDM_order

            if startup_cnt < (param.SDM_order):
                startup_cnt.next = startup_cnt + 1
                o_valid.next = 0
            else:
                o_valid.next = 1

            #carries_mid = [0] * order


            for k in range(param.SDM_order):
                if param.dither_enable:
                    s = int(accum[k]) + rin + int(HK_fb[k]) + dither_val
                else:
                    s = int(accum[k]) + rin + int(HK_fb[k])

                if s >= TWO_N:
                    new_car[k] = 1
                    s = s - TWO_N   # wrap (mod 2^N)
                else:
                    new_car[k] = 0
                new_res[k] = s
                rin = s  # residue becomes input to next stage

            # Update registers
            for k in range(param.SDM_order):
                accum[k].next = new_res[k]
                HK_fb[k].next = int(new_car[k]) * param.HK_a
                carries_now[k].next = bool(new_car[k])

            for k in range(param.SDM_order-1):
                carries_shifted[k].next = int(carries_mid[k+1])

            o_y.next = int(carries_mid[0])
        # else: CE low -> hold all state

    return instances()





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

            self.VCO_center_freq = 250e6 * ( Nint + Nfrac )              # Center Frequency of VCO [Hz]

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
            self.Divide_N = Nint + Nfrac

            self.DIV_PROP_DELAY     = 0   #(self.VCO_period_expected * self.Divide_N )/10    # [s]

            # Set noise sources on the Frequency Divider:
            self.dBcpHzf0_DIV       = -160 # -145 [dBc/Hz] Flat noise
            self.DIV_fcross         = 10   # 90e3 [Hz]     Crossover point between 1/f noise and white noise

            # This is basically the input frequency of the divider: Has this name cos in the PLL simulation takes the refer
            self.DIV_freq = self.VCO_freq_expected/ self.Divide_N

            #============================#
            #   Sigma-Delat MMODULATOR   #
            #============================#
            self.SDM_order = 3            
            self.frac_width = 12
            self.dither_enable = False
            self.dither_width = 1
            self.ditherShapping = False  # Dither Shapping is a first order derivator
            self.HK_a = 0               # If 0 it operates as a standard MASH
            self.dither_seed = 0xFA14

            self.fracPart = self.Divide_N - int(self.Divide_N)
            self.frac_alpha = int(self.fracPart * (1 << self.frac_width))        # Pass it to fixed-point bit vector
            print(f"Fractional Part: {self.fracPart}")

    class config(object):
        def __init__(self, param):
            self.param = param


# ===================  Local Test Bench  =================== #
if __name__ == "__main__":
    from multipath_model_cppll.common.helpers.driver import driver
    from multipath_model_cppll.common.helpers.write_data_to_file_am import *

    import os
    import numpy as np
    import matplotlib.pyplot as plt

    cfg   = config(parameters())
    param = cfg.param

    SIMULATION_CYCLES = 100_000

    # Oversampling factor used only for spectrum visualization
    SPECTRUM_OVERSAMPLE = 10

    file_name = "SDM_model_tb"

    # Open the CSV file where the clock edges time-stamps will be saved
    vco_fid = open(file_name + ".csv", 'w')

    # Storage for SDM output samples
    sdm_samples = []
    sdm_acc = []

    @block
    def MASH_DIV_tb():

        # VCO Output Signals:
        w_VCO_clkp = Signal(bool(0))
        w_VCO_clkn = Signal(bool(0))

        w_DIV_clkp = Signal(bool(0))
        w_DIV_clkn = Signal(bool(0))

        # VCO Control Voltage
        w_Vctrl = Signal(float(0.0))

        w_MASH_out = Signal(int(0))
        w_first_acumm = Signal(int(0))

        w_N = Signal(int(param.Divide_N))

        # AUX:

        w_valid = Signal(bool(0))

        @always_comb
        def SDM_DivRatio():
            w_N.next = int(param.Divide_N) + w_MASH_out

        # Frequency modulation freq. [Hz]
        FM_freq = 0
        FM_period = 1 / FM_freq if FM_freq else 0
        FM_sampling_period = int((FM_period / 50) * param.TIME_UNIT)

        @instance
        def FM_modulation():
            while FM_freq:
                yield delay(FM_sampling_period)
                t_now_sec = now() / param.TIME_UNIT
                w_Vctrl.next = 0.1 * np.sin(2 * np.pi * FM_freq * t_now_sec)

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

        w_alpha = Signal(intbv(param.frac_alpha)[param.frac_width:])
        w_MASH_en = Signal(bool(0))
        inst_mash_modulatr = mash_modulator(cfg                 = cfg,
                                    i_clk               = w_DIV_clkp,
                                    i_rst               = False,                                    # synchronous reset (active=??)
                                    i_ce                = True,                                     # clock enable (1 => update on this clk)
                                    i_alpha             = w_alpha,                              # fractional input (Signal(intbv)[frac_width:])
                                    o_valid             = w_MASH_en,
                                    o_y                 = w_MASH_out)  

        # Capture SDM output once per modulator update
        @always(w_DIV_clkp.posedge)
        def capture_sdm():
            sdm_samples.append(int(w_MASH_out))

        # define instance : driver
        inst_driver = driver(
            i_clk=w_DIV_clkp,
            i_SIMULATION_CYCLES=SIMULATION_CYCLES
        )

        # function : write data
        # brief    : write data to csv file
        write_data_to_file_am_inst = write_data_to_file_am(
            i_lop_RF=w_DIV_clkp,
            enable=True,
            dco_fid=vco_fid
        )

        return instances()

    @block
    def MASH_stats_tb():

        # VCO Output Signals:
        w_CLKp = Signal(bool(0))
        w_CLKn = Signal(bool(0))

        w_MASH_out = Signal(int(0))
        w_first_acumm = Signal(int(0))

        w_quantz_error = Signal(float(0))
        w_integrator_out = Signal(float(0))
        w_integrator_stored = Signal(float(0))

        # AUX:
        w_valid = Signal(bool(0))

        w_alpha_float = param.frac_alpha / (1 << param.frac_width)

        # define instance : Voltage Controlled Oscillator
        inst_VCO = vco_model(
            cfg=cfg,
            noiseEn=False,
            i_Vctrl= float(0.0),
            o_lop=w_CLKp,
            o_lon=w_CLKp
        )


        w_alpha = Signal(intbv(param.frac_alpha)[param.frac_width:])
        w_MASH_en = Signal(bool(0))
        inst_mash_modulatr = mash_modulator(cfg         = cfg,
                                    i_clk               = w_CLKp,
                                    i_rst               = False,                                    # synchronous reset (active=??)
                                    i_ce                = True,                                     # clock enable (1 => update on this clk)
                                    i_alpha             = w_alpha,                              # fractional input (Signal(intbv)[frac_width:])
                                    o_valid             = w_MASH_en,
                                    o_y                 = w_MASH_out)      

        # Capture SDM output once per modulator update
        @always(w_CLKp.posedge)
        def capture_sdm():
            sdm_samples.append(int(w_MASH_out))

            w_integrator_stored.next = w_integrator_out
            sdm_acc.append(float(w_integrator_out))

        @always_comb
        def error_logic():
            w_quantz_error.next = w_alpha_float - w_MASH_out

        @always_comb
        def integrator_logic():   
            w_integrator_out.next = w_quantz_error + w_integrator_stored

        # define instance : driver
        inst_driver = driver(
            i_clk=w_CLKp,
            i_SIMULATION_CYCLES=SIMULATION_CYCLES
        )

        return instances()

    if TB == "MASH_COUNTER":

        # Avoid repeatedly generating vcd file
        if os.path.exists(file_name + ".vcd"):
            os.remove(file_name + ".vcd")

        tb = MASH_DIV_tb()

        traceSignals.timescale = '1as'
        traceSignals.name = file_name
        tb.config_sim(trace=True)

        tb.run_sim()

        # Closing the CSV registring file:
        vco_fid.flush()
        vco_fid.close()

        # =========================================================================
        # Spectral Analysis
        # =========================================================================

        sdm = np.asarray(sdm_samples, dtype=float)

        if len(sdm) < 1024:
            raise RuntimeError("Not enough SDM samples collected for FFT analysis.")

        print(f"Simulated Fract: {np.mean(sdm)}")
        

        # -------------------------------------------------------------------------
        # Oversample the SDM output for visualization (Zero-Order Hold expansion)
        # Each SDM output sample is repeated SPECTRUM_OVERSAMPLE times.
        # -------------------------------------------------------------------------
        sdm_os = np.repeat(sdm, SPECTRUM_OVERSAMPLE)

        # Integrated SDM output (accumulator/integral)
        sdm_integrated = np.cumsum(sdm_os)
        sdm_integrated -= np.mean(sdm_integrated)

        # -------------------------------------------------------------------------
        # FFT helper
        # -------------------------------------------------------------------------
        def compute_spectrum(x):
            window = np.hanning(len(x))
            xw = x * window

            spec = np.fft.rfft(xw)
            mag = np.abs(spec)

            mag /= np.max(mag)
            mag_db = 20 * np.log10(np.maximum(mag, 1e-15))

            # Frequency normalized to modulator clock rate.
            # Because of oversampling, Nyquist = Fs_mod * OSR / 2.
            freq = np.fft.rfftfreq(len(x), d=1.0 / SPECTRUM_OVERSAMPLE)

            return freq, mag_db

        freq_sdm, spec_sdm = compute_spectrum(sdm_os - np.mean(sdm_os))
        freq_int, spec_int = compute_spectrum(sdm_integrated)

        # -------------------------------------------------------------------------
        # Time-domain plots
        # -------------------------------------------------------------------------
        plt.figure(figsize=(12, 8))

        plt.subplot(2, 1, 1)
        plt.plot(sdm[:500])
        plt.title("SDM Output")
        plt.grid(True)

        plt.subplot(2, 1, 2)
        plt.plot(np.cumsum(sdm[:500]))
        plt.title("Integrated SDM Output")
        plt.grid(True)

        plt.tight_layout()

        # -------------------------------------------------------------------------
        # Frequency-domain plots
        # -------------------------------------------------------------------------
        plt.figure(figsize=(12, 8))

        plt.subplot(2, 1, 1)
        plt.semilogx(freq_sdm, spec_sdm)
        plt.title(
            f"SDM Output Spectrum (Oversampling x{SPECTRUM_OVERSAMPLE})"
        )
        plt.ylabel("Magnitude [dBFS]")
        plt.xlabel("Frequency [Bins @ Fs_mod]")
        plt.grid(True)

        plt.subplot(2, 1, 2)
        plt.semilogx(freq_int, spec_int)
        plt.title(
            f"Integrated SDM Output Spectrum (Oversampling x{SPECTRUM_OVERSAMPLE})"
        )
        plt.ylabel("Magnitude [dBFS]")
        plt.xlabel("Frequency [Bins @ Fs_mod]")
        plt.grid(True)

        plt.tight_layout()
        plt.show()
        

    elif TB == "MASH_STATS":
        # Avoid repeatedly generating vcd file
        if os.path.exists(file_name + ".vcd"):
            os.remove(file_name + ".vcd")

        tb = MASH_stats_tb()

        traceSignals.timescale = '1as'
        traceSignals.name = file_name
        tb.config_sim(trace=True)

        tb.run_sim()

        sdm_samples= np.asarray(sdm_samples, dtype=float)
        #sdm_acc = np.asarray(sdm_acc, dtype=float)

        if len(sdm_samples) < 1024:
            raise RuntimeError("Not enough SDM samples collected for FFT analysis.")

        print(f"Simulated SDM MEAN: {np.mean(sdm_samples)}")
        print(f"Simulated SDM STD: {np.std(sdm_samples)}")

        print(f"Simulated Quantization-Error MEAN: {np.mean(sdm_acc)}")
        print(f"Simulated Quantization-Error STD:  {np.std(sdm_acc)}")

        
        plt.plot(sdm_samples)
        plt.show()
        plt.hist(sdm_samples, 5)
        plt.show()

        print(f'Max Value of Integrated SDM: {max(sdm_acc)}')
        print(f'Min Value of Integrated SDM: {min(sdm_acc)}')

        plt.plot(sdm_acc)
        plt.show()
        plt.hist(sdm_acc, 100)
        plt.show()