from __future__ import print_function
from __future__ import division
from __future__ import unicode_literals

NoiseSources = ["REF", "VCO", "CP", "DIV", "FLT", "PFD"]

NoiseSources = ["MASH","REF", "VCO", "CP", "DIV", "FLT", "PFD"]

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
from numpy.fft import fft

from scipy.signal import welch, get_window

rc('font', family='Sans')
si_symbols = u'yzafpnum kMGTPEZY'

chunk = 200000 # max number of elements that plot can handle (32bit limitation)
offset = 0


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
    nSource,
    phase_err,
    Nwind,
    avg_freq,
    window = 'Hann',
    side_lobe_suppression=50,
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
    
    # Choose window size: Affects Window resolution
    # I choose a power of 2 to accelerate FFT
    nperseg = 2 ** (int(np.ceil(np.log2(len(phase_err) / 4))) - 1)

    # Number of P-Welch Windows:
    nwind = Nwind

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

    freqs, Sphi = welch(phase_err,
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

    if len(freqs) >= 2:
        rbw = freqs[1] - freqs[0]
        print(f"Resolution BW: {to_eng(rbw, "Hz")}")


    if len(freqs) < 2:
        raise ValueError("Welch produced too few bins for integration.")
    
    lower_freq = 10e3
    middle_freq = 100e6
    upper_freq = 248e6

    # Ensure freuquencies coincide with bins
    min_int_freq  = np.min(np.where(freqs  > lower_freq))                # Integration starting frequency = 10 KHz
    mid_int_freq = np.max(np.where(freqs   < middle_freq))
    max_int_freq = np.max(np.where(freqs   < upper_freq))
    
    middle_freq = freqs[mid_int_freq]
    lower_freq = freqs[min_int_freq]

    jitter_integrated = rms_jitter_L(f0 = avg_freq, f = freqs[min_int_freq:mid_int_freq  + 1], L = L_dbc_hz[min_int_freq:mid_int_freq  + 1])
    jitter_integrated_full = rms_jitter_L(f0 = avg_freq, f = freqs[1:-1], L = L_dbc_hz[1:-1])

    jitter_integrated_middle = rms_jitter_L(f0 = avg_freq, f = freqs[mid_int_freq:max_int_freq  + 1], L = L_dbc_hz[mid_int_freq:max_int_freq  + 1])

    jitter_integrated_minmax = rms_jitter_L(f0 = avg_freq, f = freqs[min_int_freq:max_int_freq  + 1], L = L_dbc_hz[min_int_freq:max_int_freq  + 1])

    jitter_integrated_full_tst = rms_jitter_L(f0 = avg_freq, f = freqs[max_int_freq:-1], L = L_dbc_hz[max_int_freq:-1])

    # Spur Analysis:
    if nSource == "FULL":
        Fref = 250e6
        delta_f = 500e3
        spur_upFreq = Fref + (delta_f/2)
        spur_lwFreq = Fref - (delta_f/2)

        min_int_Spurfreq  = np.min(np.where(freqs  > spur_lwFreq))                # Integration starting frequency = 10 KHz
        max_int_Spurfreq = np.max(np.where(freqs   < spur_upFreq))

        jitter_Spurintegrated = rms_jitter_L(f0 = avg_freq, f = freqs[min_int_Spurfreq:max_int_Spurfreq  + 1], L = L_dbc_hz[min_int_Spurfreq:max_int_Spurfreq  + 1])

        SpurLevel = dB10( ((2*3.141592*avg_freq*jitter_Spurintegrated)**2)/2 )
        print(f"Spur Level: {SpurLevel} [dBc]")


    # Old deprecated linear jitter estimator:
    #jitter_tmp  = np.sqrt(2 * np.sum(Sphi_avg10[min_int_freq:max_int_freq  + 1]) * 10 * df10) / avg_freq / 2 / np.pi * 1e15


    # --- Print jitter results in fs (Now in the Freq. Domain) ---
    print("Frequency Domain Analisys: ")
    print(f'RMS jitter {int(lower_freq/1e3)}KHz-{int(middle_freq/1e6)}MHz: {to_eng(jitter_integrated, 's')}')
    print(f'RMS jitter {int(middle_freq/1e6)}MHz-{int(upper_freq/1e6)}MHz: {to_eng(jitter_integrated_middle, 's')}')
    print(f'RMS jitter {int(lower_freq/1e3)}kHz-{int(upper_freq/1e6)}MHz: {to_eng(jitter_integrated_minmax, 's')}')

    print(f'RMS jitter {int(freqs[1]/1e3)}KHz-{int(freqs[-1]/1e6)}MHz: {to_eng(jitter_integrated_full, 's')}')
    print(f'TEST RMS jitter {int(upper_freq/1e6)}MHz-{int(freqs[-1]/1e6)}MHz: {to_eng(jitter_integrated_full_tst, 's')}')


    


    plt.axvline(x= upper_freq)
    plt.axvline(x= lower_freq)

    # Compute time-domain RMS jitter for IPN-like title
    sigma_t = np.sqrt(np.mean((phase_err / (2.0 * np.pi * avg_freq))**2))
    IPN_jitter = 20.0 * np.log10(max(sigma_t * avg_freq * 2.0 * np.pi, EPS))

    # --- Plot ---
    label_str = rf'$ {nSource}: \sigma_{'t'}: {to_eng(jitter_integrated_minmax, 's')}  ({int(lower_freq/1e3)}KHz-{int(upper_freq/1e6)}MHz) $'
    if len(freqs) > 1:
        plt.semilogx(freqs[1:], L_dbc_hz[1:], label=label_str)
    else:
        plt.semilogx(freqs, L_dbc_hz, label=nSource)

    delta_jitter = sigma_t - jitter_integrated
    jitter_relative_err = abs(delta_jitter)/(sigma_t*1e15)
    if jitter_relative_err > 0.2:
        print('Warning! Time Domain and Freq. Domain jitter missmatch')

        
#========================================================================================================================================================


def plot_dBcpHz_read_CSV(file_name, noiseSource , plots='phasenoise time', file_path='.', skip_time=0, time_resolution=1e-18, save_no_plot=False, save_plot_name = ""):
    '''plot phase error, power spectral density and phase portrait '''
  
    #check if *.csv or *.tim file
    #print('file name is: ')
    print("#=======================" + noiseSource + "=======================#")
    time_stamps = None
    if file_name[-3:] == 'csv': 
        #print('read csv file')
        # read data
        time_stamps = np.loadtxt(file_name, delimiter=',', usecols=(0,), comments='#', skiprows=0)
    elif file_name[-3:] =='tim':
        # open file for custom read of tim files
        #print('read tim file')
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
        #print('read MATLAB file')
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
#     time_domain c2c_jitter calculation
#==============================================================================
    Jitter_RMS = np.sqrt( np.mean( (old_div(phase_err,(2*np.pi*avg_freq)))**2) ) # sqrt( avg( (phase_err / 2pi*freq_avg)^2 ) )
    IPN_jitter = 20*np.log10(Jitter_RMS*avg_freq*2*np.pi)
    print("Time Domain Analisys: ")
    print(f'RMS jitter: {to_eng(Jitter_RMS, 's')}')
    print(f'IPN jitter: {IPN_jitter:.2f} [dB]')


#==============================================================================
# Frequency domain
#==============================================================================
# NEW Adrian: New method fpr PSD estimation

    # Standard Method: Uses scipy P.Welch method
    if 'phasenoise' in plots.split():
        plot_phase_noise_pwelch(
            nSource         =   noiseSource,
            Nwind           =   100,
            phase_err       =   phase_err,
            window          =   'Hann',
            avg_freq        =   avg_freq,
        )

    return


if __name__ == '__main__':
    
    skip_time = 5e-6
    print("Start time: %f us\n" % (1.0e9*skip_time))

    plt.figure()
    
    for nSource in NoiseSources:
        root_FileName = "basic_int_cppll_"
        fileName = root_FileName + nSource + ".csv"

        fileName = os.path.abspath(os.path.realpath(fileName))

        plot_dBcpHz_read_CSV(file_name = fileName, noiseSource = nSource, skip_time = skip_time)

    # Title & labels
    #jitter_10_100_str = to_eng(jitter_fs[1] * 1e-15, 's')  # back to seconds for formatting
    #title = f'IPN: {IPN_jitter:.2f} dB, resolution: {to_eng(rbw, "Hz")}, Jitter ({to_eng(fmin, "Hz")} - {to_eng(fmax, "Hz")}): {jitter_10_100_str}, Window: '+ window +f', Freq: {to_eng(avg_freq, "Hz")}'

    
    plt.title("Phase Noise Integer-N PLL")
    plt.grid(True, which='both')
    plt.ylabel('Phase noise L(f) [dBc/Hz]')
    plt.xlabel('Frequency [Hz]')
    plt.legend()
    plt.draw()

    plt.show()