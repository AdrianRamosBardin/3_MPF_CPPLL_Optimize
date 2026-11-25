from __future__ import print_function
from __future__ import division
from __future__ import unicode_literals

# numerical functions library
from builtins import str
from builtins import range
from past.utils import old_div
import numpy as np
from scipy.special import comb
from scipy.signal import fftconvolve
import os
from math import pi, sqrt, sin

# plotting functions library
import matplotlib.pyplot as plt

#from matplotlib import pyplot as plt
from matplotlib import rc
import argparse

from scipy.io import loadmat
import numpy as np

from scipy.signal import welch, get_window

rc('font', family='Sans')
si_symbols = u'yzafpnum kMGTPEZY'

chunk = 200000 # max number of elements that plot can handle (32bit limitation)

EPS = np.finfo(float).tiny  # ~2.2e-308
def dB20(x):
    return 20*np.log10(np.maximum(np.abs(x), EPS))
def dB10(x):
    return 10*np.log10(np.maximum(np.abs(x), EPS))

# Import simulation parameters from parameters.py
import sys
import pathlib
current_path = pathlib.Path().resolve() # C:\Users\ramos100\OneDrive - imec\PLLs\1_Integer_CPPLL
current_path = pathlib.Path(current_path).as_posix()
import_path = current_path + "/multipath_model_cppll/config"
sys.path.insert(1, import_path)
from parameters import parameters
from config import config

cfg   = config(parameters())
param = cfg.param

#NoiseSource = ['REF', 'VCO', 'FLT', 'SDM']         # WORKING

NoiseSource = ['SDM']         # WORKING

#NoiseSource = ['CP']          # PENDING !
#NoiseSource = ['PFD']         # PENDING !

SkipTime = "50e-6"

Cp = param.Cp
Cz = param.Cz
Rz = param.Rz
K_vco = (2*pi) * param.kVCO # 25 MHZ/V
N = int(param.Divide_N)
Ip = ( param.Inom_up + param.Inom_dwn ) / 2
Kd = Ip/(2*pi)
Fref = param.REF_freq

Tvco = 1/(N*Fref)
tau_p = Rz * ((Cp*Cz)/(Cp+Cz))
tau_z = Rz * Cz

sigma_up_Amps  = param.sigma_i_up
sigma_dwn_Amps = param.sigma_i_dwn

if param.Inom_up > param.Inom_dwn:  # Net missmatch current is positive
    sigma_on_Amps = sigma_dwn_Amps
else:
    sigma_on_Amps = sigma_up_Amps

print(f"Sigma ON is : {sigma_on_Amps} [A]")


def Gc_func(freq_in):
    omega_c_sqrd = (K_vco * Ip)/(2*pi * N * Cp)
    tau2 = Rz * Cz
    b = 1 + (Cz/Cp)

    s = 2 * np.pi * freq_in * (1.0j)

    Gc_val = (omega_c_sqrd / (s*s)) * ((s+(1/tau2))/(s+(b/tau2)))
    return Gc_val

def Svco(freq_in):
    Sphi = ( 10**(param.VCO_noise_floor/10) ) * 2
    sigma =  sqrt( Sphi * (param.VCO_1F2_crossover**2) / (param.VCO_freq_expected**3) )

    return ((sigma**2) * (param.VCO_freq_expected**3))/ (freq_in**2)

def Sfilter(freq_in): # Loop Filter Noise refered to the output
    sigma_V2Hz = 4 * param.k_B * param.TEMP_K * Rz

    s = 2 * np.pi * freq_in * (1.0j)

    Sv_out = sigma_V2Hz * (np.absolute( 1 / (1+(tau_p*s)) )**2) * (np.absolute(K_vco/s)**2)

    return Sv_out

def Sref(freq_in):
    Sphi = ( 10**(param.REF_noise_floor/10) ) * 2
    sigma =  sqrt( Sphi * (param.REF_1F2_crossover**2) / (param.REF_freq**3) )

    return ((sigma**2) * (param.REF_freq**3))/ (freq_in**2)

