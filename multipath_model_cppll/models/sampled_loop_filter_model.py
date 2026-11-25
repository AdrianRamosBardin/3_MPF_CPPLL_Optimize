from myhdl import *
from math import exp, sqrt
import math
def expm(A):                               # lazy: scipy only needed by the old state-space filter
    from scipy.linalg import expm as _expm
    return _expm(A)
import numpy as np

try:
    from integer_model_cppll.common.helpers.noise import noise
except ImportError:
    from common.helpers.noise import noise

if __name__ == "__main__":              # Modules used in the test bench
    import matplotlib.pyplot as plt
    from matplotlib import rc, mlab
    from scipy.stats import norm
    from scipy.signal import welch
    import numpy as np
    import random

    from math import isfinite, pi

    rc('font', family='Sans')

    noise_array_measure = []

    #PLOT = 'HIST'
    #PLOT = 'PSD'
    PLOT = 'IMPULSE'
    #PLOT = 'TRANS_FUNC'

# IMPORTANT: Testbench is incomplete but model is working

# Model of a discrete Type-II Filter: Cz+Rz || Cp

@block
def loop_filter_model_swtchd_dynmic(cfg,
                                    noiseEn,
                                    i_updt,
                                    i_switch,
                                    i_current_input,
                                    o_voltage_output,):

    param = cfg.param

    noiseSource  = noise(param.noise_seed_FLT,  pinkNrows = param.pinkNrows)
    sigma_v = sqrt( (4.0 * param.k_B * param.TEMP_K * param.Rz) * (param.SampleNoise_FLTR_Freq / 2.0) )

    # --- Internal states ---
    w_vo = Signal(float(0.0))   # v_o (output node voltage)
    w_vc = Signal(float(0.0))   # v_c (voltage across Cz)
    w_vs = Signal(float(0.0))   # v_s (voltage across Cs)

    i_np1 = Signal(float(0.0))

    last_time_as = Signal(int(0))
    have_dt = Signal(bool(0))   # becomes True after the first post-reset edge

    v_noise_sig = Signal(float(0.0))
    v_noise_out_sig = Signal(float(0.0))

    prev_switch = Signal(bool(0))

    # --- Parameters (SI units) ---
    Rz = float(cfg.param.Rz)
    Cz = float(cfg.param.Cz)
    Cp = float(cfg.param.Cp)
    Cs = float(cfg.param.Cs)

    # Precompute time constants (for speed & clarity)
    tau1 = Rz * Cz            # time constant of v_c sub-ODE
    tau2 = Rz * Cp            # time constant of v_o sub-ODE
    tau3 = Rz * (Cp+Cs)       # time constant of ON switch sub-ODE

    tau_noise = Rz * ((Cp*Cz)/(Cp+Cz))
    k2_noise = exp(-param.VCO_period_expected/tau_noise)
    k1_noise = 1 - k2_noise

    # Basic sanity
    if (Rz <= 0.0) or (Cz <= 0.0) or (Cp <= 0.0):
        raise ValueError("Rz, Cz, Cp must be positive real numbers.")

    MONITORS = getattr(param, "debug_monitors", False)

    # Noise process only exists when noise is on (v_noise_out_sig stays 0.0 otherwise)
    if noiseEn and (cfg.param.TEMP_K > 0):
        @always(i_updt.posedge)
        def updateNoise():
            # Only update Noise with i_updt signal as is more or less constant in frequency, this gives an expected noise bandwidth
            v_noise = sigma_v * noiseSource.whiteNoiseGenerator()
            if MONITORS:
                v_noise_sig.next = v_noise          # debug / .vcd only
            if __name__ == "__main__":
                noise_array_measure.append(v_noise)

            # Difference Equation (First Order LPF)
            v_noise_out  = (k1_noise * v_noise) + (k2_noise * v_noise_out_sig)

            # Commit and save for next iteration: There is a lower bound to prevent the asymptotic behaviour
            v_noise_out_sig.next  = v_noise_out

    # Internal state kept in Python variables instead of Signals (nobody else reads them and every
    # Signal assignment costs a kernel update). Semantics are those of the former Signals: the
    # values read during an activation are the ones committed by the previous activation.
    #     [vo, vc, vs, i_prev, last_time_as, have_dt, prev_switch]
    st = [0.0, 0.0, 0.0, 0.0, 0, False, False]
    TIME_UNIT = float(cfg.param.TIME_UNIT)
    Voffset = float(param.Voffset)          # numpy.float64 -> float (np scalars must not reach Signal arithmetic)

    @always(i_updt.posedge, i_current_input, i_switch.posedge, i_switch.negedge)
    def update():
        # Measure simulator time at this edge (in sim units, typically fs)
        now_as = now()
        vo_n, vc_n, vs_n, i_prev, last_time_as, have_dt, prev_switch = st

        if not have_dt:
            # First edge after reset release: initialize timestamp, skip update
            st[4] = int(now_as)
            st[5] = True
            # Keep outputs consistent with current state
            o_voltage_output.next = float(vo_n)
        else:
            # Compute Δt in seconds
            dt_as = int(now_as - int(last_time_as))
            if dt_as <= 0:
                dt_as = 1  # ensure positive (>= 1 sim unit)

            T = float(dt_as) / TIME_UNIT  # seconds

            # Compute exponentials with simple numeric guards
            # (cap arguments to avoid underflow issues in exp())
            x1 = T / tau1
            x2 = T / tau2
            x3 = T / tau3
            if x1 > 60.0:   # exp(-60) ~ 8.8e-27 -> effectively zero
                a1 = 0.0
            elif x1 < 0.0:
                a1 = 1.0
            else:
                a1 = exp(-x1)

            if x2 > 60.0:
                a2 = 0.0
            elif x2 < 0.0:
                a2 = 1.0
            else:
                a2 = exp(-x2)

            if x3 > 60.0:
                a3 = 0.0
            elif x3 < 0.0:
                a3 = 1.0
            else:
                a3 = exp(-x3)

            i_n = float(i_current_input)
            sw = i_switch._val

            if sw == True:
                # No current is gonna enter the filter at this point -> We can ignore it

                # 1) Compute initial output voltage (Condition setted only when switch closed event)
                switch_rise = (not prev_switch) and sw
                if switch_rise:
                    vo_n = ((Cs*vs_n) + (Cp*vo_n)) / (Cs+Cp)

                # 2) Exact update for v_c with v_o held at vo_n
                vc_np1 = vo_n + (vc_n - vo_n) * a1

                # 3) Exact update for v_o with i_n and vc_np1 held
                vo_np1 = (a3 * vo_n) + (1.0 - a3) * vc_np1

                # 4) Set sample voltage and output voltage to be the same
                vs_np1 = vo_np1

            else:
                if Voffset != 0.0:
                    switch_fall = prev_switch and (not sw)
                else:
                    switch_fall = False

                if switch_fall:
                    vs_np1 = Voffset
                else:
                    # 1) Integrate the current that flowed during the last interval into Cs
                    vs_np1 = vs_n + (i_prev * T)/Cs

                # 2) Exact update for v_c with v_o held at vo_n
                vc_np1 = vo_n + (vc_n - vo_n) * a1

                # 3) Exact update for v_o with i_n and vc_np1 held
                vo_np1 = (a2 * vo_n) + (1.0 - a2) * vc_np1

            # Commit
            st[0] = vo_np1
            st[1] = vc_np1
            st[2] = vs_np1
            st[3] = i_n
            st[4] = int(now_as)
            st[6] = sw
            o_voltage_output.next = vo_np1 + v_noise_out_sig


    return instances()

