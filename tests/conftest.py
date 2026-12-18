"""pytest set-up shared by all tests: import paths, golden-file handling, a config factory.

    pytest                      fast suite (default; slow tests deselected in pytest.ini)
    pytest -m slow              slow statistical tests only
    pytest -m "slow or not slow"   everything
    pytest --regen-golden       rewrite the golden reference files (after an INTENDED behaviour change)
    pytest -n auto              run in parallel (pytest-xdist)
"""
import io
import os
import sys
from contextlib import redirect_stdout

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIM_DIR = os.path.join(ROOT, "multipath_model_cppll")
EXAMPLES_DIR = os.path.join(ROOT, "examples")
GOLDEN_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden")
for p in (SIM_DIR, EXAMPLES_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)
os.environ.setdefault("JENKINS_HOME", "1")          # no tqdm progress bars


def pytest_addoption(parser):
    parser.addoption("--regen-golden", action="store_true", default=False,
                     help="rewrite golden reference files instead of comparing against them")


@pytest.fixture
def golden(request):
    """golden(name, array): compare `array` bit-exactly with tests/golden/<name>.npy (or rewrite it)."""
    regen = request.config.getoption("--regen-golden")

    def check(name, arr):
        arr = np.asarray(arr)
        path = os.path.join(GOLDEN_DIR, name + ".npy")
        if regen or not os.path.exists(path):
            os.makedirs(GOLDEN_DIR, exist_ok=True)
            np.save(path, arr)
            if not regen:
                pytest.skip(f"golden {name} did not exist: created it, rerun to compare")
            return
        ref = np.load(path)
        if ref.shape != arr.shape or not np.array_equal(ref, arr):
            n = min(len(ref), len(arr))
            diff = np.nonzero(ref[:n] != arr[:n])[0]
            where = f"first difference at index {diff[0]}: golden {ref[diff[0]]} vs now {arr[diff[0]]}" \
                if len(diff) else f"length {len(arr)} vs golden {len(ref)}"
            pytest.fail(f"result differs from golden '{name}' ({where}). If the change is intended, "
                        f"rerun with --regen-golden and commit the new golden file.")
    return check


# Explicit settings so tests never depend on the (frequently edited) defaults in parameters.py
BASE = {
    "noiseEn_ALL": False,
    "noiseEn_REF": True, "noiseEn_VCO": True, "noiseEn_CP": True, "noiseEn_FLT": True,
    "noiseEn_PFD": True, "noiseEn_DIV": True, "noiseEn_MPFB": True,
    "CP_sigma_rel": 0.0, "retim_sigma_rel": 0.0, "output_FF_sigma_rel": 0.0,
    "CP_missmatch_avg": 0.0, "tau_avg": 0,
    "noise_impl": "buffered", "seed_mode": "derived",
    "noise_seed_master": 0, "mismatch_seed_master": 0,
}


@pytest.fixture
def make_cfg():
    """make_cfg(**overrides) -> config object built from BASE + overrides (parameter printouts hidden)."""
    def build(**overrides):
        with redirect_stdout(io.StringIO()):
            from config.parameters import parameters
            from config.config import config
            ov = dict(BASE)
            ov.update(overrides)
            return config(parameters(overrides=ov))
    return build


def run_tb(tb_block):
    """Elaborate and run a myhdl test bench block until it raises StopSimulation (output hidden).

    The seed-collision registry is reset first: each elaboration is a new simulation, even when it reuses
    a config object."""
    from common.helpers.seeds import reset_registry
    reset_registry()
    with redirect_stdout(io.StringIO()):
        t = tb_block()
        t.config_sim(trace=False)
        t.run_sim()
        t.quit_sim()
