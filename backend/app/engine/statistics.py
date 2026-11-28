"""Deterministic statistical helpers for experiment trustworthiness checks."""

from __future__ import annotations

import math
from dataclasses import dataclass

# Smallest positive normal IEEE-754 float64 value used as a floor when representing
# nonzero tail probabilities that underflow float64 precision.
_MIN_POSITIVE_FLOAT = 2.2250738585072014e-308


@dataclass
class SRMResult:
    chi2_statistic: float
    degrees_of_freedom: int
    p_value: float
    p_value_log10: float
    p_value_display: str
    is_imbalanced: bool
    max_deviation_pct: float


@dataclass
class TwoProportionTestResult:
    z_statistic: float
    p_value: float
    p_value_log10: float
    p_value_display: str
    relative_lift_pct: float | None
    absolute_diff_pct: float
    is_significant_at_alpha: bool


def format_p_value_from_log10(p_value: float, log10_p: float) -> str:
    """Format a nonzero probability cleanly without ever displaying p=0 for finite tests."""
    if log10_p >= -3.0 and p_value >= 0.001:
        return f"{p_value:.4f}".rstrip("0").rstrip(".") if p_value < 0.1 else f"{p_value:.3f}"
    exp10 = math.floor(log10_p)
    mantissa = 10.0 ** (log10_p - exp10)
    # Guard rounding edge case where mantissa rounds to 10.00
    if mantissa >= 9.995:
        mantissa /= 10.0
        exp10 += 1
    return f"{mantissa:.2f}e{exp10:+d}"


def _gamma_inc_upper_with_log(a: float, x: float) -> tuple[float, float]:
    """Return (Q(a, x), log10(Q(a, x))) with log-space stability for extreme x."""
    if x <= 0 or a <= 0:
        return 1.0, 0.0

    gln = math.lgamma(a)
    if x < a + 1.0:
        ap = a
        term = 1.0 / a
        total = term
        for _ in range(250):
            ap += 1.0
            term *= x / ap
            total += term
            if abs(term) < abs(total) * 1e-13:
                break
        p_val = total * math.exp(-x + a * math.log(x) - gln)
        q_val = max(_MIN_POSITIVE_FLOAT, min(1.0, 1.0 - p_val))
        return q_val, math.log10(q_val)

    # Continued fraction representation for Q(a, x) (Lentz's method)
    fpmin = 1e-300
    b = x + 1.0 - a
    c = 1.0 / fpmin
    d = 1.0 / b
    h = d
    for i in range(1, 250):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < fpmin:
            d = fpmin
        c = b + an / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-13:
            break

    log_q = -x + a * math.log(x) - gln + math.log(max(h, _MIN_POSITIVE_FLOAT))
    log10_q = min(0.0, log_q / math.log(10.0))
    if log_q < -708.0:
        # Float64 would underflow to 0.0; clamp numeric p_value to smallest normal float
        # while preserving exact log10_q for scientific notation display.
        q_val = _MIN_POSITIVE_FLOAT
    else:
        q_val = max(_MIN_POSITIVE_FLOAT, min(1.0, math.exp(log_q)))
    return q_val, log10_q


def chi2_survival_with_log(chi2: float, df: int) -> tuple[float, float]:
    """Return (P(X >= chi2), log10(P)) for a Chi-square distribution."""
    if df <= 0 or chi2 <= 0:
        return 1.0, 0.0
    return _gamma_inc_upper_with_log(df / 2.0, chi2 / 2.0)


def chi2_survival(chi2: float, df: int) -> float:
    """Return P(X >= chi2) for a Chi-square distribution with df degrees of freedom."""
    p_val, _ = chi2_survival_with_log(chi2, df)
    return p_val


