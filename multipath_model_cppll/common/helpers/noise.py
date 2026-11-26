"""Noise sources for the event-driven PLL models.

Two implementations with the same API (`whiteNoiseGenerator()`, `pinkNoiseGenerator()`,
`uniformNoiseGenerator()`, `increment_noise_seed()`):

* `noise_buffered` (default): draws samples in chunks of `BLOCK` with numpy and hands them out
  one by one from a Python list. ~10-20x cheaper per call than a scalar numpy draw. Statistically
  equivalent to the legacy source, but NOT the same random sequence.
* `noise_legacy`: the original scalar implementation (RandomState, one numpy call per sample).
  Kept so old results / golden references can be reproduced bit-exactly.

Select the implementation with `param.noise_impl = "buffered" | "legacy"`; `config()` calls
`set_noise_impl()` (also after unpickling, so multiprocessing workers get the same choice).
Models keep calling `noise(seed, pinkNrows=...)`.
"""
import os
import numpy as np

try:
    from multipath_model_cppll.common.helpers.seeds import register as _register_seed
except ImportError:
    from common.helpers.seeds import register as _register_seed

BLOCK = 1 << 16            # samples generated per refill

# The selection lives in an environment variable rather than a module global because this module
# can currently be imported under two names (`common.helpers.noise` and
# `multipath_model_cppll.common.helpers.noise`), and child processes inherit it automatically.
_ENV = "PLLSIM_NOISE_IMPL"
_ENV_OFFSET = "PLLSIM_NOISE_SEED_OFFSET"


def set_noise_impl(impl):
    if impl not in ("buffered", "legacy"):
        raise ValueError(f"Unknown noise_impl '{impl}' (use 'buffered' or 'legacy')")
    os.environ[_ENV] = impl


def get_noise_impl():
    return os.environ.get(_ENV, "buffered")


def set_noise_seed_offset(offset):
    """Offset added to every noise seed (Monte-Carlo runs: one offset per realisation)."""
    os.environ[_ENV_OFFSET] = str(int(offset))


def noise(noise_seed=0, pinkNrows=32, replica=False):
    """Factory used by all models: returns a noise source of the selected implementation.

    replica=True: this source deliberately replays the stream of another source with the same seed
    (e.g. a look-ahead copy); it is then not counted as a seed collision.
    """
    noise_seed = int(noise_seed) + int(os.environ.get(_ENV_OFFSET, "0"))
    if not replica:
        _register_seed(noise_seed)      # collision check (see seeds.py)
    if get_noise_impl() == "legacy":
        return noise_legacy(noise_seed, pinkNrows)
    return noise_buffered(noise_seed, pinkNrows)


# ------------------------------------------------------------------------------------------------
class noise_buffered:
    """Chunked white / uniform / pink (stochastic Voss-McCartney) noise. Unit variance per row."""

    def __init__(self, noise_seed=0, pinkNrows=32, block=BLOCK):
        self.noise_seed = noise_seed
        self.pinkNrows = pinkNrows
        self.block = block
        self._seed_streams()

    def _seed_streams(self):
        # Independent streams for white, uniform and pink so the consumption of one does not
        # shift the others (the legacy source interleaves them in one stream).
        ss_white, ss_unif, ss_pink = np.random.SeedSequence(self.noise_seed).spawn(3)
        self._rng_white = np.random.Generator(np.random.PCG64(ss_white))
        self._rng_unif = np.random.Generator(np.random.PCG64(ss_unif))
        self._rng_pink = np.random.Generator(np.random.PCG64(ss_pink))
        self._white, self._iw = [], 0
        self._unif, self._iu = [], 0
        self._pink, self._ip = [], 0
        self._rows = self._rng_pink.standard_normal(self.pinkNrows)

    # -- refills ---------------------------------------------------------------------------------
    def _refill_white(self):
        self._white = self._rng_white.standard_normal(self.block).tolist()
        self._iw = 0

    def _refill_unif(self):
        self._unif = (2.0 * self._rng_unif.random(self.block) - 1.0).tolist()
        self._iu = 0

    def _refill_pink(self):
        # Stochastic Voss-McCartney: at every step, row k = Geometric(0.5)-1 (if k < nrows) gets a
        # new N(0,1) value; the output is the sum of all rows. Vectorised per chunk:
        # each update contributes (new - previous value of that row) to a cumulative sum.
        n, nrows, rng = self.block, self.pinkNrows, self._rng_pink
        k = rng.geometric(0.5, n) - 1
        v = rng.standard_normal(n)
        delta = np.zeros(n)
        rows = self._rows
        for r in range(nrows):
            idx = np.flatnonzero(k == r)
            if idx.size:
                vals = v[idx]
                delta[idx] = vals - np.concatenate(([rows[r]], vals[:-1]))
                rows[r] = vals[-1]
        start = float(np.sum(self._rows)) - float(np.sum(delta))   # running sum before this chunk
        self._pink = (start + np.cumsum(delta)).tolist()
        self._ip = 0

    # -- public API --------------------------------------------------------------------------------
    def whiteNoiseGenerator(self, N=1):
        """Gaussian noise, mu = 0, sigma = 1."""
        i = self._iw
        if i >= len(self._white):
            self._refill_white()
            i = 0
        self._iw = i + 1
        return self._white[i]

    def uniformNoiseGenerator(self, N=1):
        """Uniform noise on [-1, +1)."""
        i = self._iu
        if i >= len(self._unif):
            self._refill_unif()
            i = 0
        self._iu = i + 1
        return self._unif[i]

    def pinkNoiseGenerator(self, do_plot=0):
        """1/f noise (sum of pinkNrows stochastically updated N(0,1) rows)."""
        i = self._ip
        if i >= len(self._pink):
            self._refill_pink()
            i = 0
        self._ip = i + 1
        return self._pink[i]

    def increment_noise_seed(self):
        self.noise_seed = self.noise_seed + 1
        self._seed_streams()


