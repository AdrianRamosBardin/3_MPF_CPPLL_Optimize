from builtins import object
from math import sqrt, pi
import math
import numpy as np

try:
    from multipath_model_cppll.common.helpers.seeds import derive_seed
except ImportError:
    from common.helpers.seeds import derive_seed

# Noise seed fields (scalar), derived from noise_seed_master when seed_mode == "derived"
NOISE_SEED_FIELDS = ["noise_seed_REF", "noise_seed_REF_FLOOR", "noise_seed_REF_BUFF", "noise_seed_DIV",
                     "noise_seed_VCO", "noise_seed_VCO_FLOOR", "noise_seed_FLT"]
# Noise seed fields (one seed per path / flip-flop): name -> minimum length
NOISE_SEED_LISTS = {"noise_seed_PFD_UP": 16, "noise_seed_PFD_DWN": 16, "noise_seed_up": 16, "noise_seed_dwn": 16,
                    "retim_Nseed": 5, "output_FF_Nseed": 16}
# Static mismatch generators, derived from mismatch_seed_master when seed_mode == "derived"
MISMATCH_RNG_FIELDS = ["CP_InternalMismatch_rng", "Icp_rng", "DeadTime_rng", "retim_sigma_rng", "output_FF_sigma_rng"]


class parameters(object):

    def __init__(self, overrides=None):

        if __name__ != '__main__':
            print("[PARAMETERS] initialized - (fractional cppll version)")

        self._set_defaults()
        self._overridden = set(overrides or ())

        if overrides:
            for key, value in overrides.items():
                print("#======================= " + key + f" = {value}" + " =======================#")
                if hasattr(self, key):
                    setattr(self, key, value)
                else:
                    raise ValueError(f"Unknown parameter: {key}")
                
        self._recompute()

        #print(f"Reference Frequency is: {self.REF_freq}")


    def _set_defaults(self):
        # ----- Units -----
        self.TIME_UNIT = 1e18
        self.SEC = 1e18
        self.MS = 1e15
        self.US = 1e12
        self.NS = 1e9
        self.PS = 1e6
        self.FS = 1e3
        self.AS = 1e0

        # ----- Constants -----
        self.TEMP_K = 300
        self.k_B = 1.380648e-23

        # ----- Loop design knobs (IMPORTANT: overridable) -----
        self.PLL_Bw_Hz = 3.7e6
        self.phi_m_deg = 50

        # ----- REF -----
        self.REF_freq = 250e6
        self.REF_amplitude = 1

        self.REF_1F2_crossover = 0.0 #100e3
        self.REF_1F3_crossover = 1.0 #1e3
        self.noise_seed_REF = 1

        self.REF_noise_floor = -170
        self.REF_EnNoiseFloor = True
        self.noise_seed_REF_FLOOR = 2

        self.REF_BUFF_noise_floor = -162
        self.REF_BUFF_1F1_crossover = 0.0 # 100e3
        self.REF_BUFF_EnNoiseFloor =  True
        self.noise_seed_REF_BUFF = 3

        # ----- Divider -----
        self.Divide_N = 50 + (2**-7)
        self.DIV_PROP_DELAY = 1e-18
        self.dBcpHzf0_DIV = -160
        self.DIV_fcross = 10
        self.noise_seed_DIV = 3

        # ----- PFD -----
        self.rstDelay = 40e-12
        self.PFD_prop_delay = 20e-12
        self.dBcpHzf0_PFD = -170
        self.PFD_fcross = 0

        self.noise_seed_PFD_UP = [4,5,6,7,8,9, 10, 11, 102, 103, 104, 106, 107, 108, 109, 110]
        self.noise_seed_PFD_DWN = [12,13,14,15,16,17,18,19, 102, 103, 104, 106, 107, 108, 109, 110]

        # ----- VCO base -----
        self.kVCO = 100e6
        self.VCO_nonLin = False
        self.Vctrl_range = 0
        self.K_nonLin = 0
        self.VCO_amplitude = 0.8

        self.noise_seed_VCO = 4001
        self.VCO_1F2_crossover = 100e6
        self.VCO_1F3_crossover = 1e6

        self.noise_seed_VCO_FLOOR = 4003
        self.VCO_noise_floor = -160
        self.VCO_EnNoiseFloor = True
        

        # ----- CP -----
        self.gamma = 2/3
        self.gmId = 10
        self.CP_fcross = 0

        self.CP_missmatch_avg = 0.0/100                                     # Avegarage UP/DWN Pulse Missmatch
        self.CP_InternalMismatch_rng = np.random.default_rng(seed=91823)
        self.CP_InternalMismatch_sigma_rel = 0.0/100                        # Relative mssmatch of the average UP/DWN mssmatch

        # CP IDAC Missmatch
        self.Icp_rng = np.random.default_rng(seed=1230)
        self.CP_sigma_rel = 0.0/100

        # CP Noise Source Seeds
        self.noise_seed_up = [102, 103, 104, 106, 107, 108, 109, 110, 102, 103, 104, 106, 107, 108, 109, 110]
        self.noise_seed_dwn = [111, 112, 113, 115, 114, 116, 117, 118, 102, 103, 104, 106, 107, 108, 109, 110]

        # CP Dead Time: When the current pulse width is shorter than tau, the amplitude lowers
        self.DeadTime_rng = np.random.default_rng(seed=91823)
        self.DeadTime_sigma_rel = 0
        self.tau_avg = 0

        # ----- Loop filter base -----
        self.Cz = 300e-12
        self.noise_seed_FLT = 926

        

        # ----- Sigma-Del0a -----
        self.SDM_order = 1            
        self.frac_width = 24
        self.dither_enable = False
        self.ditherShapping = False  # Dither Shapping is a first order derivator
        self.HK_a = 0                # If 0 it operates as a standard MASH
        self.dither_seed = 0xFA14

        # ----- Multi-Path Feeback -----
        self.multpfb_order = 5

        # Control of noise sources for flop-flop groups: 
        self.outputFF_noiseEn   = True
        self.retimerFF_noiseEn  = True

        self.requantizer_order  = 2
        self.enRequantizer      = True
        #self.pseudoDEM          = False

        self.dem_mode           = 1         # 0 (External) | 1 (LFSR) | 2 (Round-Robin)
        self.lfsr_width         = 16        # Default: 16
        self.lfsr_seed          = 1         # Default: 1, must be nonzero
        self.enLFSR             = True      # Default: True
        self.acc_guard_bits     = 10        # Default: 10
        self.requant_guard_bits = 4         # Default: 4

        # Noise Seeds for the Divider Clock retiming FlipFlops:
        self.retim_Nseed        = [1, 2, 3, 4, 5]
        self.retim_noise_floor  = -155
        self.retim_cross_freq   = 1e3
        # Delay of Divider Clock retiming FlipFlops: (Missmatch will create non linearity on pSel)
        self.retim_FF_avg_dly   = 20e-12
        self.retim_sigma_rel    = 1.5/100
        self.retim_sigma_rng    = np.random.default_rng(seed=98)

        # Noise Seeds for the output FlipFlops:
        self.output_FF_Nseed        = [10, 20, 30, 40, 50, 60, 70, 80, 102, 103, 104, 106, 107, 108, 109, 110]
        self.output_FF_noise_floor  = -155
        self.output_FF_cross_freq   = 1e3
        # Delay of output FlipFlops: (Missmatch will create non linearity on xtend)
        self.output_FF_avg_dly      = 20e-12
        self.output_FF_sigma_rel    = 1.5/100
        self.output_FF_sigma_rng    = np.random.default_rng(seed=1909)

        
        # ----- Noise enables -----
        # Master switch AND per-block switch: a block is noisy only if noiseEn_ALL and noiseEn_<BLOCK> are both True.
        # All are overridable, e.g. parameters(overrides={"noiseEn_ALL": True, "noiseEn_CP": False})
        self.noiseEn_ALL  = False
        self.noiseEn_REF  = True
        self.noiseEn_VCO  = True
        self.noiseEn_CP   = True
        self.noiseEn_FLT  = True
        self.noiseEn_PFD  = True
        self.noiseEn_DIV  = True
        self.noiseEn_MPFB = True    # Multipath retimer + output flip-flops

        # Noise generator implementation: "buffered" (fast, chunked numpy draws) or
        # "legacy" (original scalar RandomState source, bit-exact with older results)
        self.noise_impl   = "buffered"
        # ----- Seeds -----
        # "derived": every noise seed (and every mismatch generator) is derived from a master seed and
        #            a unique name -> no two noise sources share a seed (checked at elaboration).
        #            Change noise_seed_master for another noise realisation (Monte-Carlo) and
        #            mismatch_seed_master for another mismatch sample. Seeds given explicitly as
        #            overrides are kept.
        # "manual":  the hand-written seeds above (old behaviour, several of them collide; used by the
        #            bit-exact golden checks in bench/)
        self.seed_mode            = "derived"
        self.noise_seed_master    = 0
        self.mismatch_seed_master = 0
        # Added to every noise seed (in both modes). Prefer noise_seed_master in derived mode.
        self.noise_seed_offset = 0

        # ----- Misc -----

        # Drive debug-only monitor signals (e.g. VCO period/frequency) so they show up in .vcd traces.
        # Off by default: they cost simulation time and do not affect the results.
        self.debug_monitors = False

        # Used for Pink Noise generation
        self.pinkNrows = 32

    def _derive_seeds(self):
        """Fill the seed fields from the master seeds (seed_mode == "derived")."""
        if self.seed_mode == "manual":
            return
        if self.seed_mode != "derived":
            raise ValueError(f"Unknown seed_mode '{self.seed_mode}' (use 'derived' or 'manual')")
        m = int(self.noise_seed_master)
        for name in NOISE_SEED_FIELDS:
            if name not in self._overridden:
                setattr(self, name, derive_seed(m, name))
        for name, nmin in NOISE_SEED_LISTS.items():
            if name not in self._overridden:
                n = max(nmin, self.multpfb_order, len(getattr(self, name)))
                setattr(self, name, [derive_seed(m, name, i) for i in range(n)])
        mm = int(self.mismatch_seed_master)
        for name in MISMATCH_RNG_FIELDS:
            if name not in self._overridden:
                setattr(self, name, np.random.default_rng(derive_seed(mm, "mismatch", name)))

    def sub_seed(self, parent_seed, name, manual=0):
        """Seed of a sub-block named `name` inside a block whose own seed is `parent_seed`.

        Derived mode: derived from the parent seed, so it is unique as long as the parent seed is and
        the names inside one block differ. Manual mode: returns `manual` (the old hard-coded value).
        """
        if self.seed_mode == "manual":
            return manual
        return derive_seed(int(parent_seed), name)

    def seed_table(self):
        """{field: seed or [seeds]} of all noise seed fields (for logging / run metadata)."""
        out = {name: getattr(self, name) for name in NOISE_SEED_FIELDS}
        out.update({name: list(getattr(self, name)) for name in NOISE_SEED_LISTS})
        return out

    def noise_on(self, block):
        """True if noise is enabled for `block` ('REF', 'VCO', 'CP', 'FLT', 'PFD', 'DIV', 'MPFB')."""
        return bool(self.noiseEn_ALL and getattr(self, "noiseEn_" + block))


    def _recompute(self):
        # ===== Seeds (before any mismatch draw) =====
        self._derive_seeds()

        # ===== Basic derived frequencies =====
        self.REF_period_expected = 1 / self.REF_freq
        self.DIV_freq = self.REF_freq

        # ===== Loop filter design =====
        loop_Bw_Hz = self.PLL_Bw_Hz / 1.56
        wc = 2 * np.pi * loop_Bw_Hz
        phi = np.deg2rad(self.phi_m_deg)

        tau2 = np.tan(phi / 2 + np.pi / 4) / wc
        self.Rz = tau2 / self.Cz

        print(f"Rz: {(self.Rz/1000):.3f} [kOhms]")

        tau1 = 1 / (wc**2 * tau2)
        self.Cp = (tau1 * self.Cz) / (self.Rz * self.Cz - tau1)
        print(f"Cp: {(self.Cp*1e12):.3f} [pF]")

        self.Cs = self.Cp / 10

        # ===== VCO =====
        self.VCO_center_freq = self.REF_freq * self.Divide_N
        print(f'VCO Freq: {(self.VCO_center_freq/1e9):.6f} [GHz]')
        self.VCO_freq_expected = self.VCO_center_freq
        self.VCO_period_expected = self.REF_period_expected / self.Divide_N

        # ===== Charge pump current =====
        loop_Bw_Hz = self.PLL_Bw_Hz / 1.56
        wc = 2 * np.pi * loop_Bw_Hz

        Icp = (2 * np.pi * self.Divide_N * wc * (self.Cz + self.Cp)) / ( (self.kVCO * 2 * np.pi) * self.Rz * self.Cz )

        self.Icp = Icp

        # Crude calculation of V_offset (This can be better done by taking into account UP/DWN Missmatch and other stuff)
        self.Voffset = -(3.5 * self.VCO_period_expected * self.Icp /self.Cs)


        # Generate one mismatch factor for each physical unit current source.
        Nunit = 2**(self.multpfb_order - 1)
        Iu = self.Icp/2**(self.multpfb_order-1)
        print(f"Iu: {(Iu * 1e6):.6f} [uA]")

        self.Icp_unit_mismatch_vect = self.Icp_rng.normal(Iu, self.CP_sigma_rel * Iu, Nunit)
        print(f'Iu relative STD Dev: {(100*(np.std(self.Icp_unit_mismatch_vect)/np.mean(self.Icp_unit_mismatch_vect))):.3f} [%]')

        # Convert unit-source mismatch into branch mismatch.
        self.Icp_mismatch_weighted_vect = []

        begin = 0
        for i in range(self.multpfb_order - 1):
            size = 2**i
            self.Icp_mismatch_weighted_vect.append((np.sum(self.Icp_unit_mismatch_vect[begin:begin+size])))
            begin += size

        self.Icp_mismatch_weighted_vect = self.Icp_mismatch_weighted_vect[::-1]
        self.Icp_mismatch_weighted_vect.append(self.Icp_unit_mismatch_vect[-1])

        print(self.Icp_mismatch_weighted_vect)



        if (self.Icp - sum(self.Icp_mismatch_weighted_vect))/self.Icp > 0.01:
            print('Warning: Charge Pump currents arent matching with the intended')

        print(f"Icp: {(Icp * 1000):.6f} [mA]")

        # UP/DWN Missmatch
        Inom_up = float(Icp)   * (1- (self.CP_missmatch_avg/2) )
        Inom_dwn = float(Icp)  * (1+ (self.CP_missmatch_avg/2) )

        

        # ===== Noise Bandwidth =====
        
        self.sampleNoise_CP_Freq = self.VCO_freq_expected
        self.SampleNoise_FLTR_Freq = self.VCO_freq_expected

        # ===== CP noise =====
    
        self.gm_up = self.gmId * Inom_up
        self.gm_dwn = self.gmId * Inom_dwn

        self.sigma_i_up = sqrt((4*self.k_B*self.TEMP_K*self.gm_up*self.gamma) * (self.sampleNoise_CP_Freq / 2.0))
        self.sigma_i_dwn = sqrt((4*self.k_B*self.TEMP_K*self.gm_dwn*self.gamma) * (self.sampleNoise_CP_Freq / 2.0))

        self.sigma_1f_up = sqrt(self.CP_fcross / self.sampleNoise_CP_Freq) * self.sigma_i_up
        self.sigma_1f_dwn = sqrt(self.CP_fcross / self.sampleNoise_CP_Freq) * self.sigma_i_dwn

        # ===== CP timing =====
        if Inom_dwn >= Inom_up:
            self.expectedTon = ((Inom_dwn - Inom_up) / Inom_up) * (
                self.PFD_prop_delay + self.rstDelay
            )
        else:
            self.expectedTon = ((Inom_up - Inom_dwn) / Inom_dwn) * (
                self.PFD_prop_delay + self.rstDelay
            )

        print(f"Expected Ton: {self.expectedTon*1e12:.3f} [ps]")

        if self.expectedTon < self.tau_avg:
            print("Warning: Working under CP time constant")

        # ==== CP Missmatches ====
        self.tau = self.DeadTime_rng.normal(self.tau_avg, self.DeadTime_sigma_rel * self.tau_avg, self.multpfb_order)
        self.CP_missmatch = self.CP_InternalMismatch_rng.normal(self.CP_missmatch_avg, self.CP_InternalMismatch_sigma_rel * self.CP_missmatch_avg, self.multpfb_order)

        # ===== Divider check =====
        if self.DIV_PROP_DELAY < (self.REF_period_expected / 10):
            print("Warning: Divider propagation delay is too low for the intended output jitter")


        # ===== Multi-Path Feeback =====
        self.retim_prop_dly = self.retim_sigma_rng.normal(self.retim_FF_avg_dly, self.retim_sigma_rel * self.retim_FF_avg_dly, 5)  # By using N=5 we ensure it works from MASH 1 un ill MASH 111
        self.output_FF_prop_dly = self.output_FF_sigma_rng.normal(self.output_FF_avg_dly, self.output_FF_sigma_rel * self.output_FF_avg_dly, self.multpfb_order)


        print(f'Sigma Retim: {( np.std(self.retim_prop_dly)/np.mean(self.retim_prop_dly) )*100:.3} [%]')
        print(f'Sigma Outpt: {(np.std(self.output_FF_prop_dly)/np.mean(self.retim_prop_dly) )*100:.3} [%]')
        # ==== MASH ====

        self.fracPart = self.Divide_N - int(self.Divide_N)
        self.frac_alpha = int(self.fracPart * (1 << self.frac_width))        # Pass it to fixed-point bit vector

        if self.SDM_order == 1:
            self.mash_width = 2
        else:
            self.mash_width = int(math.ceil(math.log(self.SDM_order, 2))) + 1

        expectedSpur = self.REF_freq * self.fracPart
        print(f'Expected Fractional Spur: {expectedSpur/1e6:.3f} MHz')

        