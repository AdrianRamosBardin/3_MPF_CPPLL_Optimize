import numpy as np
import matplotlib.pyplot as plt

# ============================================================
# Parameters
# ============================================================

I_CP = 1

eps  = 0.2          # ε

eps_sweep = [0.1, 0.3, 0.5, 0.7, 1]
Tvco = 1/1e6        # VCO period

# Filter parameters
enable_filter = False

F0 = 1.0
wz = 2*np.pi*1e6
wp = 2*np.pi*20e6

# ============================================================
# Frequency axis
# ============================================================

f = np.logspace(3, 9, 5000)
w = 2*np.pi*f

plt.figure(figsize=(10,6))

for eps in eps_sweep:
        
    # ============================================================
    # Pulse terms
    # ============================================================

    P_neg = -I_CP * (1 - np.exp(-1j*w*Tvco*eps)) / (1j*w)

    P_pos = (
        eps * I_CP
        * (1 - np.exp(-1j*w*Tvco))
        / (1j*w)
        * np.exp(-1j*w*Tvco*eps)
    )

    P_sum = P_neg + P_pos

    # ============================================================
    # Optional filter
    # ============================================================

    if enable_filter:
        s = 1j*w
        H = F0 * (1 + s/wz) / (s * (1 + s/wp))

        P_neg_f = P_neg * H
        P_pos_f = P_pos * H
        P_sum_f = P_sum * H
    else:
        P_neg_f = P_neg
        P_pos_f = P_pos
        P_sum_f = P_sum

    # ============================================================
    # Plot magnitude
    # ============================================================



    #plt.loglog(f, np.abs(P_neg_f), label='Negative pulse')
    #plt.loglog(f, np.abs(P_pos_f), label='Positive pulse')

    plt.semilogx(f, 20*np.log10(np.abs(P_sum_f)), lw=3, label=f'ε = {eps}')

plt.grid(True, which='both')
plt.xlabel('Frequency [Hz]')
plt.ylabel('Magnitude')
plt.legend()
plt.tight_layout()

'''
# ============================================================
# Plot phase
# ============================================================

plt.figure(figsize=(10,6))

plt.semilogx(f, np.unwrap(np.angle(P_neg_f))*180/np.pi,
             label='Negative pulse')

plt.semilogx(f, np.unwrap(np.angle(P_pos_f))*180/np.pi,
             label='Positive pulse')

plt.semilogx(f, np.unwrap(np.angle(P_sum_f))*180/np.pi,
             lw=3,
             label='Sum')

plt.grid(True, which='both')
plt.xlabel('Frequency [Hz]')
plt.ylabel('Phase [deg]')
plt.legend()
plt.tight_layout()
'''

plt.show()