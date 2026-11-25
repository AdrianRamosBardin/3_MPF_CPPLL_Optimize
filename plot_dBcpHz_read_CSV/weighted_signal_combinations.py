import argparse
from itertools import product
from collections import Counter
import numpy as np
import matplotlib.pyplot as plt

CODE_TO_FACTOR = {"00": 0, "01": 1, "10": 2, "11": 4}


def enumerate_combinations(M):
    """Return (codes, summed_value) for M-1 weighted signals."""
    if M < 2:
        raise ValueError("M must be at least 2, since the number of signals is M-1.")

    number_of_signals = M - 1
    results = []

    for codes in product(CODE_TO_FACTOR, repeat=number_of_signals):
        value = sum(
            CODE_TO_FACTOR[code] / (2 ** signal_number)
            for signal_number, code in enumerate(codes, start=1)
        )
        results.append((codes, value))

    return results


def print_results(M, results):
    print(f"M = {M}")
    print(f"Signals = {M - 1}")
    print(f"Total combinations = 4^({M - 1}) = {len(results)}\n")

    headings = [f"S{i}" for i in range(1, M)]
    print("  ".join(f"{h:>4}" for h in headings) + "    Sum")
    print("-" * (6 * (M - 1) + 10))
    for codes, value in results:
        code_text = "  ".join(f"{code:>4}" for code in codes)
        print(f"{code_text}    {value:g}")


def plot_results(M, results):
    values = np.array([value for _, value in results])
    sorted_values = np.sort(values)
    multiplicities = Counter(values)
    unique_values = np.array(sorted(multiplicities))
    counts = np.array([multiplicities[v] for v in unique_values])

    fig, axes = plt.subplots(2, 1, figsize=(10, 8), constrained_layout=True)

    axes[0].plot(np.arange(len(sorted_values)), sorted_values, ".-")
    axes[0].set_title(f"All summed values for M={M}")
    axes[0].set_xlabel("Combination index after sorting")
    axes[0].set_ylabel("Summed value")
    axes[0].grid(True, alpha=0.3)

    step = 1 / (2 ** (M - 1))
    axes[1].bar(unique_values, counts, width=0.8 * step)
    axes[1].set_title("Multiplicity of each distinct summed value")
    axes[1].set_xlabel("Summed value")
    axes[1].set_ylabel("Number of combinations")
    axes[1].grid(True, axis="y", alpha=0.3)

    plt.show()


def main():
    parser = argparse.ArgumentParser(
        description="Enumerate and plot weighted 2-bit signal combinations."
    )
    parser.add_argument("-M", type=int, default=4, help="M value; signals = M-1")
    args = parser.parse_args()

    results = enumerate_combinations(args.M)
    print_results(args.M, results)
    plot_results(args.M, results)


if __name__ == "__main__":
    main()
