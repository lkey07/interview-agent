"""Agreement and accuracy metrics for UC-06 (no numpy dependency)."""

from __future__ import annotations

import math
from itertools import permutations
from statistics import fmean


def mae(predicted: list[float], gold: list[float]) -> float | None:
    pairs = [(p, g) for p, g in zip(predicted, gold) if p is not None and g is not None]
    return round(fmean(abs(p - g) for p, g in pairs), 3) if pairs else None


def within_one(predicted: list[float], gold: list[float]) -> float | None:
    pairs = [(p, g) for p, g in zip(predicted, gold) if p is not None and g is not None]
    return round(sum(abs(p - g) <= 1 for p, g in pairs) / len(pairs), 3) if pairs else None


def krippendorff_alpha(units: list[list[float | None]], metric: str = "interval") -> float | None:
    """Krippendorff's alpha for units x raters, missing values as None.

    metric: "interval" (squared difference) or "nominal".
    """
    def delta(a, b):
        return (a - b) ** 2 if metric == "interval" else float(a != b)

    pairable = [[v for v in unit if v is not None] for unit in units]
    pairable = [unit for unit in pairable if len(unit) >= 2]
    n = sum(len(unit) for unit in pairable)
    if n <= 1:
        return None
    observed = sum(
        sum(delta(a, b) for a, b in permutations(unit, 2)) / (len(unit) - 1) for unit in pairable
    ) / n
    values = [v for unit in pairable for v in unit]
    expected = sum(delta(a, b) for a, b in permutations(values, 2)) / (n * (n - 1))
    if expected == 0:
        return 1.0
    return round(1 - observed / expected, 3)


def icc_2_1(units: list[list[float]]) -> float | None:
    """ICC(2,1): two-way random effects, absolute agreement, single rater (complete units only)."""
    rows = [unit for unit in units if all(v is not None for v in unit)]
    if len(rows) < 2:
        return None
    n, k = len(rows), len(rows[0])
    grand = fmean(v for row in rows for v in row)
    row_means = [fmean(row) for row in rows]
    col_means = [fmean(row[j] for row in rows) for j in range(k)]
    ss_rows = k * sum((m - grand) ** 2 for m in row_means)
    ss_cols = n * sum((m - grand) ** 2 for m in col_means)
    ss_total = sum((v - grand) ** 2 for row in rows for v in row)
    ss_error = ss_total - ss_rows - ss_cols
    ms_rows = ss_rows / (n - 1)
    ms_cols = ss_cols / (k - 1) if k > 1 else 0
    ms_error = ss_error / ((n - 1) * (k - 1)) if k > 1 else 0
    denominator = ms_rows + (k - 1) * ms_error + k * (ms_cols - ms_error) / n
    if denominator == 0 or math.isnan(denominator):
        return None
    return round((ms_rows - ms_error) / denominator, 3)


def wilcoxon_signed_rank(diffs: list[float]) -> dict | None:
    """Two-sided Wilcoxon signed-rank test on paired differences (zeros dropped, Pratt not used).

    Exact p-value by enumerating sign assignments for up to 16 non-zero differences, normal
    approximation with tie correction above that. Returns None when every difference is zero.
    """
    nonzero = [d for d in diffs if d != 0]
    n = len(nonzero)
    if n == 0:
        return None
    order = sorted(range(n), key=lambda i: abs(nonzero[i]))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(nonzero[order[j + 1]]) == abs(nonzero[order[i]]):
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    w_plus = sum(r for r, d in zip(ranks, nonzero) if d > 0)
    total = n * (n + 1) / 2
    w = min(w_plus, total - w_plus)
    if n <= 16:
        count = 0
        for mask in range(1 << n):
            s = sum(ranks[i] for i in range(n) if mask >> i & 1)
            if min(s, total - s) <= w + 1e-9:
                count += 1
        p = count / (1 << n)
    else:
        mean = total / 2
        ties = {}
        for r in ranks:
            ties[r] = ties.get(r, 0) + 1
        var = n * (n + 1) * (2 * n + 1) / 24 - sum(t ** 3 - t for t in ties.values()) / 48
        z = (abs(w_plus - mean) - 0.5) / math.sqrt(var) if var > 0 else 0.0
        p = math.erfc(z / math.sqrt(2))
    return {"n_nonzero": n, "w_plus": w_plus, "p_value": round(min(1.0, p), 4)}
