#-- import -----------------------------------------------------------------------------------------
from __future__ import print_function
from __future__ import division
from __future__ import unicode_literals

from builtins import range
from myhdl import *
from tqdm import tqdm
import os

@block
def driver(i_clk, i_SIMULATION_CYCLES):

    #
    # function : driver 
    # brief    : Generate the stimuli for the DUT
    #
    isRunFromJenkins = os.getenv('JENKINS_HOME', False)
    @instance
    def driver():
        for n in tqdm(range(i_SIMULATION_CYCLES), disable=isRunFromJenkins):
            yield i_clk.posedge
        raise StopSimulation                      
    
    return instances()