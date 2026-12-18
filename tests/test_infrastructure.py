"""Noise generators, seed derivation / collision check, parameters, and the run_top output files."""
import io
import json
import os
from contextlib import redirect_stdout

import numpy as np
import pytest

from common.helpers import seeds as seedmod
from common.helpers.noise import noise_buffered, noise_legacy, noise


# ------------------------------------------------------------------------------------------------ noise
@pytest.mark.parametrize("cls", [noise_buffered, noise_legacy])
def test_noise_moments(cls):
    s = cls(3, 32)
    n = 1 << 17
    w = np.array([s.whiteNoiseGenerator() for _ in range(n)])
    u = np.array([s.uniformNoiseGenerator() for _ in range(n)])
    assert abs(w.mean()) < 0.02 and w.var() == pytest.approx(1.0, rel=0.03)
    assert u.min() >= -1.0 and u.max() <= 1.0 and u.var() == pytest.approx(1 / 3, rel=0.03)


@pytest.mark.parametrize("cls", [noise_buffered, noise_legacy])
def test_pink_slope(cls):
    from scipy.signal import welch
    s = cls(4, 32)
    p = np.array([s.pinkNoiseGenerator() for _ in range(1 << 18)])
    f, psd = welch(p, fs=1.0, nperseg=1 << 14)
    m = (f > 1e-3) & (f < 1e-1)
    slope = np.polyfit(np.log10(f[m]), 10 * np.log10(psd[m]), 1)[0]
    assert -13.0 < slope < -9.0                           # ~ -10 dB/dec (Voss-McCartney, 32 rows)


def test_noise_outputs_are_python_floats():
    """numpy scalars must not reach Signal arithmetic (caused a crash with CP noise on)."""
    for cls in (noise_buffered, noise_legacy):
        s = cls(1, 32)
        assert type(s.whiteNoiseGenerator()) is float
        assert type(s.pinkNoiseGenerator()) is float


@pytest.mark.parametrize("cls", [noise_buffered, noise_legacy])
def test_noise_reproducible(cls):
    a, b, c = cls(9, 32), cls(9, 32), cls(10, 32)
    sa = [a.whiteNoiseGenerator() for _ in range(100)]
    assert sa == [b.whiteNoiseGenerator() for _ in range(100)]
    assert sa != [c.whiteNoiseGenerator() for _ in range(100)]


def test_legacy_generator_matches_numpy_randomstate():
    """The legacy source is bit-exact with the original RandomState stream (goldens depend on it)."""
    s = noise_legacy(123, 32)
    rs = np.random.RandomState(123)
    rs.standard_normal(32)                                # the 32 pink rows drawn at construction
    assert s.whiteNoiseGenerator() == float(rs.standard_normal())


# ------------------------------------------------------------------------------------------------ seeds
def test_derive_seed_properties():
    a = seedmod.derive_seed(0, "noise_seed_PFD_UP", 3)
    assert a == seedmod.derive_seed(0, "noise_seed_PFD_UP", 3)                 # deterministic
    assert 0 <= a < 2 ** 63
    others = {seedmod.derive_seed(0, "noise_seed_PFD_UP", i) for i in range(64)}
    others |= {seedmod.derive_seed(1, "noise_seed_PFD_UP", i) for i in range(64)}
    others |= {seedmod.derive_seed(0, "noise_seed_PFD_DWN", i) for i in range(64)}
    assert len(others) == 192


def test_all_parameter_seeds_unique(make_cfg):
    for M in (4, 8, 16):
        p = make_cfg(multpfb_order=M).param
        table = p.seed_table()
        flat = [v for k, v in table.items() if not isinstance(v, list)]
        flat += [x for k, v in table.items() if isinstance(v, list) for x in v]
        assert len(flat) == len(set(flat))
        assert all(len(table[k]) >= M for k in ("noise_seed_PFD_UP", "noise_seed_up", "output_FF_Nseed"))


def test_sub_seeds(make_cfg):
    p = make_cfg().param
    parent = p.noise_seed_up[0]
    kids = {p.sub_seed(parent, n) for n in ("dly_up", "dly_dwn", "dly_mss")}
    assert len(kids) == 3 and parent not in kids
    assert make_cfg(seed_mode="manual").param.sub_seed(parent, "dly_up", manual=0) == 0


def test_explicit_seed_override_is_kept(make_cfg):
    assert make_cfg(noise_seed_VCO=4242).param.noise_seed_VCO == 4242


def test_master_seed_changes_every_seed(make_cfg):
    a, b = make_cfg(noise_seed_master=0).param, make_cfg(noise_seed_master=1).param
    assert a.noise_seed_REF != b.noise_seed_REF and a.noise_seed_up[2] != b.noise_seed_up[2]


