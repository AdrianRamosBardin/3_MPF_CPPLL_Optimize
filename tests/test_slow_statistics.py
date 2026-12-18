"""Slow statistical regression tests (minutes). Not run by default:  pytest -m slow  [-n auto]

They check physics results that a refactor could silently break without changing any golden file
in an obvious way (e.g. after regenerating goldens):
  * MPFB output-FF noise law  (docs/studies/mpfb_ff_noise.md):  Σw² averaging, FF0 share, PFD/FF gap
  * multisource sweep: the single-source contributions add up (in power) to the all-sources run
"""
import math
import os

import numpy as np
import pytest

pytestmark = pytest.mark.slow

CYCLES = 15000
SEEDS = (0, 1)


def _mean_db(values_db):
    return 10 * math.log10(np.mean([10 ** (v / 10) for v in values_db]))


@pytest.fixture(scope="module")
def ff_cases():
    import mpfb_ff_noise as st
    out = {}
    out["ind"] = _mean_db([st.run_case(5, CYCLES, seed=s) for s in SEEDS])
    out["cor"] = _mean_db([st.run_case(5, CYCLES, correlated=True, seed=s) for s in SEEDS])
    out["ff0"] = _mean_db([st.run_case(5, CYCLES, out_ff=[0], seed=s) for s in SEEDS])
    out["pfd"] = _mean_db([st.run_case(5, CYCLES, block_name="PFD", seed=s) for s in SEEDS])
    return out


def test_independent_ffs_average_by_sum_w2(ff_cases):
    theory = 10 * math.log10(1 / 3 + (2 / 3) * 4.0 ** -4)                  # M = 5: -4.74 dB
    assert ff_cases["ind"] - ff_cases["cor"] == pytest.approx(theory, abs=1.2)


def test_msb_flip_flop_dominates(ff_cases):
    share = 10 ** ((ff_cases["ff0"] - ff_cases["ind"]) / 10)
    assert 0.6 < share < 0.9                                                 # theory 0.744


def test_pfd_noise_is_8db_above_ff_noise(ff_cases):
    assert ff_cases["pfd"] - ff_cases["ind"] == pytest.approx(8.0, abs=1.2)


def test_multisource_contributions_add_up(tmp_path, monkeypatch):
    import multiSource_Sweep as ms
    monkeypatch.chdir(tmp_path)                                              # run_top writes files to cwd
    res = {}
    for src in ("NONE", "REF", "VCO", "CP", "FLT", "PFD", "MPFB", "FULL"):
        r, err = ms.run_point("mpfb_model_cppll_Pxtn", src, 0, "integer", 4000, {})
        assert err is None, err
        res[src] = r["jitter_fs"]
    assert res["NONE"] < 1e-3
    rss = math.sqrt(sum(res[s] ** 2 for s in ("REF", "VCO", "CP", "FLT", "PFD", "MPFB")))
    assert rss == pytest.approx(res["FULL"], rel=0.15)
