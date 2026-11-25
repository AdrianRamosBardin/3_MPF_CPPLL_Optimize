from fractional_model_cppll.fractional_model_cppll import runSim
from multiprocessing import Process

NoiseSources = ["FULL", "REF", "VCO", "FLT"]

if __name__ == "__main__":

    procss = []
    for noiseSource in NoiseSources:
        proc = Process(target=runSim, args=(noiseSource,))
        procss.append(proc)
    
    for proc in procss:
        proc.start()

    for proc in procss:
        proc.join()

    print("All simulations completed!")