# OLD Implementaiton using State-Space soluction method: Contains errors and its much slower that the 'exact dynamic'

@block
def loop_filter_model_state_space_exact (cfg,
                                        noiseEn,
                                        i_updt,
                                        i_current_input,
                                        o_voltage_output):

    param = cfg.param

    noiseSource  = noise(param.noise_seed_FLT,  pinkNrows = param.pinkNrows)
    sigma_v = sqrt( (4.0 * param.k_B * param.TEMP_K * param.Rz) * (param.SampleNoise_FLTR_Freq / 2.0) )

    # --- Parameters ---
    Rz = float(param.Rz)
    Cz = float(param.Cz)
    Cp = float(param.Cp)
    R_leak = float(param.R_leak)

    alpha = 1.0 / (Rz * Cz)
    beta  = 1.0 / (Rz * Cp)
    gamma = 1.0 / (R_leak * Cp)

    # --- Continuous-time matrices ---
    A = np.array([
        [-alpha,        alpha],
        [ beta, -(beta + gamma)]
    ], dtype=float)

    B = np.array([
        [1.0 / Cz],
        [1.0 / Cp]
    ], dtype=float)

    # --- States ---
    w_vc = Signal(float(0.0))
    w_vo = Signal(float(0.0))
    current_input_last = Signal(float(0.0))

    v_noise_sig = Signal(float(0.0))

    last_time = Signal(int(0))

    gama_tst1 = Signal(float(0))
    gama_tst2 = Signal(float(0))
    gama_u = Signal(float(0))

    @always(i_updt.posedge)
    def updateNoise(): 
        # Only update Noise with i_updt signal as is more or less constant in frequency, this gives an expected noise bandwidth
        if noiseEn and (param.TEMP_K > 0):
            
            v_noise = sigma_v * noiseSource.whiteNoiseGenerator()
            if MONITORS:
                v_noise_sig.next = v_noise          # debug / .vcd only
        else:
            v_noise = 0.0
    

    @always(i_current_input, i_updt.posedge)
    def update():

        now_as = now()
        dt_units = now_as - last_time
        if dt_units <= 0:
            dt_units = 1

        last_time.next = now_as
        T = float(dt_units) / float(param.TIME_UNIT)

        # --- Build augmented matrix ---
        M = np.zeros((3, 3), dtype=float)
        M[0:2, 0:2] = A
        M[0:2, 2:3] = B

        # --- Matrix exponential ---
        EM = expm(M * T)

        # Extract Φ and Γ
        Phi = EM[0:2, 0:2]
        Gamma = EM[0:2, 2:3]

        # --- Current state ---
        x = np.array([
            float(w_vc + v_noise_sig),
            float(w_vo)
        ])
        current_input_last.next = i_current_input
        u = float(current_input_last)

        # --- State update ---
        x_next = Phi @ x + Gamma.flatten() * u

        gama_tst1.next = Gamma.flatten()[0]
        gama_tst2.next = Gamma.flatten()[1]
        gama_u.next = Gamma.flatten()[1] * u

        w_vc.next = float(x_next[0])
        w_vo.next = float(x_next[1])
        o_voltage_output.next = float(x_next[1])

    return instances()



