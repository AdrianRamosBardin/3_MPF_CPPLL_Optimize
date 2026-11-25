from builtins import object
from myhdl import * 
#from basic_model_adpllconfig.parameters import *
from math import floor, sqrt


class config(object):

    def __init__(self, Param):
        
        print("load self.param to config")
        self.param = Param

        # settings linked to register values
        print("[CONFIG] initialized - (multipath model cppll version)")
