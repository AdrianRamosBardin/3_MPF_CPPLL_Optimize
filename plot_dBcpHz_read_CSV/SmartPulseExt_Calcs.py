from collections import defaultdict
from itertools import product

CODE_TO_FACTOR = {
    "00": 0,
    "01": 1,
    "10": 2,
    "11": 4,
}


def enumerate_combinations(M):
    """Return (codes, summed_value) for M-1 weighted signals."""

    if M < 2:
        raise ValueError(
            "M must be at least 2, since the number of signals is M-1."
        )

    number_of_signals = M - 1
    results = []

    for codes in product(CODE_TO_FACTOR, repeat=number_of_signals):
        value = sum(
            CODE_TO_FACTOR[code] / (2 ** signal_number)
            for signal_number, code in enumerate(codes, start=1)
        )

        results.append((codes, value))

    return results



def create_fixed_point_LUT(results, M):
    """
    Group all output combinations according to their fixed-point input.

    LUT[fixed_point_value] = [
        combination_0,
        combination_1,
        ...
    ]

    Each combination is a tuple of M-1 integers, where each integer
    represents one 2-bit output signal.
    """

    FRAC_WIDTH = M - 1
    LUT = defaultdict(list)

    for codes, weighted_sum in results:

        # Convert weighted sum into its integer fixed-point representation.
        fixed_point_value = int(round(weighted_sum * (1 << FRAC_WIDTH)))

        # Convert strings such as ("01", "10", "11")
        # into integers such as (1, 2, 3).
        output_combination = tuple(
            int(code, 2)
            for code in codes
        )

        LUT[fixed_point_value].append(output_combination)

    return dict(LUT)







M = 4

results = enumerate_combinations(M)

LUT = create_fixed_point_LUT(
    results=results,
    M=M,
)

print(LUT)