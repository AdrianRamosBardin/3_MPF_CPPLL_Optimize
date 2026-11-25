#-- import -----------------------------------------------------------------------------------------
from __future__ import print_function
from __future__ import division
from __future__ import unicode_literals

from builtins import range
import numpy as np


class noise():
    def __init__(self, noise_seed=hash(__name__), pinkNrows=32):
        self.noise_seed = noise_seed
        self.pinkNrows = pinkNrows
        # set up the pink noise column counter
        self.pinkNoise_index = 0
        # set up the row index mask to determine the row to change
        self.pinkIndexMask  = (1<<self.pinkNrows) -1
        self.RunningSum     = 0
        self.Rows = np.zeros(self.pinkNrows)
        self.random = np.random.RandomState(noise_seed)
        #print 'random seed set'
        for n in range(self.pinkNrows):
            self.Rows[n] = self.whiteNoiseGenerator()
            self.RunningSum += self.Rows[n]

    def whiteNoiseGenerator(self, N=1):
        '''random gaussian noise (mu = 0, sigma = 1)'''
        return float(self.random.randn(N)[0])
        #return random.gauss(0.0, 1.0)

    def uniformNoiseGenerator(self, N=1):
        '''random uniform noise on interval [-1...+1)'''
        #return float(random.randrange(-1e6, 1e6)) / 1.0e6
        return float(2*self.random.rand(N) - 1)

    def pinkNoiseGenerator(self, do_plot=0):
        # Pink noise is based on Gardner method and optimized as suggested by
        # James McCartney. It uses a tree to select which random value to
        # replace. The column number gives the sample number to relplace
        # This means samples are updated at different speeds.
        # the tree can be build from a binary counter and LSB zero counter
        # the smallest non zero LSB bit gives the column index to the value in
        # the running sum that needs an updated random value.
        #
        #   x x x x x x x x x x x x x x x x
        #    x   x   x   x   x   x   x   x
        #      x       x       x       x
        #          x               x
        #                  x


        # increment the pink noise column counter
        # find out in which row we should adapt the noise sample

        # Then in 2006, Trammell proposed a stochastic version where the
        # updates occur at random intervals instead of equally spaced
        # intervals.
        # The nice thing about all of these algorithms is that they are easy
        # and efficient to implement incrementally; that is, they can generate
        # one value at a time with only a few operations per value.
        self.pinkNoise_index = (self.pinkNoise_index+1) & self.pinkIndexMask
        numZeros  = self.random.geometric(0.5)-1
        if numZeros < len(self.Rows):
            if do_plot:
                print('\t\t * RunningSum before = %8.2f'% self.RunningSum)
            self.RunningSum -= self.Rows[numZeros]
            #self.Rows[numZeros] = self.whiteNoiseGenerator()
            self.Rows[numZeros] = self.random.randn()
            self.RunningSum += self.Rows[numZeros]
            if do_plot:
                print('\t\t * RunningSum after = %8.2f'% self.RunningSum)
        # Return a plain Python float: a numpy.float64 leaking into Signal(float) breaks
        # `sum(list_of_Signals)` (numpy tries to treat the Signal as an array).
        return float(self.RunningSum)

    def increment_noise_seed(self):
        self.noise_seed = self.noise_seed + 1
        self.random = np.random.RandomState(self.noise_seed)


#-- testbench --------------------------------------------------------------------------------------

# test the pink noise source for debugging only
if __name__ == '__main__':
    from matplotlib import pyplot as plt
    nb_bits = 20
    Navg = 100 # default is 100
    pinknoisesample = np.zeros(2**nb_bits)
    whitenoisesample = np.zeros(2**nb_bits)
    sp_pn_avg = np.zeros(2**nb_bits)
    sp_wn_avg = np.zeros(2**nb_bits)
    for run in range(Navg):
        print(('run', run))
        for i in range(2**nb_bits):
            newpink_sample  = param.PARAM_F3_NOISESCALE*noiseSource.pinkNoiseGenerator()

            pinknoisesample[i]  =  newpink_sample
            whitenoisesample[i] =  param.PARAM_F2_NOISESCALE*noiseSource.whiteNoiseGenerator()

        sp_pn = (abs(np.fft.fft(pinknoisesample)**2)/(2**nb_bits))
        sp_wn = (abs(np.fft.fft(whitenoisesample)**2)/(2**nb_bits))
        sp_pn_avg += (sp_pn/Navg)
        sp_wn_avg += (sp_wn/Navg)

    x  = np.fft.fftfreq(len(pinknoisesample), (1/2.4e9))
    plt.semilogx(x, 10*np.log10(sp_pn_avg), 'b')

# run at 1/32 of regular DCO speed

    # nieuwe setting
    param.pinkNrows=32
    noiseSource = noise(4000)
    pinknoisesample = np.zeros(2**nb_bits)
    whitenoisesample = np.zeros(2**nb_bits)
    sp_pn_avg = np.zeros(2**nb_bits)
    sp_wn_avg = np.zeros(2**nb_bits)
    for run in range(Navg):
        print(('run', run))
        for i in range(2**nb_bits):
            if i%32==0:
                # when we decrease the update rate with 32 we do not need to
                # increase the power for lower spectral part
                newpink_sample =  param.PARAM_F3_NOISESCALE*noiseSource.pinkNoiseGenerator()

            pinknoisesample[i] = newpink_sample
            whitenoisesample[i] =  param.PARAM_F2_NOISESCALE*noiseSource.whiteNoiseGenerator()

        sp_pn = (abs(np.fft.fft(pinknoisesample)**2)/(2**nb_bits))
        sp_wn = (abs(np.fft.fft(whitenoisesample)**2)/(2**nb_bits))
        sp_pn_avg += (sp_pn/Navg)
        sp_wn_avg += (sp_wn/Navg)

    x  = np.fft.fftfreq(len(pinknoisesample), (1/2.4e9))
    plt.semilogx(x, 10*np.log10(sp_pn_avg),'r')
    plt.grid()
    plt.show()



# changing the number of rows from 32 to 16 does not impact the spectrum

    # nieuwe setting
    param.pinkNrows=16
    noiseSource = noise(4001)
    pinknoisesample = np.zeros(2**nb_bits)
    whitenoisesample = np.zeros(2**nb_bits)
    sp_pn_avg = np.zeros(2**nb_bits)
    sp_wn_avg = np.zeros(2**nb_bits)
    for run in range(Navg):
        print(('run', run))
        for i in range(2**nb_bits):
            if i%32==0:
                # when we decrease the update rate with 32 we do not need to
                # increase the power for lower spectral part

                newpink_sample = param.PARAM_F3_NOISESCALE*noiseSource.pinkNoiseGenerator()

            pinknoisesample[i] = newpink_sample

        sp_pn = (abs(np.fft.fft(pinknoisesample)**2)/(2**nb_bits))
        sp_pn_avg += (sp_pn/Navg)
        sp_wn_avg += (sp_wn/Navg)

    x  = np.fft.fftfreq(len(pinknoisesample), (1/2.4e9))
    plt.semilogx(x, 10*np.log10(sp_pn_avg),'g')
    plt.grid()
    plt.show()