def _legacy_seed(seed):
    # RandomState only takes 32-bit integer seeds; derived seeds are 63-bit -> pass them as two words.
    # Small seeds are passed unchanged so old results stay bit-exact.
    return seed if seed < (1 << 32) else [seed & 0xFFFFFFFF, seed >> 32]


# ------------------------------------------------------------------------------------------------
class noise_legacy():
    """Original implementation (bit-exact with results produced before the buffered source)."""

    def __init__(self, noise_seed=0, pinkNrows=32):
        self.noise_seed = noise_seed
        self.pinkNrows = pinkNrows
        # set up the pink noise column counter
        self.pinkNoise_index = 0
        # set up the row index mask to determine the row to change
        self.pinkIndexMask  = (1<<self.pinkNrows) -1
        self.RunningSum     = 0
        self.Rows = np.zeros(self.pinkNrows)
        self.random = np.random.RandomState(_legacy_seed(noise_seed))
        for n in range(self.pinkNrows):
            self.Rows[n] = self.whiteNoiseGenerator()
            self.RunningSum += self.Rows[n]

    def whiteNoiseGenerator(self, N=1):
        '''random gaussian noise (mu = 0, sigma = 1)'''
        return float(self.random.randn(N)[0])

    def uniformNoiseGenerator(self, N=1):
        '''random uniform noise on interval [-1...+1)'''
        return float(2*self.random.rand(N)[0] - 1)

    def pinkNoiseGenerator(self, do_plot=0):
        # Pink noise is based on Gardner method and optimized as suggested by James McCartney,
        # stochastic version (Trammell 2006): the row to replace is chosen with a geometric
        # distribution instead of the LSB-zero count of a counter.
        self.pinkNoise_index = (self.pinkNoise_index+1) & self.pinkIndexMask
        numZeros  = self.random.geometric(0.5)-1
        if numZeros < len(self.Rows):
            if do_plot:
                print('\t\t * RunningSum before = %8.2f'% self.RunningSum)
            self.RunningSum -= self.Rows[numZeros]
            self.Rows[numZeros] = self.random.randn()
            self.RunningSum += self.Rows[numZeros]
            if do_plot:
                print('\t\t * RunningSum after = %8.2f'% self.RunningSum)
        # Return a plain Python float: a numpy.float64 leaking into Signal(float) breaks
        # `sum(list_of_Signals)` (numpy tries to treat the Signal as an array).
        return float(self.RunningSum)

    def increment_noise_seed(self):
        self.noise_seed = self.noise_seed + 1
        self.random = np.random.RandomState(_legacy_seed(self.noise_seed))


# Statistical validation of buffered vs legacy: see bench/validate_noise.py
