import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

from scipy import signal
from scipy.interpolate import interp1d

AS_TO_S = 1e-18  # attoseconds -> seconds



import finufft

def load_time_series_csv(csv_path, dedup_by_timestamp=True):
    """
    Loads 2-column CSV: timestamp_as, value
    Returns t_s (seconds), y
    """
    df = pd.read_csv(
        csv_path,
        header=None,
        names=["t_as", "y"],
        sep=r"\s*,\s*",
        engine="python"
    )

    df["t_as"] = pd.to_numeric(df["t_as"], errors="coerce")
    df["y"] = pd.to_numeric(df["y"], errors="coerce")
    df = df.dropna().sort_values("t_as")

    if dedup_by_timestamp:
        df = df.groupby("t_as", as_index=False)["y"].mean()

    t_s = df["t_as"].to_numpy() * AS_TO_S
    y = df["y"].to_numpy()
    return t_s, y


def estimate_min_fs(t_s, method="percentile", q=1.0):
    """
    Estimate a conservative minimum uniform sampling rate fs (Hz)
    from irregular sampling times t_s.

    method:
      - "min"        : fs = 1/min(dt)  (most conservative, sensitive to outliers)
      - "percentile" : fs = 1/percentile(dt, q)  (robust; q in [0,100])
      - "median"     : fs = 1/median(dt) (not safe if dt varies a lot, but useful)
    """
    t_s = np.asarray(t_s)
    t_s = np.unique(t_s)  # ensure increasing unique times

    dt = np.diff(t_s)
    dt = dt[dt > 0]       # remove any zero/negative steps just in case
    if len(dt) == 0:
        raise ValueError("Not enough unique timestamps to estimate dt.")

    if method == "min":
        dt_eff = np.min(dt)
    elif method == "percentile":
        dt_eff = np.percentile(dt, q)
    elif method == "median":
        dt_eff = np.median(dt)
    else:
        raise ValueError("method must be one of: 'min', 'percentile', 'median'")

    if dt_eff <= 0:
        raise ValueError("Effective dt is non-positive; check timestamp data.")

    fs = 1.0 / dt_eff
    return fs


def resample_to_uniform(t_s, y, fs, t_start_s=None, t_stop_s=None,
                        kind="linear", fill_value="extrapolate"):
    """
    Resample irregular (t_s, y) to uniform grid at sampling rate fs (Hz).
    Returns (t_u, y_u), where t_u is uniform time in seconds.

    t_start_s/t_stop_s: optional crop window BEFORE resampling.
    """
    t_s = np.asarray(t_s)
    y = np.asarray(y)

    # sort + unique
    order = np.argsort(t_s)
    t_s = t_s[order]
    y = y[order]
    t_uq, idx_uq = np.unique(t_s, return_index=True)
    y_uq = y[idx_uq]

    # crop
    if t_start_s is None:
        t_start_s = t_uq[0]
    if t_stop_s is None:
        t_stop_s = t_uq[-1]

    mask = (t_uq >= t_start_s) & (t_uq <= t_stop_s)
    t_c = t_uq[mask]
    y_c = y_uq[mask]
    if len(t_c) < 2:
        raise ValueError("Not enough samples in the selected time window to resample.")

    # uniform grid
    dt_u = 1.0 / fs
    n = int(np.floor((t_c[-1] - t_c[0]) / dt_u)) + 1
    t_uniform = t_c[0] + np.arange(n) * dt_u

    # interpolate onto uniform grid
    f = interp1d(t_c, y_c, kind=kind, bounds_error=False, fill_value=fill_value)
    y_uniform = f(t_uniform)

    return t_uniform, y_uniform


