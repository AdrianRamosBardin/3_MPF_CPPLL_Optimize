import numpy as np
import matplotlib.pyplot as plt

'''
[np.float64(0.011647279570036412), np.float64(0.005823639785018206), np.float64(0.002911819892509103), np.float64(0.0014559099462545515), np.float64(0.0014559099462545515)]
[np.float64(0.011634581565132853), np.float64(0.005836995564123128), np.float64(0.0029092110461831173), np.float64(0.0014648405419758872), np.float64(0.0014545607826047155)]
[np.float64(0.011644739969055701), np.float64(0.005826310940839191), np.float64(0.002911298123243906), np.float64(0.0014576960653988186), np.float64(0.0014556401135245843)]
[np.float64(0.011621883560229295), np.float64(0.0058503513432280494), np.float64(0.0029066021998571325), np.float64(0.001473771137697223), np.float64(0.0014532116189548796)]
[np.float64(0.011596487550422176), np.float64(0.005877062901437893), np.float64(0.002901384507205162), np.float64(0.0014916323291398943), np.float64(0.0014505132916552079)]
[np.float64(0.011520299521000825), np.float64(0.005957197576067423), np.float64(0.0028857314292492497), np.float64(0.0015452159034679085), np.float64(0.0014424183097561923)]
[np.float64(0.011647279570036412), np.float64(0.005823639785018206), np.float64(0.002911819892509103), np.float64(0.0014559099462545515), np.float64(0.0014559099462545515)]
[np.float64(0.011644739969055701), np.float64(0.005826310940839191), np.float64(0.002911298123243906), np.float64(0.0014576960653988186), np.float64(0.0014556401135245843)]
[np.float64(0.011634581565132853), np.float64(0.005836995564123128), np.float64(0.0029092110461831173), np.float64(0.0014648405419758872), np.float64(0.0014545607826047155)]
[np.float64(0.011621883560229295), np.float64(0.0058503513432280494), np.float64(0.0029066021998571325), np.float64(0.001473771137697223), np.float64(0.0014532116189548796)]
[np.float64(0.011596487550422176), np.float64(0.005877062901437893), np.float64(0.002901384507205162), np.float64(0.0014916323291398943), np.float64(0.0014505132916552079)]
[np.float64(0.011520299521000825), np.float64(0.005957197576067423), np.float64(0.0028857314292492497), np.float64(0.0015452159034679085), np.float64(0.0014424183097561923)]

'''

# Binary-weighted IDAC currents, ordered from LSB to MSB
weights  = [np.float64(0.0021256119400786706), np.float64(0.0010688716689304337), np.float64(0.0005375048042534118), np.float64(0.00026531115192291376), np.float64(0.00013445884553613338), np.float64(6.637955350108345e-05), np.float64(3.41264274866709e-05), np.float64(3.250457054186142e-05)]
weights = weights[::-1][1:]
print(weights)
Iu = 33.309150 * 1e-6

# ============================================================
# Build transfer characteristic
# ============================================================

n_bits = len(weights)
n_codes = 2**n_bits

codes = np.arange(n_codes)

bits = ((codes[:, None] >> np.arange(n_bits)) & 1)

Iout = bits @ weights

# ============================================================
# Ideal DAC characteristic from ideal unit current
# ============================================================

Iout_ideal = codes * Iu

# ============================================================
# Static errors
# ============================================================

error_A = Iout - Iout_ideal

# INL relative to ideal unit current
INL = error_A / Iu

# DNL relative to ideal code step
DNL = []
Yout = Iout / Iu
for i in range(1, len(Yout)):
    DNL.append( (Yout[i]-Yout[i-1]-1) )
DNL = np.array(DNL)

# Gain error
gain_error = (Iout[-1] - Iout_ideal[-1]) / Iout_ideal[-1]

# Offset error
offset_error = Iout[0] - Iout_ideal[0]

# ============================================================
# Summary
# ============================================================

max_inl = np.max(np.abs(INL))
max_dnl = np.max(np.abs(DNL))

print("========== DAC LINEARITY REPORT ==========")
print(f"Resolution              : {n_bits} bits")
print(f"Ideal LSB (Iu)          : {Iu:.6e} A")
print(f"Measured FS current     : {Iout[-1]:.6e} A")
print(f"Ideal FS current        : {Iout_ideal[-1]:.6e} A")

print()

print(f"Offset error            : {offset_error:.6e} A")
print(f"Gain error              : {100*gain_error:.3f} %")
print()

print(f"Max |INL|               : {max_inl:.3f} LSB")
print(f"Max |DNL|               : {max_dnl:.3f} LSB")
print()

print(f"INL < 1 LSB ?           : {max_inl < 1.0}")
print(f"DNL < 1 LSB ?           : {max_dnl < 1.0}")
print(f"Monotonic ?             : {np.all(DNL > -1)}")

# ============================================================
# Optional: separate gain and mismatch contributions
# ============================================================

# Best-fit gain correction
gain_fit = np.polyfit(codes, Iout, 1)

Iout_fit = np.polyval(gain_fit, codes)

INL_no_gain = (Iout - Iout_fit) / Iu

print()
print("Removing offset and gain:")
print(
    f"Max |INL| after gain correction : "
    f"{np.max(np.abs(INL_no_gain)):.3f} LSB"
)

# ============================================================
# Plots
# ============================================================

fig, ax = plt.subplots(3, 1, figsize=(10, 10))

ax[0].step(codes, Iout * 1e3, label="Measured")
ax[0].plot(codes, Iout_ideal * 1e3, "--", label="Ideal")
ax[0].set_title("Transfer Characteristic")
ax[0].set_ylabel("Current [mA]")
ax[0].grid(True)
ax[0].legend()

ax[1].step(codes, INL)
ax[1].axhline(0.5, c='r', ls='--')
ax[1].axhline(-0.5, c='r', ls='--')
ax[1].set_title("INL")
ax[1].set_ylabel("LSB")
ax[1].grid(True)

ax[2].step(np.arange(1, n_codes), DNL, where='mid')
ax[2].axhline(0.5, c='r', ls='--')
ax[2].axhline(-0.5, c='r', ls='--')
ax[2].set_title("DNL")
ax[2].set_ylabel("LSB")
ax[2].set_xlabel("Code")
ax[2].grid(True)

plt.tight_layout()
plt.show()