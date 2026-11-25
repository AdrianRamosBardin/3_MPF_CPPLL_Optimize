from __future__ import unicode_literals

#-- import -----------------------------------------------------------------------------------------

from myhdl import block, always, instances, now 

@block
def write_data_to_file_am(i_lop_RF, dco_fid, enable):
    
 
    #
    # function : write data
    # brief    : write data to csv file
    #

    @always(i_lop_RF.posedge)
    def write_data_to_file_inst():
        currtime = now()        
        if (dco_fid != None):
            dco_fid.write('{timestamp}\n'.format(timestamp = currtime))
 
    return instances() 
 
 
 
 
#-- end of file 'tx_mod.py' ---------------------------------------------------------------------