def welch_psd(y_u, fs, nperseg=None, noverlap=None, window="hann",
              detrend="constant", scaling="density"):
    """
    Welch PSD using scipy.signal.welch (pwelch equivalent).
    Returns f (Hz), Pxx (units^2/Hz if scaling='density').
    """
    y_u = np.asarray(y_u)

    # default segment length: good general-purpose choice
    if nperseg is None:
        # aim for ~8 segments, but clamp to a reasonable range
        nperseg = min(8192, max(256, len(y_u) // 8))

    f, Pxx = signal.welch(
        y_u,
        fs=fs,
        window=window,
        nperseg=nperseg,
        noverlap=noverlap,
        detrend=detrend,
        scaling=scaling,
        return_onesided=True
    )
    return f, Pxx


def pipeline_fs_resample_psd(csv_path,
                             t_start_s=0.0,
                             t_stop_s=None,
                             fs_method="percentile",
                             fs_q=1.0,
                             fs_factor=1.0,
                             uniform = False,
                             dedup_by_timestamp=True,
                             interp_kind="zero",
                             welch_nperseg=None):
    """
    Full pipeline:
      - load CSV
      - estimate min fs
      - choose fs = fs_factor * fs_min
      - resample uniformly
      - compute Welch PSD
    """
    t_s, y = load_time_series_csv(csv_path, dedup_by_timestamp=dedup_by_timestamp)

    # estimate "minimum needed" fs
    fs_min = estimate_min_fs(t_s, method=fs_method, q=fs_q)
    fs = fs_factor * fs_min

    fs = fs_factor/np.mean(np.diff(t_s))

    # resample
    t_u, y_u = resample_to_uniform(
        t_s, y, fs=fs,
        t_start_s=t_start_s,
        t_stop_s=t_stop_s,
        kind=interp_kind
    )

    y_u = np.array(y_u)
    y_u.astype(np.int64)

    # PSD
    if uniform == True:
        fs = 500e6
        y_u = y

    f, Pxx = welch_psd(y_u, fs=fs, nperseg=welch_nperseg)

    return {
        "fs_min": fs_min,
        "fs_used": fs,
        "t_uniform": t_u,
        "y_uniform": y_u,
        "f": f,
        "Pxx": Pxx
    }

out = pipeline_fs_resample_psd(
    "frac_cppll_SDM_order-3_MASH.csv",
    t_start_s=0, #30e-6,
    fs_method="percentile",
    interp_kind="zero",            # Use "linear" for voltage and "zero" for current 
    fs_q=1,       # robust: ignores the smallest 1% dt outliers
    fs_factor=20,   # use the estimated minimum
    uniform = False
)

out_uniform = pipeline_fs_resample_psd(
    "frac_cppll_SDM_order-3_MASH.csv",
    t_start_s=0, #30e-6,
    fs_method="percentile",
    interp_kind="zero",            # Use "linear" for voltage and "zero" for current 
    fs_q=1.0,       # robust: ignores the smallest 1% dt outliers
    fs_factor=1.0,   # use the estimated minimum
    uniform = True
)

f_uniform = out_uniform["f"]
Pxx_uniform = 10*np.log10(out_uniform["Pxx"])

print("fs_min:", out["fs_min"], "Hz")
print("fs_used:", out["fs_used"], "Hz")

f = out["f"]
Pxx = 10*np.log10(out["Pxx"])



plt.figure(figsize=(10,4))
plt.plot(f, Pxx, label='Resampled Actual Signal', alpha = 0.5, linewidth=2)
plt.plot(f_uniform, Pxx_uniform, label='Uniformly Sampled', alpha = 0.5, linewidth=2)
plt.grid(True, alpha=0.3)
plt.xlabel("Frequency (Hz)")
plt.ylabel("PSD (dBx/Hz)")
plt.xscale('log')
plt.title("Welch PSD")
plt.legend()
plt.tight_layout()
plt.show()

yout = out["y_uniform"]
tout = out["t_uniform"]

yout = yout - np.average(yout)

sigma = np.std(yout)
power_density = (sigma**2)/16e6
dBs = 10*np.log10(power_density)

print(f'Sigma: {sigma} [A]')
print(f'Power Desity: {power_density} [A^2/Hz]')
print(f'Power Desity: {dBs} [dBA/Hz]')


t_s, y = load_time_series_csv("frac_cppll_SDM_order-3_MASH.csv", dedup_by_timestamp=True)



plt.step(t_s, y, where = 'post', label = 'Real Data')
plt.step(tout, yout, where = 'post', label = 'Resampled Data')









plt.tight_layout()
plt.show()