def compute_srm_test(
    observed_counts: list[int],
    expected_weights: list[float],
    alpha: float = 0.01,
) -> SRMResult | None:
    """Run Chi-square goodness-of-fit test for Sample Ratio Mismatch (SRM)."""
    if len(observed_counts) < 2 or len(observed_counts) != len(expected_weights):
        return None
    total_obs = sum(observed_counts)
    total_weight = sum(expected_weights)
    if total_obs <= 0 or total_weight <= 0:
        return None

    chi2 = 0.0
    max_dev = 0.0
    for obs, w in zip(observed_counts, expected_weights):
        norm_w = w / total_weight
        expected = total_obs * norm_w
        if expected <= 0:
            return None
        chi2 += ((obs - expected) ** 2) / expected
        obs_pct = (obs / total_obs) * 100.0
        exp_pct = norm_w * 100.0
        max_dev = max(max_dev, abs(obs_pct - exp_pct))

    df = len(observed_counts) - 1
    p_value, log10_p = chi2_survival_with_log(chi2, df)
    return SRMResult(
        chi2_statistic=round(chi2, 4),
        degrees_of_freedom=df,
        p_value=p_value,
        p_value_log10=round(log10_p, 4),
        p_value_display=format_p_value_from_log10(p_value, log10_p),
        is_imbalanced=p_value < alpha,
        max_deviation_pct=round(max_dev, 2),
    )


def wilson_confidence_interval(
    conversions: int,
    exposures: int,
    z: float = 1.959963984540054,
) -> tuple[float, float] | None:
    """Compute 95% Wilson score confidence interval for a binomial proportion."""
    if exposures <= 0 or conversions < 0 or conversions > exposures:
        return None
    p = conversions / exposures
    z2 = z * z
    denom = 1.0 + z2 / exposures
    center = (p + z2 / (2.0 * exposures)) / denom
    half_width = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * exposures)) / exposures)) / denom
    return (round(max(0.0, center - half_width), 6), round(min(1.0, center + half_width), 6))


def two_proportion_z_test(
    control_conv: int,
    control_n: int,
    variant_conv: int,
    variant_n: int,
    alpha: float = 0.05,
) -> TwoProportionTestResult | None:
    """Two-sided pooled two-proportion z-test with log-space tail stability."""
    if control_n <= 0 or variant_n <= 0:
        return None
    p1 = control_conv / control_n
    p2 = variant_conv / variant_n
    pooled = (control_conv + variant_conv) / (control_n + variant_n)
    se = math.sqrt(max(0.0, pooled * (1.0 - pooled) * (1.0 / control_n + 1.0 / variant_n)))
    if se == 0:
        z_stat = 0.0
        p_val = 1.0
        log10_p = 0.0
    else:
        z_stat = (p2 - p1) / se
        abs_z = abs(z_stat)
        erfc_val = math.erfc(abs_z / math.sqrt(2.0))
        if erfc_val > _MIN_POSITIVE_FLOAT:
            p_val = erfc_val
            log10_p = math.log10(p_val)
        else:
            # Asymptotic tail bound for extreme |z| without float64 underflow
            log_p = (
                math.log(2.0)
                - (abs_z * abs_z) / 2.0
                - 0.5 * math.log(2.0 * math.pi)
                - math.log(max(abs_z, 1.0))
            )
            log10_p = min(0.0, log_p / math.log(10.0))
            p_val = _MIN_POSITIVE_FLOAT

    rel_lift = ((p2 - p1) / p1 * 100.0) if p1 > 0 else None
    return TwoProportionTestResult(
        z_statistic=round(z_stat, 4),
        p_value=p_val,
        p_value_log10=round(log10_p, 4),
        p_value_display=format_p_value_from_log10(p_val, log10_p),
        relative_lift_pct=round(rel_lift, 2) if rel_lift is not None else None,
        absolute_diff_pct=round((p2 - p1) * 100.0, 2),
        is_significant_at_alpha=p_val < alpha,
    )


def estimate_required_sample_per_arm(
    baseline_rate: float,
    relative_mde: float = 0.15,
    alpha: float = 0.05,
    power: float = 0.80,
) -> int:
    """Approximate minimum exposures per arm for a two-arm conversion test."""
    p1 = min(max(baseline_rate, 0.01), 0.90)
    p2 = min(max(p1 * (1.0 + relative_mde), 0.005), 0.98)
    if abs(p2 - p1) < 1e-5:
        return 5000
    z_alpha = 1.959964 if abs(alpha - 0.05) < 0.001 else 2.575829
    z_beta = 0.841621 if abs(power - 0.80) < 0.05 else 1.281552
    p_bar = (p1 + p2) / 2.0
    numerator = (
        z_alpha * math.sqrt(2.0 * p_bar * (1.0 - p_bar))
        + z_beta * math.sqrt(p1 * (1.0 - p1) + p2 * (1.0 - p2))
    ) ** 2
    n = math.ceil(numerator / ((p2 - p1) ** 2))
    return max(200, min(n, 250000))
