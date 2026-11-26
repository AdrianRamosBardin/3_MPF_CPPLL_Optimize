from builtins import object

try:
    from multipath_model_cppll.common.helpers.noise import set_noise_impl, set_noise_seed_offset
    from multipath_model_cppll.common.helpers.seeds import set_seed_mode, reset_registry
except ImportError:
    from common.helpers.noise import set_noise_impl, set_noise_seed_offset
    from common.helpers.seeds import set_seed_mode, reset_registry


class config(object):

    def __init__(self, Param):

        print("load self.param to config")
        self.param = Param
        self._apply_global_settings()

        # settings linked to register values
        print("[CONFIG] initialized - (multipath model cppll version)")

    def _apply_global_settings(self):
        # Module-level settings derived from the parameters (noise generator implementation)
        set_noise_impl(getattr(self.param, "noise_impl", "buffered"))
        set_noise_seed_offset(getattr(self.param, "noise_seed_offset", 0))
        set_seed_mode(getattr(self.param, "seed_mode", "derived"))
        reset_registry()                # new configuration = new simulation: start the seed collision check

    def __setstate__(self, state):
        # Re-apply module-level settings in multiprocessing workers (spawn/forkserver unpickle cfg)
        self.__dict__.update(state)
        self._apply_global_settings()
