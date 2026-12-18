"""Debug: record every MPFB feedback clock and the CP currents to see where a single FF's jitter goes."""
import io, os, sys
from contextlib import redirect_stdout
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "multipath_model_cppll"))
os.environ["JENKINS_HOME"] = "1"
M = int(sys.argv[1]); K = int(sys.argv[2]); CYC = int(sys.argv[3]) if len(sys.argv) > 3 else 1500
with redirect_stdout(io.StringIO()):
    from myhdl import Signal, always, block, instances, now
    import models.multipath_selector as ms
    import mpfb_model_cppll_Pxtn as top
    from config.parameters import parameters
    from config.config import config
    from models.ref_clk import ref_model
    from common.helpers.driver import driver
fb_edges = {}
orig_out = ms.out_jitter_FF
@block
def out_jitter_FF(cfg, noiseEn, ID, i_D, i_clk, o_Q):
    inner = orig_out(cfg, noiseEn and ID == K, ID, i_D, i_clk, o_Q)
    lst = fb_edges.setdefault(ID, [])
    @always(o_Q.posedge)
    def rec():
        lst.append(now())
    return instances()
ms.out_jitter_FF = out_jitter_FF
orig_ret = ms.retim_jitter_FF
@block
def retim_jitter_FF(cfg, noiseEn, ID, i_D, i_clk, o_Q):
    return orig_ret(cfg, False, ID, i_D, i_clk, o_Q)
ms.retim_jitter_FF = retim_jitter_FF
ov = {"noiseEn_ALL": True, "noiseEn_REF": False, "noiseEn_VCO": False, "noiseEn_CP": False, "noiseEn_FLT": False,
      "noiseEn_PFD": False, "noiseEn_DIV": False, "noiseEn_MPFB": True, "retim_sigma_rel": 0.0,
      "output_FF_sigma_rel": 0.0, "CP_sigma_rel": 0.0, "SDM_order": 1, "multpfb_order": M, "Divide_N": 50.0}
with redirect_stdout(io.StringIO()):
    cfg = config(parameters(overrides=ov))
ref_edges = []
@block
def tb():
    clk, vco, en = Signal(bool(0)), Signal(bool(0)), Signal(bool(0))
    a = ref_model(cfg=cfg, noiseEn=False, o_clk=clk)
    b = top.cppll_top(cfg=cfg, i_ref_clk=clk, o_vco_clk_p=vco, i_MASH_en=en)
    c = driver(i_clk=clk, i_SIMULATION_CYCLES=CYC)
    @always(clk.posedge)
    def r():
        ref_edges.append(now())
    return instances()
with redirect_stdout(io.StringIO()):
    t = tb(); t.config_sim(trace=False); t.run_sim(); t.quit_sim()
ref = np.array(ref_edges[500:1400])
print(f"M={M}, noisy FF={K}: weights {np.round(np.array(cfg.param.Icp_mismatch_weighted_vect)/cfg.param.Icp, 4)}")
for i in range(M):
    e = np.array(fb_edges[i])
    idx = np.searchsorted(e, ref - 2e9)   # fb edge near each ref edge
    d = (e[np.clip(idx, 0, len(e) - 1)] - ref) / 1e3
    print(f"  FB{i}: {len(e):5d} edges   fb-ref: mean {d.mean():9.2f} fs   std {d.std():7.2f} fs")
