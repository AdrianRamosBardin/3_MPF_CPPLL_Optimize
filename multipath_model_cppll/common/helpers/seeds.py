"""Seed derivation and collision checking for the noise sources.

Every noise source gets its seed from one master seed (`param.noise_seed_master`) and a unique
hierarchical name, e.g. "noise_seed_PFD_UP/3" or "noise_seed_up/2/dly_up":

    seed = derive_seed(master, "noise_seed_PFD_UP", 3)

The name is hashed (SHA-256) and fed to numpy's SeedSequence together with the master seed, so
different names give statistically independent 63-bit seeds, and adding a new block never changes
the seeds of the existing ones.

Sub-blocks (e.g. the delay cells inside a CP or PFD) derive their seed from the seed of the block
that instantiates them: `derive_seed(parent_seed, "dly_up")`, see `parameters.sub_seed()`.

Every seed handed to a noise source is registered (`register()`); a seed used twice in the same
simulation is a collision. With seed_mode="derived" that is an error, with seed_mode="manual"
(the hand-written seeds of older versions) it is reported as a warning once.
"""
import hashlib
import os
import sys
import types

import numpy as np

SEED_BITS = 63
_ENV_MODE = "PLLSIM_SEED_MODE"


def derive_seed(master, *path):
    """Deterministic 63-bit seed for `path` (str/int parts) under `master` (int >= 0)."""
    name = "/".join(str(p) for p in path).encode()
    digest = hashlib.sha256(name).digest()
    key = tuple(int.from_bytes(digest[i:i + 4], "little") for i in range(0, 16, 4))
    ss = np.random.SeedSequence(entropy=int(master), spawn_key=key)
    lo, hi = (int(x) for x in ss.generate_state(2, np.uint32))
    return ((hi << 32) | lo) & ((1 << SEED_BITS) - 1)


# ------------------------------------------------------------------------------------------------
# Registry of the seeds used by the current simulation.
# Kept in a single object in sys.modules: this package can currently be imported under two names
# (`common.helpers...` and `multipath_model_cppll.common.helpers...`), which would otherwise give
# two separate registries.
_REG = sys.modules.setdefault("_pllsim_seed_registry", types.ModuleType("_pllsim_seed_registry"))
if not hasattr(_REG, "seeds"):
    _REG.seeds = {}         # seed -> number of noise sources using it
    _REG.warned = False


class SeedCollisionError(RuntimeError):
    pass


def set_seed_mode(mode):
    if mode not in ("derived", "manual"):
        raise ValueError(f"Unknown seed_mode '{mode}' (use 'derived' or 'manual')")
    os.environ[_ENV_MODE] = mode


def get_seed_mode():
    return os.environ.get(_ENV_MODE, "derived")


def reset_registry():
    """Called by config(): a new configuration means a new simulation."""
    _REG.seeds.clear()
    _REG.warned = False


def register(seed):
    n = _REG.seeds.get(seed, 0) + 1
    _REG.seeds[seed] = n
    if n > 1:
        if get_seed_mode() == "derived":
            raise SeedCollisionError(
                f"Noise seed {seed} is used by more than one noise source. Every block must "
                "derive its seed with a unique name (see common/helpers/seeds.py).")
        if not _REG.warned:
            _REG.warned = True
            print(f"[SEEDS] WARNING: noise seed {seed} is shared by several noise sources "
                  "(seed_mode='manual'); their noise is fully correlated.")


def used_seeds():
    return dict(_REG.seeds)
