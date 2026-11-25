from mpfb_model_cppll_sweep_sPxtn import runSim
#from mpfb_model_cppll_sweep_Pxtn import runSim

from multiprocessing import Process

from config.parameters import parameters
from config.config import config

from itertools import product
'''
sweeps = {
    "CP_sigma_rel"      : [0.1/100, 0.2/100, 0.3/100, 0.4/100, 0.5/100, 0.6/100, 0.7/100, 0.8/100, 0.9/100, 1.0/100],

}
'''

sweeps = {
    "multpfb_order"     : [4, 5, 6, 7, 8, 9 , 10],
    "SDM_order"         : [1, 2, 3]

}

keys = list(sweeps.keys())


if __name__ == "__main__":

    processes = []


    for values in product(*sweeps.values()):

        overrides = dict(zip(keys, values))

        cfg = config(parameters(overrides=overrides))

        proc = Process(
            target=runSim,
            args=(cfg, overrides)
        )

        processes.append(proc)

    for proc in processes:
        proc.start()

    for proc in processes:
        proc.join()

    print("All simulations completed!")



'''
if __name__ == "__main__":

    cfgs = []
    for value in parameter_key_sweepValues_0:
        cfg   = config(parameters(overrides={parameter_key_0: value}))
        cfgs.append(cfg)

    procss = []
    for paramter_config, val in zip(cfgs ,parameter_key_sweepValues_0):
        proc = Process(target=runSim, args=(paramter_config,parameter_key_0, val,))
        procss.append(proc)
    
    for proc in procss:
        proc.start()

    for proc in procss:
        proc.join()

    print("All simulations completed!")
'''