def test_collision_raises_in_derived_mode(make_cfg):
    make_cfg()                                            # resets the registry, derived mode
    noise(1234)
    # matched by name: until the project is packaged, the helpers can be imported under two module
    # names (common.helpers.* and multipath_model_cppll.common.helpers.*), giving two class objects
    with pytest.raises(RuntimeError) as e:
        noise(1234)
    assert type(e.value).__name__ == "SeedCollisionError"


def test_collision_only_warns_in_manual_mode(make_cfg):
    make_cfg(seed_mode="manual")
    with redirect_stdout(io.StringIO()) as out:
        noise(77)
        noise(77)
    assert "WARNING" in out.getvalue()


def test_replica_sources_are_not_collisions(make_cfg):
    make_cfg()
    noise(55)
    noise(55, replica=True)


@pytest.mark.parametrize("top", ["mpfb_model_cppll_Pxtn", "mpfb_model_cppll_sweep_sPxtn"])
@pytest.mark.parametrize("M", [4, 5, 8])
def test_no_seed_collisions_in_full_tops(make_cfg, top, M):
    """Every noise source of a full top (including the delay cells inside CPs and PFDs) has its own seed."""
    from myhdl import Signal, block, instances
    from models.ref_clk import ref_model
    mod = __import__(top)
    cfg = make_cfg(multpfb_order=M, noiseEn_ALL=True)

    @block
    def tb():
        clk, vco, en = Signal(bool(0)), Signal(bool(0)), Signal(bool(0))
        a = ref_model(cfg=cfg, noiseEn=True, o_clk=clk)
        b = mod.cppll_top(cfg=cfg, i_ref_clk=clk, o_vco_clk_p=vco, i_MASH_en=en)
        return instances()

    seedmod.reset_registry()
    with redirect_stdout(io.StringIO()):
        tb()
    used = seedmod.used_seeds()
    assert max(used.values()) == 1
    assert sum(used.values()) >= 9 * M                    # every path has its PFD, CP and FF sources


# ------------------------------------------------------------------------------------------------ parameters
@pytest.mark.parametrize("M", [1, 2, 5, 8])
def test_binary_cp_weights(make_cfg, M):
    p = make_cfg(multpfb_order=M).param
    w = np.array(p.Icp_mismatch_weighted_vect) / p.Icp
    expected = [2.0 ** -(i + 1) for i in range(M - 1)] + [2.0 ** -(M - 1)]
    assert np.allclose(w, expected) and w.sum() == pytest.approx(1.0)


def test_noise_switches(make_cfg):
    p = make_cfg(noiseEn_ALL=True, noiseEn_CP=False).param
    assert p.noise_on("REF") and p.noise_on("MPFB") and not p.noise_on("CP")
    assert not make_cfg(noiseEn_ALL=False).param.noise_on("REF")


def test_unknown_override_rejected(make_cfg):
    with pytest.raises(ValueError):
        make_cfg(not_a_parameter=1)


def test_integer_divide_ratio_has_no_fraction(make_cfg):
    p = make_cfg(Divide_N=50.0).param
    assert p.frac_alpha == 0 and p.VCO_center_freq == 50 * p.REF_freq


def test_config_survives_pickling(make_cfg):
    """Sweeps send configs to worker processes; the noise settings must come along."""
    import pickle
    cfg = make_cfg(noise_impl="legacy", seed_mode="manual")
    os.environ["PLLSIM_NOISE_IMPL"] = "buffered"
    cfg2 = pickle.loads(pickle.dumps(cfg))
    assert os.environ["PLLSIM_NOISE_IMPL"] == "legacy" and cfg2.param.seed_mode == "manual"


# ------------------------------------------------------------------------------------------------ run_top
def test_run_top_writes_csv_and_json(tmp_path, make_cfg):
    from common.helpers.run_top import run_top
    import mpfb_model_cppll_Pxtn as top
    cfg = make_cfg(Divide_N=50.0)
    with redirect_stdout(io.StringIO()):
        stamps, meta = run_top(top.cppll_top, overrides={"Divide_N": 50.0}, cycles=200,
                               file_name="t", cfg=cfg, mash_enable_s=1.0, out_dir=str(tmp_path))
    csv = np.loadtxt(tmp_path / "t.csv", dtype=np.int64)
    assert np.array_equal(csv, np.frombuffer(stamps, dtype=np.int64))
    info = json.load(open(tmp_path / "t.json"))
    assert info["vco_edges"] == len(csv) and info["cycles"] == 200
    assert set(info["seeds"]) >= {"noise_seed_REF", "output_FF_Nseed"}
