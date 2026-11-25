import numpy as np
import matplotlib.pyplot as plt

from scipy.signal import (
    cont2discrete,
    freqz,
    freqs,
    lfilter
)


class PLLSensitivityFilter:
    """
    Floating-point discrete-time implementation of

        H(s) = 1 / (1 + L(s))

    for a charge-pump PLL with the loop-filter topology:

        (Rz in series with Cz) in parallel with Cp
    """

    def __init__(
        self,
        Icp,
        Kvco,
        N,
        Rz,
        Cz,
        Cp,
        fref=250e6,
        method="bilinear",
    ):
        """
        Parameters
        ----------
        Icp : float
            Charge-pump current [A].

        Kvco : float
            VCO gain [rad/s/V].

            If your Kvco is specified in Hz/V, convert it first:

                Kvco_rad = 2*pi*Kvco_Hz

        N : float
            PLL division ratio.

        Rz : float
            Loop filter resistance [ohm].

        Cz : float
            Main loop filter capacitance [F].

        Cp : float
            High-frequency loop filter capacitance [F].

        fref : float
            Reference frequency [Hz].

        method : str
            Discretization method:
                "bilinear"
                "zoh"
        """

        self.Icp = float(Icp)
        self.Kvco = float(Kvco)
        self.N = float(N)

        self.Rz = float(Rz)
        self.Cz = float(Cz)
        self.Cp = float(Cp)

        self.fref = float(fref)
        self.Ts = 1.0 / self.fref
        self.method = method

        # Phase-detector / charge-pump gain [A/rad]
        self.Kd = self.Icp / (2.0 * np.pi)

        # Combined PLL gain
        self.K = self.Kd * self.Kvco / self.N

        # Continuous-time coefficients
        self.num_s, self.den_s = self._continuous_coefficients()

        # Discrete-time coefficients
        self.b, self.a = self._discretize()

        # Internal filter state
        nstate = max(len(self.a), len(self.b)) - 1
        self.zi = np.zeros(nstate, dtype=float)

    def _continuous_coefficients(self):
        """
        H(s) = num_s(s) / den_s(s)

        Polynomial coefficients are in descending powers of s.
        """

        alpha3 = self.Rz * self.Cz * self.Cp
        alpha2 = self.Cz + self.Cp
        alpha1 = self.K * self.Rz * self.Cz
        alpha0 = self.K

        # Rz*Cz*Cp*s^3 + (Cz+Cp)*s^2
        num_s = np.array([
            alpha3,
            alpha2,
            0.0,
            0.0,
        ])

        # Rz*Cz*Cp*s^3 + (Cz+Cp)*s^2
        # + K*Rz*Cz*s + K
        den_s = np.array([
            alpha3,
            alpha2,
            alpha1,
            alpha0,
        ])

        return num_s, den_s

    def _discretize(self):
        """
        Convert H(s) into H(z).

        scipy.signal.cont2discrete returns the numerator in powers
        compatible with scipy.signal.lfilter.
        """

        num_z, den_z, _ = cont2discrete(
            (self.num_s, self.den_s),
            dt=self.Ts,
            method=self.method,
        )

        b = np.squeeze(num_z).astype(float)
        a = np.squeeze(den_z).astype(float)

        # Normalize so that a[0] = 1
        b = b / a[0]
        a = a / a[0]

        return b, a

    def reset(self):
        """Reset the internal delay states."""
        self.zi[:] = 0.0

    def process_sample(self, x):
        """
        Process one input sample.

        Returns
        -------
        y : float
            Filtered output sample.
        """

        y, self.zi = lfilter(
            self.b,
            self.a,
            [float(x)],
            zi=self.zi,
        )

        return float(y[0])

    def process_block(self, x):
        """
        Process an array of samples.
        """

        x = np.asarray(x, dtype=float)

        y, self.zi = lfilter(
            self.b,
            self.a,
            x,
            zi=self.zi,
        )

        return y

    def print_coefficients(self):
        print("Continuous-time numerator:")
        print(self.num_s)

        print("\nContinuous-time denominator:")
        print(self.den_s)

        print("\nDiscrete-time numerator, b:")
        print(self.b)

        print("\nDiscrete-time denominator, a:")
        print(self.a)









if __name__ == "__main__":

    # Example PLL parameters
    Icp = 4.306e-3

    # Example: 100 MHz/V converted into rad/s/V
    Kvco_Hz = 60e6
    Kvco = 2.0 * np.pi * Kvco_Hz

    N = 50

    Rz = 1.378e3
    Cz = 300e-12
    Cp = 6.21e-12

    fref = 250e6

    pll_filter = PLLSensitivityFilter(
        Icp=Icp,
        Kvco=Kvco,
        N=N,
        Rz=Rz,
        Cz=Cz,
        Cp=Cp,
        fref=fref,
        method="bilinear",
    )

    pll_filter.print_coefficients()

    # Generate an example input
    nsamples = 20_000
    rng = np.random.default_rng(seed=1234)

    x = rng.standard_normal(nsamples)

    # Filter it
    y = pll_filter.process_block(x)

    # Plot part of the result
    time = np.arange(nsamples) / fref

    plt.figure()
    plt.plot(time[:1000] * 1e6, x[:1000], label="Input", alpha=0.6)
    plt.plot(time[:1000] * 1e6, y[:1000], label="Filtered")
    plt.xlabel("Time [us]")
    plt.ylabel("Amplitude")
    plt.grid(True)
    plt.legend()
    plt.tight_layout()
    plt.show()







def compare_responses(pll_filter, npoints=4096):

    # Avoid exactly DC because of the logarithmic frequency axis
    fmin = max(1.0, pll_filter.fref / 1e8)
    fmax = 0.49 * pll_filter.fref

    frequency = np.logspace(
        np.log10(fmin),
        np.log10(fmax),
        npoints,
    )

    # Continuous-time response
    omega_cont = 2.0 * np.pi * frequency

    _, H_cont = freqs(
        pll_filter.num_s,
        pll_filter.den_s,
        worN=omega_cont,
    )

    # Digital frequency in rad/sample
    omega_digital = 2.0 * np.pi * frequency / pll_filter.fref

    _, H_disc = freqz(
        pll_filter.b,
        pll_filter.a,
        worN=omega_digital,
    )

    magnitude_cont = 20.0 * np.log10(
        np.maximum(np.abs(H_cont), 1e-20)
    )

    magnitude_disc = 20.0 * np.log10(
        np.maximum(np.abs(H_disc), 1e-20)
    )

    phase_cont = np.unwrap(np.angle(H_cont)) * 180.0 / np.pi
    phase_disc = np.unwrap(np.angle(H_disc)) * 180.0 / np.pi

    fig, axes = plt.subplots(2, 1, sharex=True)

    axes[0].semilogx(
        frequency,
        magnitude_cont,
        label="Continuous-time",
    )

    axes[0].semilogx(
        frequency,
        magnitude_disc,
        "--",
        label="Discrete-time",
    )

    axes[0].set_ylabel("Magnitude [dB]")
    axes[0].grid(True, which="both")
    axes[0].legend()

    axes[1].semilogx(
        frequency,
        phase_cont,
        label="Continuous-time",
    )

    axes[1].semilogx(
        frequency,
        phase_disc,
        "--",
        label="Discrete-time",
    )

    axes[1].set_xlabel("Frequency [Hz]")
    axes[1].set_ylabel("Phase [degrees]")
    axes[1].grid(True, which="both")
    axes[1].legend()

    plt.tight_layout()
    plt.show()


compare_responses(pll_filter)
