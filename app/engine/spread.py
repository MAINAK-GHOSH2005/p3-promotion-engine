"""Largest-remainder split of an integer amount across weighted lines.

Ties on the remainder go to the later line, so 1000 across three equal
weights gives 333, 333, 334.
"""


def largest_remainder(total, weights):
    if total < 0:
        raise ValueError("total must be non-negative")
    weight_sum = sum(weights)
    if weight_sum == 0:
        return [0] * len(weights)
    base = [total * w // weight_sum for w in weights]
    remainders = [total * w % weight_sum for w in weights]
    leftover = total - sum(base)
    order = sorted(range(len(weights)), key=lambda i: (-remainders[i], -i))
    for i in order[:leftover]:
        base[i] += 1
    return base
