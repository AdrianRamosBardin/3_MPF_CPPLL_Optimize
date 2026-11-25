from __future__ import unicode_literals

#-- import -----------------------------------------------------------------------------------------

from myhdl import block, always, instances, now 

@block
def write_data_to_file_val(i_signal, i_value, signal_fid, enable):
    
 
    #
    # function : write data
    # brief    : write data to csv file
    #

    @always(i_signal)
    def write_data_to_file_inst():
        currtime = now()        
        if (signal_fid != None):
            signal_fid.write('{timestamp}, {v}\n'.format(timestamp = currtime, v=float(i_value)))
 
    return instances() 
 
 
 
 
#-- end of file 'tx_mod.py' ---------------------------------------------------------------------