def Scp(freq_in):
    onTime = param.expectedTon

    sigma_on_Amps_eff = sigma_on_Amps * sqrt( onTime / param.REF_period_expected)
    #print(f"Sigma PULSE_EFF: {sigma_on_Amps_eff} [A]")

    sigma_ms_Aamps = sqrt( (sigma_up_Amps**2) + (sigma_dwn_Amps**2) )
    #print(f"Sigma MISSMATCH: {sigma_ms_Aamps} [A]")

    sigma_ms_Aamps_eff = sigma_ms_Aamps * sqrt( ( param.PFD_prop_delay + param.rstDelay ) / param.REF_period_expected )
    #print(f"Sigma MISSMATCH EFFECTIVE: {sigma_ms_Aamps_eff} [A]")

    sigma_tot_Aamps_eff = sqrt( (sigma_on_Amps_eff**2) + (sigma_ms_Aamps_eff**2) )

    #print(f"Expected STD DEV: {sigma_tot_Aamps_eff} [A]")

    power_current_density = (sigma_tot_Aamps_eff**2) / (param.sampleNoise_CP_Freq/2) # [A^2 / Hz]

    return power_current_density

def H_ref_to_out(freq, Gc, f_ref, K=N):
    freq = np.atleast_1d(freq).astype(float)

    # Numerator
    G_main = Gc(freq)

    # Denominator: 1 + sum over aliased copies
    alias_sum = np.zeros_like(G_main, dtype=complex)

    for k in range(-K, K + 1):
        alias_sum += Gc(freq - k * f_ref)

    H = G_main / (1.0 + alias_sum)

    return H

def H_cont(freq, Gc):
    return ( Gc(freq)/(1+Gc(freq)) )

def S_to_smpled_VCO(freq, S_cont, f_ref, K=N):
    freq = np.atleast_1d(freq).astype(float)

    # Denominator: 1 + sum over aliased copies
    alias_sum = np.zeros_like(freq, dtype=complex)

    for k in range(-K, K + 1):
        if k != 0:
            alias_sum += S_cont(freq - k * f_ref)

    return alias_sum

def S_to_smpled_REF(freq, S_cont, f_ref, K=N):
    freq = np.atleast_1d(freq).astype(float)

    # Denominator: 1 + sum over aliased copies
    alias_sum = np.zeros_like(freq, dtype=complex)

    for k in range(-K, K + 1):
        alias_sum += S_cont(freq - k * f_ref)

    return alias_sum

def to_eng(x, unit='F', digits=4, space=True):
    '''
    convert to engineering notation
    space: if set the output will be spaced in 3 digit groups
    digits: number of digits to be printed , 0 for all
    '''
    if abs(x) < 1e-99:
        e       = 0  # exponent
        m       = x
        digits  = 0
    else:
        e       = int(np.floor(old_div(np.log10(abs(x)),3)))  # exponent
        m       = old_div(x,1000.0**e)                          # mantissa
        idigits = int(np.ceil(np.log10(abs(m))))     # integer digits

    si_symbols = u'yzafpnum kMGTPEZY'

    if digits > 0:
        s = str(round(m,max(0, digits - idigits)))
    else:
        s = str(m)

    if space:
        i_part,f_part = s.split('.')
        ss= [f_part[ix:ix+3] for ix in range(0, len(f_part), 3)]
        s = i_part + '.' + ' '.join(ss)

    if -8 <= e <= +8: # si symbol range is 1e-24 ... 1e+24
        si_symbol = si_symbols[e+8].strip()
        if unit: # print si symbol with unit e.g. 3.7 [GHz]
            s = s+u' [{sym}{unit}]'.format(sym=si_symbol, unit=unit)
        else: # print si symbol with number e.g. 3.7G
            s = s + si_symbol
    else: # outside of si symbol range
        s = s + u'e{x:+}'.format(x=e*3)

    return s


def rms_jitter_L(f0, f, L):
        A = 0.0

        for i in range(len(f) - 1):
            flower = f[i]
            fupper = f[i + 1]
            Llower = L[i]
            Lupper = L[i + 1]

            # slope per decade (linear fit in log-log)
            m = (Lupper - Llower) / (10.0 * np.log10(fupper / flower))
            #print(m)

            A += (
                10.0 ** (Llower / 10.0)
                / (m + 1.0)
                * flower
                * ((fupper / flower) ** (m + 1.0) - 1.0)
            )

        J = np.sqrt(2.0 * A) / (2.0 * np.pi * f0)
        return J