# ===================  Local configuration and parameters  =================== #
if __name__ == "__main__":
    class parameters(object):
        # Parameters are always specified in SI units
        def __init__(self):

            # Simulation time resolution: Attoseconds
            self.TIME_UNIT = 1e18
            self.pinkNrows = 32

            #=================#
            #   LOOP FILTER   #
            #=================#

            self.Rz= 13.538e3        # [Ohms]
            self.Cz= 44e-12        # [Farads]
            self.Cp= 3e-12       # [Farads]

            self.Rp = 5e6

            self.noise_seed_FLT = 926

            self.SampleNoise_FLTR_Freq = 10e9 #self.VCO_freq_expected       # [Hz]

            self.k_B = 1.38e-23
            self.TEMP_K = 300

    class config(object):
        def __init__(self, param):
            self.param = param






from myhdl import *
from math import exp

if __name__ == "__main__":

    cfg   = config(parameters())
    param = cfg.param

    # Variables used in testbench:
    SAMP_T_AS = (1/param.SampleNoise_FLTR_Freq) * param.TIME_UNIT

    times_as = []           # Time Stamps for plotting
    i_in     = []           # Input Current for plotting
    v_out    = []           # Output Voltage for plotting

    # --- Simple clock generator with optional phase offset ---
    @block
    def clock_gen(clk, period_as=SAMP_T_AS, phase_offset_as=0):
        """Toggles 'clk' with the given period in femtoseconds."""
        @instance
        def driver():
            # Optional initial phase offset (one-time)
            if phase_offset_as > 0:
                yield delay(int(phase_offset_as))
            while True:
                
                period_as = SAMP_T_AS           # Nominal period in sim time units
                sigma_as  = int(0.00001 * period_as) 

                delay_val = int(round(random.gauss(period_as, sigma_as)))

                                      
                yield delay(max(0, int(delay_val/2)))
                clk.next = not clk
        return driver

    #========== Testbench with capture & plotting ==========
    @block
    def tb_loop_filter_model():
        # Clocks / Reset
        i_updt    = Signal(bool(0))
        i_rst_an = ResetSignal(0, active=0, isasync=True)  # active-low async reset

        i_noiseEn = Signal(bool(PLOT == 'HIST' or PLOT == 'PSD'))

        # Signals
        i_current_input  = Signal(float(0.0))
        o_voltage_output = Signal(float(0.0))

        # DUT
        dut = loop_filter_model_exact_dynamic(cfg, i_noiseEn , i_updt, i_current_input, o_voltage_output)

        # Clock
        main_clk = clock_gen(i_updt, period_as=SAMP_T_AS, phase_offset_as=0)

        # Reset: hold for a few cycles
        @instance
        def rst_driver():
            i_rst_an.next = 0  # assert reset
            for _ in range(50):
                yield i_updt.posedge
            i_rst_an.next = 1  # deassert
            yield i_updt.posedge

        # Impulse stimulus: 1 cycle at 1.0 A
        @instance
        def stimulus():
            PULSES = 20_000
            while i_rst_an == i_rst_an.active:
                yield i_updt.posedge

            if PLOT == 'IMPULSE':
                PULSES = 2_000
                # 1ns 1A current pulse @ 75 ns
                yield delay(int(75e9))
                i_current_input.next = 1.0
                yield delay(int(1e9))
                i_current_input.next = 0.0

            if PLOT == 'TRANS_FUNC':
                PULSES = 2_000_000            

            # Observe for N cycles
            for _ in range(PULSES):
                yield i_updt.posedge

                if PLOT == 'TRANS_FUNC':
                    i_current_input.next = 0#cfg.noiseSource_FLT.whiteNoiseGenerator()

            raise StopSimulation

        # Sample on each posedge (discrete-time samples)
        @instance
        def sampler():
            while True:
                yield i_updt.posedge
                times_as.append(now())                # as
                i_in.append(float(i_current_input))   # A
                v_out.append(float(o_voltage_output)) # V

        return instances()
    
    
    # Clean old VCD if present
    import os
    if os.path.exists("tb_loop_filter_model.vcd"):
        os.remove("tb_loop_filter_model.vcd")

    tb = tb_loop_filter_model()
    traceSignals.timescale = '1as'
    traceSignals.name = "tb_loop_filter_model"
    tb.config_sim(trace=True)

    tb.run_sim()

    # ===== Plot after simulation completes =====

    def to_numpy_clean(lst): # Clean a bit in case of infinites...
        arr = np.array(lst, dtype=float)
        # guard against weird non-finite values in edge cases
        mask = np.isfinite(arr)
        return arr[mask]

    times_ns = to_numpy_clean([t * 1e-9 for t in times_as])

    # Rebind from global names created in TB scope
    try:
        times_ns = np.array([t * 1e-9 for t in times_as], dtype=float)
        i_in_arr = np.array(i_in, dtype=float)
        #v_out_arr = np.array(v_out, dtype=float)
    except NameError:
        print('Error: Could not revbind names')
        raise

    '''
    noise_sampling_freq = 1/ (SAMP_T_AS * 1e-18)
    expected_noise = sqrt((4.0 * param.k_B * cfg.param.TEMP_K * cfg.param.Rz) * (1.0 / (2.0 * (SAMP_T_AS * 1e-18))))

    print('Noise Sampling Freq:'+str("%.2f" % (noise_sampling_freq/1e9))+' GHz')
    print('Expected Sigma: ' + str(expected_noise*1e6) + ' uV')

    std_dev = np.std(noise_array_measure)
    std_dev_uV = std_dev * 1e6

    lin_power_density = (std_dev**2) / (param.fvco_desired/2)      # [V^2 / Hz]
    dB_power_density = 10*np.log10(lin_power_density)                   # [dBA / Hz]

    print('Noise Std. Dev. σ = ' + str(std_dev_uV) + ' uV')
    print('Current Noise Power: ' + str(std_dev**2) + ' V^2')
    print('Expected Noise Floor: '+ str(dB_power_density)+ ' dBV/Hz')
    '''
    if PLOT == 'HIST':
        print("=== Noise Signal Histogram Test ===")

        plt.hist(noise_array_measure, bins= 100, density = True)

        xmin, xmax = plt.xlim()
        x = np.linspace(xmin, xmax, 100)
        mu, std = norm.fit(noise_array_measure)
        p = norm.pdf(x, mu, std)
        plt.plot(x, p, 'r', linewidth=2, label=f"Gaussian Fit: σ: {std_dev_uV:.2f} uV")
        
        plt.xlabel("Voltage (V)")
        plt.ylabel("Probability Density [Counts in bin / Total counts]")

        plt.title('Histogram of Filter noise signal')
        plt.legend()

    if PLOT == 'PSD':
        print("=== Noise Power Spectral Density Test ===")

        Pxx, freqs = plt.psd(noise_array_measure, Fs = cfg.param.fvco_desired, label = 'V_Rz')      # Injected Voltage Rz spectrum
        plt.psd(v_out, Fs = cfg.param.fvco_desired, label = 'Vout')                             # Output Noise Voltage spectrum

        avg_obtained_power_density = 10*np.log10(np.average(Pxx))
        print('Obtained Noise Floor: '+ str(avg_obtained_power_density)+ ' dBV/Hz')

        plt.ylabel('Power Spectral Density [dBV/Hz]')
        plt.title('PSD of Loop Filter noise')
        plt.xscale('log')

        plt.axhline(dB_power_density, color="#d62728", ls="--", lw=2.0,label=f"Theory {dB_power_density:.2f} dBV$^2$/Hz")

        # We expect a first-order (-20dB/dec) because the noise current source sees Rz || (Cz ~ Cp)
        expected_tau = cfg.param.Rz * ((cfg.param.Cz * cfg.param.Cp)/(cfg.param.Cz + cfg.param.Cp))
        expected_cutoff = 1/(2*pi*expected_tau)
        print('Expected Cutoff Freq: ' +str(expected_cutoff/1e6)+ ' MHz')

        # I take the flat spectrum and apply the expected attenuation from the frequency response of the filter given the cutoff freq.
        output_Pxx_dB_expected = []
        for pxx, freq in zip(Pxx, freqs):
            att = 20 * np.log10(np.maximum(freq, expected_cutoff) / expected_cutoff)
            out_pxx_dB = 10*np.log10(pxx) - att
            output_Pxx_dB_expected.append(out_pxx_dB)

        plt.plot(freqs, output_Pxx_dB_expected, label = 'Expected Output Spectrum')         # Output Noise Voltage spectrum

        plt.legend()


    if PLOT == 'TRANS_FUNC':
        print("=== TRANSFER FUNCTION Test ===")

        Rz = float(cfg.param.Rz)
        Cz = float(cfg.param.Cz)
        Cp = float(cfg.param.Cp)

        tau = cfg.param.Rz * ((cfg.param.Cz * cfg.param.Cp)/(cfg.param.Cz + cfg.param.Cp))
        fp = 1/(2*pi*tau)
        fz = 1/(2*pi*Cz*Rz)

        H_0 = 1/ (Cp + Cz)
        
        # Use the entire record per segment to get ~1 kHz bins
        nperseg = len(v_out)/50    # or 2_000_000 explicitly
        noverlap = nperseg // 2  # will be reduced internally if only one segment fits

        v_out = np.asarray(v_out, dtype=float).ravel()
        
        f, Pxx = welch(
            v_out, 
            fs=cfg.param.SampleNoise_FLTR_Freq,
            window='hann',
            nperseg=nperseg,
            noverlap=noverlap,
            detrend='constant',
            scaling='density',      # PSD in V^2/Hz if x is volts
            average='mean',
            return_onesided=True
        )


        # Plot only the low-frequency region (e.g., up to 10 kHz)
        #mask = f <= 10_000

        Sxx = 10*np.log10(Pxx)

        lin_power_density = (1**2) / (cfg.param.SampleNoise_FLTR_Freq/2)      # [V^2 / Hz]
        dB_power_density = 10*np.log10(lin_power_density)

        Sxx = Sxx - dB_power_density

        H_s_dB = []

        for freq in f:
            w  = 2 * np.pi * freq
            wz = 2 * np.pi * float(fz)
            wp = 2 * np.pi * float(fp)

            jw = 1j * w
            H = np.empty_like(w, dtype=complex)

            is_dc = (w == 0)
            not_dc = ~is_dc

            # DC -> magnitude is infinite (integrator)
            H[is_dc] = np.inf + 0j

            # Non-DC points computed normally
            if np.any(not_dc):
                wnz = w[not_dc]
                jw_nz = 1j * wnz
                numerator   = (1 + jw_nz / wz)
                denominator = (jw_nz) * (1 + jw_nz / wp)
                H[not_dc] = H_0 * numerator / denominator

            mag = np.abs(H)

            H_s_dB.append(20*np.log10(mag))

        plt.plot(f, Sxx, label = "Simulated Trans. Func.")
        plt.plot(f, H_s_dB, label = "Analytical Trans. Func.")
        plt.xscale('log')


        #plt.semilogy(f[mask], Pxx[mask])
        plt.xlabel('Frequency (Hz)')
        plt.ylabel('|H(s)| [dB]')
        plt.title('Loop Filter Transfer-Function magnitude noise')
        plt.grid(True, alpha=0.3)

        plt.axvline(fz, color="#d62728", ls="--", lw=2.0,label=f"$f_z: $ {fz:.2f} Hz")
        plt.axvline(fp, color="#d62728", ls="--", lw=2.0,label=f"$f_p: $ {fp:.2f} Hz")


        plt.legend()



    elif PLOT == 'IMPULSE':
        print("=== Impulse Response Test ===")

        Rz = float(cfg.param.Rz)
        Cz = float(cfg.param.Cz)
        Cp = float(cfg.param.Cp)

        tau = cfg.param.Rz * ((cfg.param.Cz * cfg.param.Cp)/(cfg.param.Cz + cfg.param.Cp))

        fig, ax1 = plt.subplots(figsize=(9, 4.5))
        ax1.plot(times_ns, v_out_arr, label="Vout (V)", color="tab:blue", linewidth=4)
        ax1.set_xlabel("Time (ns)")
        ax1.set_ylabel("Vout (V)", color="tab:blue")
        ax1.tick_params(axis='y', labelcolor='tab:blue')
        ax1.grid(True, alpha=0.3)

        ax2 = ax1.twinx()
        h_impulse = []
        for t_us in times_ns:
            t = t_us * 1e-9
            exponent = (Cz/Cp) * np.exp(-t/tau)
            h_at_t = (1 + exponent) / (Cz + Cp)
            h_impulse.append(h_at_t)

        # Now h_impulse starts at 0s, we wanted to shift it to 75+1 ns (When the current pulse ends)
        # The Impulse response and the filter response will match if the (current pulse width = 1n) < (tau/10 = 2.5 ns)
            
        shift_index = 0
        for i in range(len(times_ns)):
            if times_ns[i] > 79.5:
                shift_index = i
                break

        arr = [0] * shift_index
        h_impulse = arr + h_impulse
        h_impulse = h_impulse[:int(len(times_ns))]


        ax2.plot(times_ns, h_impulse, label="Analitical_Vout (V)", color="tab:orange", linewidth=2, linestyle='--')
        ax2.get_yaxis().set_visible(False)

        # Overlay input as a stem-like plot on a second axis (scaled if needed)
        ax3 = ax1.twinx()
        # draw a stem: vertical lines for non-zero samples
        nonzero = np.nonzero(np.abs(i_in_arr) > 1e-15)[0]
        if nonzero.size > 0:
            ax3.vlines(times_ns[nonzero], 0, i_in_arr[nonzero], color="tab:red", alpha=0.7, linewidth=2)
        ax3.set_ylabel("I_in (A)", color="tab:red")
        ax3.tick_params(axis='y', labelcolor='tab:red')

        #print(max(v_out_arr))
        #print(max(h_impulse))

        
        if nonzero.size > 0:
            ax3.vlines(times_ns[nonzero], 0, i_in_arr[nonzero],
                    color="tab:red", alpha=0.7, linewidth=2, label="I_in (A)")

        # Build a combined legend from ax1, ax2, ax3
        handles1, labels1 = ax1.get_legend_handles_labels()
        handles2, labels2 = ax2.get_legend_handles_labels()
        handles3, labels3 = ax3.get_legend_handles_labels()

        all_handles = handles1 + handles2 + handles3
        all_labels  = labels1 + labels2 + labels3

        # Put the legend on ax1 (choose loc to taste)
        leg = ax1.legend(all_handles, all_labels, loc="upper right", frameon=True)

        plt.title("Type-II Loop Filter Impulse Response")

        fig.tight_layout()
        plt.savefig("impulse_response.png", dpi=150)
        

    plt.show()
