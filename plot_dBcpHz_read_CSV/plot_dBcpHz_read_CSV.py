from __future__ import print_function
from __future__ import division
from __future__ import unicode_literals

# numerical functions library
from builtins import str
from builtins import range
from past.utils import old_div
import numpy as np
import os
# plotting functions library
import matplotlib
#matplotlib.use('Agg') # Must be before importing matplotlib.pyplot or pylab!
import matplotlib.pyplot as plt

#from matplotlib import pyplot as plt
from matplotlib import rc, mlab
import argparse

from scipy.io import loadmat
from scipy.signal.windows import hann
from scipy.signal import find_peaks
from numpy.fft import fft

from scipy.signal import welch, get_window

rc('font', family='Sans')
si_symbols = u'yzafpnum kMGTPEZY'

chunk = 200000 # max number of elements that plot can handle (32bit limitation)


EPS = np.finfo(float).tiny  # ~2.2e-308
def dB20(x):
    return 20*np.log10(np.maximum(np.abs(x), EPS))
def dB10(x):
    return 10*np.log10(np.maximum(np.abs(x), EPS))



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

#======================================================================================================================================================
# Adrian:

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
    upper_freq_bands = [1.45e6, 100e6, 248e6, 6.25e9]
    jitter_fs  = []

    # Ensure freuquencies coincide with bins
    min_int_freq  = np.min(np.where(freq_bins  > lower_freq))                # Integration starting frequency = 10 KHz
    max_int_freq = np.max(np.where(freq_bins   < upper_freq_bands[1]))
    
    # Actual 100MHz integration Limit
    fmax = f[max_int_freq]
    fmin = f[min_int_freq]

    # Spur Analisys
    Fref = 250e6
    delta_f = 500e3

    peaks, props = find_peaks(L_dbc_hz, prominence=15)

    spur_power = []
    spur_freqs = []
    for peak_idx in peaks:
        spur_power.append(L_dbc_hz[peak_idx])
        spur_freqs.append(freqs[peak_idx])


    frac_spurs_L  = []
    frac_spurs_f = []
    ref_spurs_L  = []
    ref_spurs_f = []
    for i in range(len(spur_freqs)):
        if spur_power[i] < 200:
            pass

        freq_ratio = spur_freqs[i] / Fref
        if (abs(freq_ratio - round(freq_ratio)) < 1e-2) and spur_freqs[i] > 0.95*Fref:
            # The spur is reference:
            ref_spurs_L.append(spur_power[i])
            ref_spurs_f.append(spur_freqs[i])
        else:
            # The spur is fractional:
            frac_spurs_L.append(spur_power[i])
            frac_spurs_f.append(spur_freqs[i])

    def sort_spurs_by_power(spur_power, spur_freqs):
        spur_power = np.array(spur_power)
        spur_freqs = np.array(spur_freqs)

        # Descending power order
        idx = np.argsort(spur_power)[::-1]

        return spur_power[idx], spur_freqs[idx]

    sorted_ref_L, sorted_ref_f = sort_spurs_by_power(ref_spurs_L, ref_spurs_f)
    sorted_ref_L = sorted_ref_L[0:5]
    sorted_ref_f = sorted_ref_f[0:5]
    sorted_frac_L, sorted_frac_f = sort_spurs_by_power(frac_spurs_L, frac_spurs_f)
    sorted_frac_L = sorted_frac_L[0:7]
    sorted_frac_f = sorted_frac_f[0:7]

    for i in range(len(sorted_frac_f)//2):
    # Fractional Spur Integration
        min_int_Frac_Spurfreq  = np.min(np.where(freqs  > sorted_frac_f[i]))                # Integration starting frequency = 10 KHz
        max_int_Frac_Spurfreq = np.max(np.where(freqs   < sorted_frac_f[i]))

        jitter_fSpur = rms_jitter_L(f0 = avg_freq, f = freqs[min_int_Frac_Spurfreq-4:max_int_Frac_Spurfreq+ 4], L = L_dbc_hz[min_int_Frac_Spurfreq-4:max_int_Frac_Spurfreq  + 4])
        fSpurLevel = dB10( ((2*3.141592*avg_freq*jitter_fSpur)**2)/2 )

        print("")
        print(f"FRAC Spur Frequency: {to_eng(sorted_frac_f[i], 'Hz')}")
        print(f"FRAC Spur Level: {fSpurLevel:.2f} [dBc]")

    if len(sorted_frac_f):
        min_int_Frac_Spurfreq  = np.min(np.where(freqs  > sorted_frac_f[0]))                # Integration starting frequency = 10 KHz
        max_int_Frac_Spurfreq = np.max(np.where(freqs   < sorted_frac_f[0]))

        jitter_fSpur = rms_jitter_L(f0 = avg_freq, f = freqs[min_int_Frac_Spurfreq-4:max_int_Frac_Spurfreq+ 4], L = L_dbc_hz[min_int_Frac_Spurfreq-4:max_int_Frac_Spurfreq  + 4])
        fSpurLevel = dB10( ((2*3.141592*avg_freq*jitter_fSpur)**2)/2 )

    if len(sorted_ref_f):
        # Reference Spur Integration
        min_int_REF_Spurfreq  = np.min(np.where(freqs  > sorted_ref_f[0]))                # Integration starting frequency = 10 KHz
        max_int_REF_Spurfreq = np.max(np.where(freqs   < sorted_ref_f[0]))

        jitter_fSpur = rms_jitter_L(f0 = avg_freq, f = freqs[min_int_REF_Spurfreq-4:max_int_REF_Spurfreq+ 4], L = L_dbc_hz[min_int_REF_Spurfreq-4:max_int_REF_Spurfreq  + 4])
        rSpurLevel = dB10( ((2*3.141592*avg_freq*jitter_fSpur)**2)/2 )

        print("")
        print(f"REF Spur Frequency: {to_eng(sorted_ref_f[0], 'Hz')}")
        print(f"REF Spur Level: {rSpurLevel:.2f} [dBc]")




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

    plt.axvline(x=fmax)
    plt.axvline(x=fmin)

    if len(sorted_frac_f):
        # Spur Plotting
        plt.scatter(sorted_frac_f, sorted_frac_L, label="Fractional Spurs", color = "red")
        plt.text(sorted_frac_f[0], sorted_frac_L[0] + 2.5, str(f"{fSpurLevel:.2f}"), fontsize=12)

    if len(sorted_ref_f):
        plt.scatter(sorted_ref_f, sorted_ref_L, label="Reference Spurs", color = "purple")
        plt.text(sorted_ref_f[0], sorted_ref_L[0] + 2.5, str(f"{rSpurLevel:.2f}"), fontsize=12)

    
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

def plot_phase_noise_windows(
    phase_err,
    avg_freq,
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
        ("No Windowing" ,  10),
        ("Kaiser"       ,  10),
        ("Hann"         ,  10)]

    # --- Compute Welch PSDs ---
    curves = []
    for label, K in configs:
        
        # Choose window size: Affects Window resolution
        nperseg = 2 ** (int(np.ceil(np.log2(len(phase_err) / 4))) - 1)
        # Number of P-Welch Windows:
        nwind = K

        n = len(phase_err)
        step = int(np.floor((n - nperseg) / (nwind - 1)))

        noverlap = nperseg - step

        if label == "No Windowing":
            w = get_window('boxcar', nperseg, fftbins=True)                # No Windowing      (Best frequency resolution)
        elif label == "Kaiser":
            # --- window config (Kaiser) ---
            kaiser_beta = 0.1102 * max(side_lobe_suppression - 8.7, 0.0)
            w = get_window(('kaiser', kaiser_beta), nperseg, fftbins=True)        # Kaiser Window     (Legacy from Imec-Netherlands team)
        elif label == "Hann":
            w = get_window('hann', nperseg, fftbins=True)                   # Hann window       (Only window able to capture noise profiles steepter than -20dB/dec)
        else:
            print("Not reconized windowing function")

        f, Sphi = welch(phase_err,
                        fs=avg_freq,
                        window=w,
                        nperseg=nperseg,
                        noverlap=noverlap,
                        detrend=False,                           # detrend='constant' can mess up very low freq. phase noise -> Do not detrend the spectrum
                        return_onesided=True,
                        scaling='density',
                        average='median',)                            # averge = 'meadian'/'mean' | median might be better for spurs?
        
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
    _, freq_bins, _, Sphi_avg10, _ = curves[1]

    if len(freq_bins) < 2:
        raise ValueError("Welch produced too few bins for integration.")
    
    # --- Plot ---
    plt.figure()
    colors = ['red', 'blue', 'green', 'orange']
    for (label, f, Ldbc, _, _), c in zip(curves, colors):
        # Skip DC bin for plotting
        if len(f) > 1:
            plt.semilogx(f[1:], Ldbc[1:], color=c, label=label)
        else:
            plt.semilogx(f, Ldbc, color=c, label=label)

    # Compute time-domain RMS jitter for IPN-like title
    sigma_t = np.sqrt(np.mean((phase_err / (2.0 * np.pi * avg_freq))**2))
    IPN_jitter = 20.0 * np.log10(max(sigma_t * avg_freq * 2.0 * np.pi, EPS))

    # Title & labels

    title = f'IPN: {IPN_jitter:.2f} dB, resolution: {to_eng(rbw, "Hz")}, Number of Windows: {K}'
    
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

def plot_phase_noise_custom(
    phase_err,
    avg_freq,
    save_no_plot=False,
    save_plot_name="",
):
    # Averrage Period:
    T_id = 1/avg_freq
    
    # Choose window size: Affects Window resolution
    npsd = 2 ** (int(np.ceil(np.log2(len(phase_err) / 4))) - 1)

    Fpsd = 1.0 / (npsd * T_id)
    freqs = np.arange(0, Fpsd * (np.floor(npsd / 2)), Fpsd)
    df = freqs[1] - freqs[0]

    # Number of P-Welch Windows:
    nwind = 10

    w = hann(npsd, sym=False)
    #w = np.ones(npsd)
    U2 = np.sum(w**2)

    I = np.zeros(npsd)
    n = len(phase_err)

    step = int(np.floor((n - npsd) / (nwind - 1)))

    overlap_percent = int((1 - (step/npsd)) * 100)
    print(f'Overlap: {overlap_percent} %')

    for k in range(nwind):
        start = 0 + step * k
        stop = start + npsd
        xtmp = phase_err[start:stop]
        v = xtmp * w
        I += np.abs(fft(v, npsd))**2

    PHN = I / (nwind * U2 / T_id)
    PHN = PHN[:int(np.floor(npsd / 2))]

    L_dB = 10*np.log10(PHN)

    lower_freq = 10e3
    upper_freq_bands = [10e6, 100e6, 250e6]
    jitter_fs  = []

    for freq_upperBand in upper_freq_bands:
        
        min_int_freq  = np.min(np.where(freqs  > lower_freq))                # Integration starting frequency = 10 KHz

        max_int_freq = np.max(np.where(freqs < freq_upperBand))

        jitter_tmp  = np.sqrt(2 * np.sum(PHN[min_int_freq:max_int_freq  + 1]) * 10 * df) / avg_freq / 2 / np.pi * 1e15

        jitter_fs.append(jitter_tmp)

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
    if len(freqs) > 1:
        plt.semilogx(freqs[1:], L_dB[1:], color='red', label='avg='+str(nwind))
    else:
        plt.semilogx(freqs, L_dB, color='red', label='avg='+str(nwind))

    plt.grid(True, which='both')
    plt.xlabel('Frequency [Hz]')
    plt.ylabel('Phase noise L(f) [dBc/Hz]')
    plt.title(
        f'Custom P.Welch Phase Noise, '
        f'Resolution: {to_eng(df, "Hz")}'
    )
    plt.legend()
    plt.draw()

    if save_no_plot:
        plt.savefig('phasenoise_MATLAB' + save_plot_name + '.png',
                    bbox_inches='tight')
        plt.close()
        print('Saved phasenoise_MATLAB' + save_plot_name + '.png')

        
#========================================================================================================================================================


def plot_dBcpHz_read_CSV(file_name, plots='time phasenoise time phasenoise phasenoise_windows portrait spectrum', file_path='.', skip_time=0, time_resolution=1e-18, side_lobe_suppression=50, save_no_plot=False, save_plot_name = ""):
    '''plot phase error, power spectral density and phase portrait '''

    def kw(M):
        '''define kaiser window with sufficient side-lobe suppression'''
        beta = 0.1102 * (side_lobe_suppression - 8.7) # sidelobe suppression in dB
        return np.kaiser(len(M), beta)
  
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
    #last_ix    = np.argmax(time_stamps >= 362e-6)
    #print(f"Last IX: {last_ix}")
    #time_stamps = time_stamps[start_ix:last_ix]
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
#     time_domain c2c_jitter calculation
#==============================================================================
    Jitter_RMS = np.sqrt( np.mean( (old_div(phase_err,(2*np.pi*avg_freq)))**2) ) # sqrt( avg( (phase_err / 2pi*freq_avg)^2 ) )
    IPN_jitter = 20*np.log10(Jitter_RMS*avg_freq*2*np.pi)
    print("Time Domain Analisys: ")
    print("RMS jitter: %f fs" % (1.0e15*Jitter_RMS))
    print("IPN jitter: %f dB" % (IPN_jitter))


#==============================================================================
# time domain plots
#==============================================================================
    if 'time' in plots.split():
        plt.figure()
        e = int(np.floor(np.log10(abs(time_stamps[-1]))//3)) # exponent
        if -8 <= e <= +8: # si symbol range is 1e-24 ... 1e+24
            si_symbol = si_symbols[e+8].strip()
        else:
            e = 0
            si_symbol=''

        plt.plot(time_stamps[1:]*1000.0**-e, phase_err * 180.0/np.pi, label='Phase err')
        plt.grid('on')
        plt.xlabel(u'Time [{s}s]'.format(s=si_symbol))
        plt.ylabel('Phase [degrees]')
        fmt  = u'Frequency: {f}, RMS jitter: {jdeg}/{jsec}'
        title=fmt.format(f=to_eng(avg_freq, unit='Hz'),
                         jdeg=to_eng(Jitter_RMS*360.0/avg_period, u'deg'),
                         jsec=to_eng(Jitter_RMS, u's'))
        plt.title(title)
        plt.draw()

        if save_no_plot:
            plt.savefig('time'+save_plot_name+'.png', bbox_inches='tight')
            plt.close()
            print('Saved time'+save_plot_name+'.png')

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

    # Uses again scipy P.Welch method, but sweeps the windowing function
    if 'phasenoise_windows' in plots.split():
        plot_phase_noise_windows(
            phase_err=phase_err,
            avg_freq=avg_freq,
            side_lobe_suppression=side_lobe_suppression,
            save_no_plot=save_no_plot,
            save_plot_name=save_plot_name
        )

    # Uses a custom implentation of the P.Welch method
    if 'phasenoise_custom' in plots.split():
        plot_phase_noise_custom(
            phase_err=phase_err,
            avg_freq=avg_freq,
            save_no_plot=save_no_plot,
            save_plot_name=save_plot_name
        )



#==============================================================================
#  phase portrait
#==============================================================================
    if 'portrait' in plots.split():
        plt.figure()

        # normalise to sigma, will result in square plot (round clouds)
        # x axis shows phase_err, y axis the frequency = diff(phase_err)
        diff_phase_err = np.diff(phase_err) # in radians
        sigma_diff = np.std(diff_phase_err)
        sigma_int  = np.std(phase_err[1:])
        peak_diff  = np.max(np.abs(diff_phase_err))
        peak_int   = np.max(np.abs(phase_err))
        scale      = max(old_div(peak_int,sigma_int), old_div(peak_diff,sigma_diff))*180.0/np.pi

        # make two plots (second with lines) will be usefull in different scenarios
#        for fmtr, sp in [('.', 121), ('-o', 122)]: # two plots; second one with symbols and connection lines
        for fmtr, sp in [('.', 111)]: # single plot (no connection lines)
            plt.subplot(sp)
            start_ix = 0
            # divide into chunks of 200000 elements (32 bit limitation)
            while start_ix < len(diff_phase_err):
                stop_ix = min(start_ix + chunk, len(diff_phase_err))
                x =      phase_err[start_ix:stop_ix]
                y = diff_phase_err[start_ix:stop_ix]
                plt.plot(old_div(x*180,np.pi), y*180.0/np.pi, fmtr, color='blue')
                start_ix = stop_ix
            plt.grid()
            plt.title('Phase Protrait')
            plt.ylabel('Differential Phase [degrees]')
            plt.xlabel('Absolute Phase [degrees]')
            plt.ylim(-scale*sigma_diff, scale*sigma_diff)
            plt.xlim(-scale*sigma_int,  scale*sigma_int)

            plt.draw()

        if save_no_plot:
            plt.savefig('portrait'+save_plot_name+'.png', bbox_inches='tight')
            plt.close()
            print('Saved portrait'+save_plot_name+'.png')

        del x, y, diff_phase_err # free memory

    if 'spectrum' in plots.split():
        plt.figure()
        M = len(phase_err)
        eM = max(int(np.log2(M)) - 8, 0) # max 8 1's
        MM = (M >> eM) << eM
        # compute spectrum
        mag, freq = mlab.magnitude_spectrum(old_div(phase_err[0:MM],MM), Fs=avg_freq, window=kw, sides='twosided')
        rbw = freq[2]- freq[1]
        plt.plot(freq, dB20(mag), color='red')
        plt.title(u'Spectrum, resolution bandwidth: {rbw}'.format(rbw=to_eng(rbw,u'Hz')))

        plt.ylabel('power [dBc]')
        plt.xlabel('Frequency [Hz]')
        #plt.ylim(-180, -40)        
        plt.grid('on')
        plt.draw()

        if save_no_plot:
            plt.savefig('spectrum'+save_plot_name+'.png', bbox_inches='tight')
            plt.close()
            print('Saved spectrum'+save_plot_name+'.png')
        else:
            plt.show()
            print()

    return
# mpfb_cppll_pseudoDEM-True_enRequantizer-True_CP_sigma_rel-0.0
# mpfb_cppll_pseudoDEM-True_CP_sigma_rel-0.0
if __name__ == '__main__':
    #-- Command line argument parsing --------------------------------------------------------------
    parser = argparse.ArgumentParser() # jitter_delay_tb.csv # 
    parser.add_argument('-f', '--filename'  , default= "mpfb_cppll_multpfb_order-8_SDM_order-1.csv",# "MASH111_1.45MHz_MPFB_OFF.csv", #"mpfb_cppll.csv" , ".csv",#,#"t_1F_spectrum.mat"
                                              help   ='Timestamp file name (CSV format).')
    parser.add_argument('-s', '--skip_time' , default="10e-6",# 0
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

