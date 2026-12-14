"""Exact conditional signed-rank/sign inference, including ties and zeros."""
from fractions import Fraction
from math import comb


def probability(value):
    value = Fraction(value)
    return {"numerator": value.numerator, "denominator": value.denominator,
            "fraction": str(value), "decimal": float(value)}


def signed_rank(differences):
    values = [d for d in differences if d]
    ordered = sorted(range(len(values)), key=lambda i: abs(values[i]))
    weights = [0]*len(values)
    i = 0
    while i < len(ordered):
        j = i+1
        while j < len(ordered) and abs(values[ordered[j]]) == abs(values[ordered[i]]):
            j += 1
        for index in ordered[i:j]:
            weights[index] = i+1+j
        i = j
    distribution = [0]*(sum(weights)+1)
    distribution[0] = 1
    reached = 0
    for weight in weights:
        for total in range(reached, -1, -1):
            distribution[total+weight] += distribution[total]
        reached += weight
    denominator = 1 << len(values)
    assert sum(distribution) == denominator
    observed = sum(w for w, d in zip(weights, values) if d > 0)
    lower = sum(distribution[:observed+1])
    upper = sum(distribution[observed:])
    p = min(Fraction(1), Fraction(2*min(lower, upper), denominator))
    return {"nonzero_pairs": len(values), "zeros": len(differences)-len(values),
            "twice_ranks": weights, "w_plus": probability(Fraction(observed, 2)),
            "w_minus": probability(Fraction(sum(weights)-observed, 2)),
            "sign_assignments": denominator, "lower_tail_assignments": lower,
            "upper_tail_assignments": upper, "two_sided_p": probability(p),
            "one_sided_savings_p": probability(Fraction(upper, denominator))}


def sign_test(differences):
    values = [d for d in differences if d]
    wins = sum(d > 0 for d in values)
    n = len(values)
    lower = sum(comb(n, k) for k in range(wins+1))
    upper = sum(comb(n, k) for k in range(wins, n+1))
    return probability(min(Fraction(1), Fraction(2*min(lower, upper), 1 << n)))


def holm(p_values):
    adjusted = [Fraction(0)]*len(p_values)
    running = Fraction(0)
    for order, index in enumerate(sorted(range(len(p_values)), key=p_values.__getitem__)):
        running = max(running, min(Fraction(1), (len(p_values)-order)*p_values[index]))
        adjusted[index] = running
    return adjusted