def plot_phase_noise_pwelch(
    phase_err,
    avg_freq,
    window = 'Hann',
    side_lobe_suppression=50,
    save_no_plot=False,
    save_plot_name="",
    ):

    # --- small helpers (self-contained) ---
    EPS = np.finfo(float).tiny
    def dB10(x): return 10.0 * np.log10(np.maximum(np.asarray(x), EPS))

    def to_eng(x, unit='Hz'):
        # short engineering formatter for titles; avoids dependency on outer to_eng
        if x == 0 or not np.isfinite(x):
            return f"0 [{unit}]"
        e3 = int(np.floor(np.log10(abs(x)) // 3))
        m  = x / (1000.0 ** e3)
        si = "yzafpnum kMGTPEZY"
        if -8 <= e3 <= 8:
            sym = si[e3 + 8].strip()
            return f"{m:.3g} [{sym}{unit}]"
        else:
            return f"{m:.3g}e{e3*3:+} [{unit}]"

    M = len(phase_err)
    if M < 4:
        raise ValueError("phase_err is too short for Welch PSD.")

    configs = [
        ("avg=2",    2),     # ~2 segment
        ("avg=10",  10),     # ~10 segments
        ("avg=100", 100)     # ~100 segments

    ]

    # --- Compute Welch PSDs ---
    curves = []
    for label, K in configs:
        
        # Choose window size: Affects Window resolution
        # I choose a power of 2 to accelerate FFT
        nperseg = 2 ** (int(np.ceil(np.log2(len(phase_err) / 4))) - 1)

        # Number of P-Welch Windows:
        nwind = K

        n = len(phase_err)
        step = int(np.floor((n - nperseg) / (nwind - 1)))

        noverlap = nperseg - step

        if window == "No Windowing":
            w = get_window('boxcar', nperseg, fftbins=True)                # No Windowing      (Best frequency resolution)
        elif window == "Kaisser":
            # --- window config (Kaiser) ---
            kaiser_beta = 0.1102 * max(side_lobe_suppression - 8.7, 0.0)
            w = get_window(('kaiser', kaiser_beta), nperseg, fftbins=True)        # Kaiser Window     (Legacy from Imec-Netherlands team)
        elif window == "Hann":
            w = get_window('hann', nperseg, fftbins=True)                   # Hann window       (Only window able to capture noise profiles steepter than -20dB/dec)
        else:
            print("Not reconized windowing function: " + window)

        f, Sphi = welch(phase_err,
                        fs=avg_freq,
                        window=w,
                        nperseg=nperseg,
                        noverlap=noverlap,
                        detrend= False,#'constant',                                  # This can mess up very low freq. phase noise -> Do not detrend the spectrum
                        return_onesided=True,
                        scaling='density',
                        average='mean',)
        
        # SSB phase noise L(f):
        Sphi = Sphi/2                   
        L_dbc_hz = dB10(Sphi)

        curves.append( (label, f, L_dbc_hz, Sphi, nperseg) )

    # --- RBW (bin spacing) for the first curve (for title) ---
    NoAverage_PSD = curves[0]       # Pick any PWelch spectrum
    freqs = NoAverage_PSD[1]        # Extract array with frequency bins

    if len(freqs) >= 2:                             # Fail-proof test
        rbw = freqs[1] - freqs[0]
    else:
        rbw = avg_freq / max(curves[0][4], 1)       # In case of not having enough samples: rbw = avg_freq/nperseg



    # --- Integrate jitter over requested bands using the *middle* trace (approx ~10 averages) ---
    _, freq_bins, Lf_avg10, Sphi_avg10, _ = curves[1]

    if len(freq_bins) < 2:
        raise ValueError("Welch produced too few bins for integration.")
    
    df10 = freq_bins[1] - freq_bins[0]      # Freq. bin size [Hz]
    
    lower_freq = 10e3
    upper_freq_bands = [10e6, 100e6, 250e6]
    jitter_fs  = []

    # Ensure freuquencies coincide with bins
    min_int_freq  = np.min(np.where(freq_bins  > lower_freq))                # Integration starting frequency = 10 KHz
    max_int_freq = np.max(np.where(freq_bins   < upper_freq_bands[1]))
    
    # Actual 100MHz integration Limit
    fmax = f[max_int_freq]
    fmin = f[min_int_freq]

    for freq_upperBand in upper_freq_bands:
        
        min_int_freq  = np.min(np.where(freq_bins  > lower_freq))                # Integration starting frequency = 10 KHz
        max_int_freq = np.max(np.where(freq_bins < freq_upperBand))


        jitter = rms_jitter_L(f0 = avg_freq, f = freq_bins[min_int_freq:max_int_freq  + 1], L = Lf_avg10[min_int_freq:max_int_freq  + 1])

        # Old deprecated linear jitter estimator:
        #jitter_tmp  = np.sqrt(2 * np.sum(Sphi_avg10[min_int_freq:max_int_freq  + 1]) * 10 * df10) / avg_freq / 2 / np.pi * 1e15

        jitter_fs.append(jitter * 1e15)

    # --- Print jitter results in fs (Now in the Freq. Domain) ---
    print()
    print("Frequency Domain Analisys: ")

    for jitter, freq_upperBand in zip(jitter_fs, upper_freq_bands):
        if np.isfinite(jitter):
            print(f'Jitter_freq {int(lower_freq/1e3)}KHz-{int(freq_upperBand/1e6)}MHz: {jitter:.3f} fs')
        else:
            print(f'Jitter_freq_{jitter}: N/A (band outside PSD range)')
    
    
    # --- Plot ---
    plt.figure()
    colors = ['red', 'blue', 'green', 'orange']
    for (label, f, Ldbc, _, _), c in zip(curves, colors):
        # Skip DC bin for plotting
        if len(f) > 1:
            plt.semilogx(f[1:], Ldbc[1:], color=c, label=label)
        else:
            plt.semilogx(f, Ldbc, color=c, label=label)

    
    ####### TEMP #######
    
    H = H_ref_to_out(freq= f, Gc= Gc_func, f_ref= Fref)
    #plt.semilogx(f, dB20(H)-120, color='blue', linestyle='dashed', linewidth=2, label='H_TF')
    #plt.semilogx(f, dB20( H * param.Divide_N/Kd ), color='blue', linestyle='dashed', linewidth=2, label='H_TF') 

    # REFERENCE
    if "SDM" in NoiseSource:
        
        def Ssdm_func_Perott(fin):
            SDM_freq = param.REF_freq/1
            S_linear = (((2*np.pi)**2) / (12 * SDM_freq * param.Divide_N)) * ( (2*np.sin(np.pi*(fin/SDM_freq)))**(2*(param.SDM_order - 1)) )

            
            S_mod = 100 / (fin**2)
            S_mod = 0

            #C = 1/25

            #S_linear = C * (np.pi**2) * ((np.sin(np.pi*(fin/param.REF_freq)))**2) * (((2**(param.SDM_order - 1))**4)/((param.Divide_N**2)*param.REF_freq))

            return S_linear + S_mod
        
        S_sdm_perot = S_to_smpled_VCO(freq= f, S_cont= Ssdm_func_Perott, f_ref= Fref)

        spec = []
        for frec in f:
            spec.append(Ssdm_func_Perott(frec))     

        Ssdm_out = ((np.absolute(H)**2) * (S_sdm_perot) )
        
        # Lout_lin = (((2*np.pi)**2) / (12 * param.REF_freq * (param.Divide_N**2))) * ( (2*np.sin(np.pi*(f/param.REF_freq)))**(2*(param.SDM_order - 1)) ) * (np.absolute(H)**2) * (param.Divide_N**2)
        # Ssdm_out = ((np.absolute(H)**2) * Lout_lin )


        plt.semilogx(f, dB10(Ssdm_out/2), color='black', linestyle='dashed', linewidth=2, label='SMD Model')
        #plt.semilogx(f, dB10(S_sdm_perot/2), color='orange', linestyle='dashed', linewidth=2, label='Folded, Non Filt')
        #plt.semilogx(f, dB10(np.array(spec)/2), color='purple', linestyle='dashed', linewidth=2, label='Non FOlded')
    
    # REFERENCE
    if "REF" in NoiseSource:
    
        Sref_sampled = S_to_smpled_REF(freq= f, S_cont= Sref, f_ref= Fref)
        Sref_out = (param.Divide_N**2) * ((np.absolute(H)**2) * Sref_sampled )
        Lref_out_dBcHz = dB10( Sref_out/2 )

        Sref_arr = []
        for freq in f:
            Sref_arr.append(Sref(freq))

        plt.semilogx(f, Lref_out_dBcHz, color='black', linestyle='dashed', linewidth=2, label='D.T. Math REF')
        #plt.semilogx(f, dB10(Sref_sampled/2), color='purple', linestyle='dashed', linewidth=2, label='Sref_sampled_math')
        #plt.semilogx(f, dB10(Sref_arr)-3, color='orange', linestyle='dashed', linewidth=2, label='White Noise')
    
    
    # VCO
    if "VCO" in NoiseSource:
        Svco_sampled = S_to_smpled_VCO(freq= freqs, S_cont= Svco, f_ref= Fref)

        Svco_out_inband = (np.absolute(H)**2) * Svco_sampled
        Svco_out_outband = (np.absolute(1-H)**2) * Svco(freqs)

        Svco_out = Svco_out_inband  + Svco_out_outband

        Lvco_out_dBcHz = dB10(Svco_out/2)

        plt.semilogx(f, Lvco_out_dBcHz, color='black', linestyle='dashed', linewidth=2, label='D.T. Model VCO')
        #plt.semilogx(f, dB10(Svco_out_inband/2), color='orange', linestyle='dashed', linewidth=2, label='Inband')
        #plt.semilogx(f, dB10(Svco_out_outband/2), color='purple', linestyle='dashed', linewidth=2, label='Outband')



        Svco_arr = []
        Svco_out_cont = []
        for f_i in f:
            svco_internal = Svco(f_i)
            Svco_arr.append(svco_internal)
            one_Hcont_magsqred =( np.absolute(1 - H_cont(Gc= Gc_func, freq= f_i)) )**2
            Svco_out_cont.append( svco_internal * one_Hcont_magsqred )

        #plt.semilogx(f, dB10(Svco_arr)-3, color='orange', linestyle='dashed', linewidth=2, label='White Noise')
        plt.semilogx(f, dB10(np.array(Svco_out_cont)/2), color='blue', linestyle='dashed', linewidth=2, label='C.T.')



    if "VCO_REF" in NoiseSource:
    
        Sref_sampled = S_to_smpled_REF(freq= f, S_cont= Sref, f_ref= Fref)
        Sref_out = (param.Divide_N**2) * ((np.absolute(H)**2) * Sref_sampled )
        Lref_out_dBcHz = dB10( Sref_out/2 )

        Sref_arr = []
        for freq in f:
            Sref_arr.append(Sref(freq))

        #plt.semilogx(f, Lref_out_dBcHz, color='black', linestyle='dashed', linewidth=2, label='D.T. Math REF')

        Svco_sampled = S_to_smpled_VCO(freq= freqs, S_cont= Svco, f_ref= Fref)

        Svco_out_inband = (np.absolute(H)**2) * Svco_sampled
        Svco_out_outband = (np.absolute(1-H)**2) * Svco(freqs)

        Svco_out = Svco_out_inband  + Svco_out_outband

        Lvco_out_dBcHz = dB10(Svco_out/2)

        #plt.semilogx(f, Lvco_out_dBcHz, color='black', linestyle='dashed', linewidth=2, label='D.T. Model VCO')
        #plt.semilogx(f, dB10(Svco_out_inband/2), color='orange', linestyle='dashed', linewidth=2, label='Inband')
        #plt.semilogx(f, dB10(Svco_out_outband/2), color='purple', linestyle='dashed', linewidth=2, label='Outband')



        Svco_arr = []
        Svco_out_cont = []
        for f_i in f:
            svco_internal = Svco(f_i)
            Svco_arr.append(svco_internal)
            one_Hcont_magsqred =( np.absolute(1 - H_cont(Gc= Gc_func, freq= f_i)) )**2
            Svco_out_cont.append( svco_internal * one_Hcont_magsqred )

        #plt.semilogx(f, dB10(Svco_arr)-3, color='orange', linestyle='dashed', linewidth=2, label='White Noise')
        #plt.semilogx(f, dB10(np.array(Svco_out_cont)/2), color='blue', linestyle='dashed', linewidth=2, label='C.T.')

        S_tot = Svco_out_cont + Sref_out
        L_tot = dB10(S_tot / 2)
        plt.semilogx(f, L_tot, color='blue', linestyle='dashed', linewidth=2, label='D.T.')

    # FILTER
    if "FLT" in NoiseSource:

        Sfilt_sampled = S_to_smpled_VCO(freq= freqs, S_cont= Sfilter, f_ref= Fref)
        Sfilt_out_inband = (np.absolute(H)**2) * Sfilt_sampled
        Sfilt_out_outband = (np.absolute(1-H)**2) * Sfilter(freqs)
        Sfilt_out = Sfilt_out_inband + Sfilt_out_outband


        Sfilt_arr = []
        for freq in freqs:
            Sfilt_arr.append(Sfilter(freq))

        #plt.semilogx(freqs, dB10(Sfilt_sampled/2), color = 'orange')
        #plt.semilogx(freqs, dB10(np.array(Sfilt_arr)/2), color = 'purple', linestyle='dashed', linewidth=2, label='Open Loop FLT')
        plt.semilogx(freqs, dB10(np.array(Sfilt_out)/2), color = 'black', linestyle='dashed', linewidth=2, label='Close Loop FLT')
        #plt.semilogx(freqs, dB10(Sfilt_out/2), color = 'red')
    

    # CHARGE PUMP
    if "CP" in NoiseSource:
        Scp_arr = []
        for freq in f:
            Scp_arr.append(Scp(freq))

        #S_cp_sampled = S_to_smpled_REF(freq= f, S_cont= Scp, f_ref= Fref)
        

        #Lcp_out_dBcHz = dB10( Scp_arr * H * param.Divide_N/Kd * 0.5 )
        Lcp_out_dBcHz = dB10( np.array(Scp_arr) * (np.absolute(H)**2) * (np.absolute(param.Divide_N/Kd)**2) * 0.5 )

        plt.semilogx(f, Lcp_out_dBcHz, color='black', linestyle='dashed', linewidth=2, label='D.T. Math')
        #plt.semilogx(f, dB10(Scp_arr), color='orange', linestyle='dashed', linewidth=2, label='CP Out. Pow. Dens.')
        
        #lt.semilogx(f, dB10(Sref_sampled/2), color='purple', linestyle='dashed', linewidth=2, label='Sref_sampled_math')
        #plt.semilogx(f, dB10(Sref_arr)-3, color='orange', linestyle='dashed', linewidth=2, label='White Noise')


    ####################
    
    

    plt.axvline(x=fmax)
    plt.axvline(x=fmin)

    # Compute time-domain RMS jitter for IPN-like title
    sigma_t = np.sqrt(np.mean((phase_err / (2.0 * np.pi * avg_freq))**2))
    IPN_jitter = 20.0 * np.log10(max(sigma_t * avg_freq * 2.0 * np.pi, EPS))

    delta_jitter = (sigma_t*1e15) - jitter_fs[2]
    jitter_relative_err = abs(delta_jitter)/(sigma_t*1e15)
    if jitter_relative_err > 0.2:
        print('Warning! Time Domain and Freq. Domain jitter missmatch')

    # Title & labels
    jitter_10_100_str = to_eng(jitter_fs[1] * 1e-15, 's')  # back to seconds for formatting
    fmax = min(f[-1], 100e6)
    fmin = max(f[0], 10e3)
    title = f'IPN: {IPN_jitter:.2f} dB, resolution: {to_eng(rbw, "Hz")}, Jitter ({to_eng(fmin, "Hz")} - {to_eng(fmax, "Hz")}): {jitter_10_100_str}, Window: '+ window +f', Freq: {to_eng(avg_freq, "Hz")}'
    
    plt.title(title)
    plt.grid(True, which='both')
    plt.ylabel('Phase noise L(f) [dBc/Hz]')
    plt.xlabel('Frequency [Hz]')
    plt.legend()
    plt.draw()

    if save_no_plot:
        plt.savefig('phasenoise' + save_plot_name + '.png', bbox_inches='tight')
        plt.close()
        print('Saved phasenoise' + save_plot_name + '.png')


def plot_dBcpHz_read_CSV(file_name, plots= 'phasenoise', file_path='.', skip_time=0, time_resolution=1e-18, side_lobe_suppression=50, save_no_plot=False, save_plot_name = ""):
 
    #check if *.csv or *.tim file
    print('file name is: ')
    print(file_name)
    time_stamps = None
    if file_name[-3:] == 'csv': 
        print('read csv file')
        # read data
        time_stamps = np.loadtxt(file_name, delimiter=',', usecols=(0,), comments='#', skiprows=0)
    elif file_name[-3:] =='tim':
        # open file for custom read of tim files
        print('read tim file')
        infile  = open(file_name, 'r')

        lines = infile.readlines()
        # gauge size of lines
        end_of_lines = np.size(lines)
        skip_lines = 15
        end_of_lines_even = int( np.floor((end_of_lines-skip_lines)/2))
        # the two is needed to take only one of the edges (rising or falling)
        time_stamps = np.zeros(end_of_lines_even)
        iterate = 0
        for m in range(skip_lines,end_of_lines_even*2+skip_lines,2):
            time_stamps[iterate] = lines[m].split(' ')[-2]
            iterate = iterate + 1

    elif file_name[-3:] =='mat':
        print('read MATLAB file')
        mat = loadmat(file_name)
        matlab = { 't': mat['t'].flatten() }

        t = matlab['t']
        time_stamps = np.asarray(t).flatten() * 1e18
    else:
        print('unknown filetype')
            
    # convert to time (default resolution is in femto seconds)
    # unwrap is needed because verilog has 2**32 limit for integers
    #time_stamps = time_resolution * np.unwrap(time_stamps, discont=2.0**32)
    time_stamps = time_resolution * time_stamps

    # chop of the first part where time < skip_time
    start_ix    = np.argmax(time_stamps >= skip_time)
    time_stamps = time_stamps[start_ix:]

    # differentiate to find period times
    period_times  = np.diff(time_stamps)
    avg_period    = np.mean(period_times)
    avg_freq      = 1.0/avg_period
    print(f"Average frequency: {to_eng(x= avg_freq, unit="Hz",digits =8)}")
    # cycle to cycle jitter: c2c_jitter (period time difference from one cycle to avg)
    c2c_jitter      = period_times - avg_period
    c2c_jitter     -= np.mean(c2c_jitter) # remove residual DC error
    del period_times # free memory

    # phase error
    phase_err      = old_div(2*np.pi,avg_period) *np.cumsum(c2c_jitter)
    # remove trendline
    z = np.polyfit(list(range(len(phase_err))), phase_err, 1)
    p = np.poly1d(z)
    phase_err     -=  p(list(range(len(phase_err))))
    phase_err     -= np.mean(phase_err)  # remove residual DC error

    del c2c_jitter # free memory

#==============================================================================
# time_domain c2c_jitter calculation
#==============================================================================
    Jitter_RMS = np.sqrt( np.mean( (old_div(phase_err,(2*np.pi*avg_freq)))**2) ) # sqrt( avg( (phase_err / 2pi*freq_avg)^2 ) )
    IPN_jitter = 20*np.log10(Jitter_RMS*avg_freq*2*np.pi)
    print("Time Domain Analisys: ")
    print("RMS jitter: %f fs" % (1.0e15*Jitter_RMS))
    print("IPN jitter: %f dB" % (IPN_jitter))

#==============================================================================
# frequency domain
#==============================================================================
# NEW Adrian: New method fpr PSD estimation

    # Standard Method: Uses scipy P.Welch method
    if 'phasenoise' in plots.split():
        plot_phase_noise_pwelch(
            phase_err=phase_err,
            window= 'Hann',
            avg_freq=avg_freq,
            save_no_plot=save_no_plot,
            save_plot_name=save_plot_name
        )
    plt.show()

    return


if __name__ == '__main__':
    #-- Command line argument parsing --------------------------------------------------------------
    parser = argparse.ArgumentParser() # jitter_delay_tb.csv # 
    parser.add_argument('-f', '--filename'  , default= "mpfb_cppll.csv",
                                              help   ='Timestamp file name (CSV format).')
    parser.add_argument('-s', '--skip_time' , default= SkipTime,# 0
                                              help   ="Initial skip time.")
    parser.add_argument('-n', '--no_plot'   , action='store_true',
                                              help  ="If specifed, the plots are not generated.")
    parser.add_argument('-p', '--save_no_plot' , action='store_true',
                                                 help  ="Save the plot instead of showing them.")
    parser.add_argument('-np', '--save_plot_name' , default = "")    

    args = parser.parse_args()

    fileDir = os.path.dirname(os.path.realpath('__file__'))
    # print fileDir
    file_name = os.path.abspath(os.path.realpath(args.filename))
    skip_time = float(args.skip_time)
    print("Input file: %s" % (file_name))
    print("Start time: %f us\n" % (1.0e9*skip_time))

    if args.no_plot == 1:
        res = plot_dBcpHz_read_CSV(file_name, plots='', skip_time = skip_time)
    else:
        if args.save_no_plot == 1:
            res = plot_dBcpHz_read_CSV(file_name, skip_time = skip_time, save_no_plot=True, save_plot_name = args.save_plot_name)
        else:
            res = plot_dBcpHz_read_CSV(file_name, skip_time = skip_time)