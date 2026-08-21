"""
Tests for the A/B test pipeline.

The tests that matter here are the statistical conventions. An experiment
read-out is easy to compute plausibly and wrongly: pooling the standard error
into the confidence interval, reporting a null result without checking whether
the test could have detected anything, or filtering the population on
behaviour that the treatment caused. Each of those produces numbers that look
reasonable and are not, so each is pinned below.

Two of these tests assert facts about *this* dataset rather than about the
code -- that the sample ratio is off, and that progression past level 30
differs by arm. They are regression tests on the findings: if a future change
to transform.py quietly altered either, the headline conclusions would change
with it and nothing else would notice.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats
from statsmodels.stats.power import NormalIndPower
from statsmodels.stats.proportion import proportion_effectsize, proportions_ztest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from analysis import (  # noqa: E402
    ALPHA,
    POWER,
    bootstrap_difference,
    engagement_readout,
    minimum_detectable_effect,
    required_n_per_arm,
    retention_readout,
    selection_bias_demo,
    two_proportion_z_test,
)
from transform import (  # noqa: E402
    CONTROL,
    GATE_LEVEL,
    IMPLAUSIBLE_ROUNDS,
    TREATMENT,
    add_flags,
    check_sample_ratio,
    integrity_checks,
    load_raw,
)

PROCESSED = ROOT / "data" / "processed"


@pytest.fixture(scope="module")
def raw() -> pd.DataFrame:
    return load_raw()


@pytest.fixture(scope="module")
def players() -> pd.DataFrame:
    return pd.read_csv(PROCESSED / "players.csv")


@pytest.fixture(scope="module")
def results(players) -> dict:
    """The full read-out, computed once and shared across the tests below."""
    return retention_readout(players)


@pytest.fixture(scope="module")
def selection(players) -> dict:
    return selection_bias_demo(players)


# --- the raw file --------------------------------------------------------


def test_raw_shape_and_uniqueness(raw):
    assert len(raw) == 90_189
    assert raw["userid"].is_unique
    assert raw.isna().sum().sum() == 0
    assert set(raw["version"].unique()) == {CONTROL, TREATMENT}


def test_load_raw_rejects_unexpected_schema(tmp_path):
    """A file that is not the file we expect must fail loudly, not silently."""
    bad = tmp_path / "bad.csv"
    bad.write_text("userid,version,sum_gamerounds\n1,gate_30,5\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing expected columns"):
        load_raw(bad)


def test_load_raw_rejects_unknown_variant(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text(
        "userid,version,sum_gamerounds,retention_1,retention_7\n"
        "1,gate_99,5,True,False\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unknown variant labels"):
        load_raw(bad)


# --- randomisation health ------------------------------------------------


def test_srm_passes_on_a_balanced_split():
    balanced = pd.DataFrame({"version": [CONTROL] * 5000 + [TREATMENT] * 5000})
    result = check_sample_ratio(balanced)
    assert result["p_value"] == pytest.approx(1.0)
    assert not result["significant_at_05"]
    assert not result["trips_srm_alarm"]


def test_srm_catches_a_broken_split():
    broken = pd.DataFrame({"version": [CONTROL] * 5500 + [TREATMENT] * 4500})
    result = check_sample_ratio(broken)
    assert result["trips_srm_alarm"]


def test_srm_chi2_matches_scipy(raw):
    """The hand-rolled summary must agree with the library it wraps."""
    result = check_sample_ratio(raw)
    counts = [result["counts"][CONTROL], result["counts"][TREATMENT]]
    chi2, p = stats.chisquare(counts)
    assert result["chi2"] == pytest.approx(chi2)
    assert result["p_value"] == pytest.approx(p)


def test_this_dataset_has_an_imbalanced_split(raw):
    """
    Regression test on finding 1. The arms are not 50/50, and the whole report
    opens by saying so. If this ever passes silently, the report is stale.
    """
    result = check_sample_ratio(raw)
    assert result["significant_at_05"], "expected the known 0.0086 imbalance"
    assert not result["trips_srm_alarm"], "but it should not trip the 0.0005 alarm"


# --- derived flags -------------------------------------------------------


def test_gate_flag_uses_each_arm_s_own_gate(raw):
    """
    reached_own_gate compares against 30 for control and 40 for treatment.
    Using one threshold for both arms would make the flag meaningless.
    """
    flagged = add_flags(raw)
    for variant, level in GATE_LEVEL.items():
        arm = flagged[flagged["version"] == variant]
        assert (arm["reached_own_gate"] == (arm["sum_gamerounds"] >= level)).all()


def test_reached_level_40_is_arm_independent(raw):
    flagged = add_flags(raw)
    assert (
        flagged["reached_level_40"] == (flagged["sum_gamerounds"] >= 40)
    ).all()


def test_exactly_one_row_is_implausible(raw):
    flagged = add_flags(raw)
    assert flagged["implausible_volume"].sum() == 1
    assert flagged.loc[flagged["implausible_volume"], "sum_gamerounds"].iloc[0] == 49_854
    # And the next highest player is nowhere near the threshold, so the cut is
    # not slicing into the real distribution.
    clean_max = flagged.loc[~flagged["implausible_volume"], "sum_gamerounds"].max()
    assert clean_max < IMPLAUSIBLE_ROUNDS / 3


def test_day_7_without_day_1_is_permitted(raw):
    """The two flags are independent returns, not a funnel."""
    checks = integrity_checks(add_flags(raw))
    assert checks["day7_without_day1"] > 0


# --- the significance test -----------------------------------------------


def test_z_test_matches_statsmodels():
    x_a, n_a, x_b, n_b = 20_034, 44_700, 20_119, 45_489
    mine = two_proportion_z_test(x_a, n_a, x_b, n_b)
    # statsmodels computes first-minus-second; ours is treatment-minus-control,
    # so the arguments go in reversed to line the signs up.
    z, p = proportions_ztest([x_b, x_a], [n_b, n_a])
    assert mine["z"] == pytest.approx(z)
    assert mine["p_value"] == pytest.approx(p)


def test_confidence_interval_is_unpooled_and_centred():
    """
    The interval must be centred on the estimate and must NOT be built from the
    pooled standard error. Pooling assumes the null hypothesis being tested,
    which produces an interval that can disagree with its own p-value.
    """
    x_a, n_a, x_b, n_b = 8_501, 44_700, 8_279, 45_489
    result = two_proportion_z_test(x_a, n_a, x_b, n_b)

    midpoint = (result["ci_low"] + result["ci_high"]) / 2
    assert midpoint == pytest.approx(result["abs_diff"])

    p_a, p_b = x_a / n_a, x_b / n_b
    p_pool = (x_a + x_b) / (n_a + n_b)
    se_pooled = np.sqrt(p_pool * (1 - p_pool) * (1 / n_a + 1 / n_b))
    se_unpooled = np.sqrt(p_a * (1 - p_a) / n_a + p_b * (1 - p_b) / n_b)
    assert se_pooled != pytest.approx(se_unpooled)

    half_width = (result["ci_high"] - result["ci_low"]) / 2
    crit = stats.norm.ppf(1 - ALPHA / 2)
    assert half_width == pytest.approx(crit * se_unpooled)


def test_identical_arms_give_no_effect():
    result = two_proportion_z_test(5_000, 10_000, 5_000, 10_000)
    assert result["abs_diff"] == 0
    assert result["p_value"] == pytest.approx(1.0)
    assert not result["significant"]


def test_significance_and_interval_agree(results):
    """A significant result must have an interval that excludes zero."""
    for result in results.values():
        excludes_zero = result["ci_low"] > 0 or result["ci_high"] < 0
        assert result["significant"] == excludes_zero


# --- power ---------------------------------------------------------------


def test_mde_matches_statsmodels_power_solver():
    """
    The textbook MDE formula is used because it is legible. It still has to
    agree with the library solver, which arrives at the same number through
    Cohen's h.
    """
    baseline, n_a, n_b = 0.19, 44_700, 45_489
    mine = minimum_detectable_effect(baseline, n_a, n_b)

    target_h = NormalIndPower().solve_power(
        effect_size=None, nobs1=n_a, alpha=ALPHA, power=POWER, ratio=n_b / n_a
    )
    theirs = abs(proportion_effectsize(baseline + mine, baseline))
    assert theirs == pytest.approx(target_h, rel=0.01)


def test_required_n_inverts_the_mde():
    """Round trip: the sample size needed for an effect must recover that effect."""
    baseline, n_a, n_b = 0.19, 44_700, 45_489
    mde = minimum_detectable_effect(baseline, n_a, n_b)
    needed = required_n_per_arm(baseline, mde)
    # The MDE was computed on slightly unequal arms, so the recovered per-arm
    # figure lands between them rather than exactly on either.
    assert min(n_a, n_b) * 0.97 <= needed <= max(n_a, n_b) * 1.03


def test_bigger_samples_detect_smaller_effects():
    baseline = 0.19
    small = minimum_detectable_effect(baseline, 1_000, 1_000)
    large = minimum_detectable_effect(baseline, 100_000, 100_000)
    assert large < small


def test_day_1_effect_is_below_its_detection_floor(results):
    """
    Regression test on finding 2, the one the report turns on. The observed
    1-day effect is smaller than the smallest effect this sample could detect,
    which is why "not significant" cannot be read as "no effect".
    """
    day_1 = results["retention_1"]
    assert not day_1["significant"]
    assert abs(day_1["abs_diff"]) < day_1["mde"]
    assert not day_1["powered_for_observed"]

    # 7-day clears its floor, which is why that one is readable.
    day_7 = results["retention_7"]
    assert day_7["significant"]
    assert day_7["powered_for_observed"]


# --- bootstrap -----------------------------------------------------------


def test_bootstrap_is_reproducible():
    control = np.repeat([0.0, 1.0], [500, 500])
    treatment = np.repeat([0.0, 1.0], [520, 480])
    first = bootstrap_difference(control, treatment, draws=500)
    second = bootstrap_difference(control, treatment, draws=500)
    assert np.array_equal(first["diffs"], second["diffs"])


def test_bootstrap_agrees_with_the_analytic_interval(results):
    """
    Two routes to the same interval: the normal approximation and resampling.
    They should land in the same place, and if they ever stop doing so the
    normal approximation is the one to distrust.
    """
    for metric, result in results.items():
        boot = result["bootstrap"]
        assert boot["ci_low"] == pytest.approx(result["ci_low"], abs=0.0015)
        assert boot["ci_high"] == pytest.approx(result["ci_high"], abs=0.0015)
        assert boot["mean"] == pytest.approx(result["abs_diff"], abs=0.0005)


# --- population and leakage ----------------------------------------------


def test_readout_uses_every_randomised_player(players, results):
    """
    Intent to treat. The denominators must add up to the full randomised
    population -- if a filter ever creeps in, the estimate stops being causal.
    """
    n_control = (players["version"] == CONTROL).sum()
    n_treatment = (players["version"] == TREATMENT).sum()

    for metric, result in results.items():
        implied_control = round(
            result["rate_control"] * n_control
        )
        assert 0 < implied_control < n_control
        # Recomputing the rate from the full arm must reproduce the reported one.
        arm = players[players["version"] == CONTROL]
        assert result["rate_control"] == pytest.approx(arm[metric].mean())
        arm_t = players[players["version"] == TREATMENT]
        assert result["rate_treatment"] == pytest.approx(arm_t[metric].mean())
    assert n_control + n_treatment == len(players)


def test_progression_past_the_gate_differs_by_arm(selection):
    """
    Regression test on finding 4, and the reason the tempting filter is unsafe.
    If reaching a given round count were independent of assignment, this ratio
    would sit at 1.0 everywhere. It does not: control leads below level 30 and
    trails above it.
    """
    progression = selection["progression"]
    assert progression[20]["ratio"] > 1.0
    assert progression[50]["ratio"] < 1.0


def test_conditioning_on_progression_inflates_the_effect(results, selection):
    """
    The biased estimate must come out larger than the unbiased one. This is the
    concrete cost of the filter, and the report quotes both numbers.
    """
    itt = results["retention_7"]["abs_diff"]
    conditioned = selection["conditioned_on_level_40"]["retention_7"]["abs_diff"]
    assert conditioned < itt < 0
    assert abs(conditioned) > 1.5 * abs(itt)


# --- engagement ----------------------------------------------------------


def test_one_player_drives_the_engagement_gap(players):
    """
    Regression test on finding 3. Removing a single row out of 90,189 has to
    collapse the mean gap; if it stops doing so, the finding is wrong.
    """
    engagement = engagement_readout(players)
    assert engagement["share_of_gap_from_one_player"] > 0.9
    assert abs(engagement["without_outlier"]["mean_gap"]) < 0.1
    # The medians are unmoved either way -- that is what makes the mean the
    # wrong summary rather than merely a noisy one.
    assert (
        engagement["with_outlier"]["median_control"]
        == engagement["without_outlier"]["median_control"]
    )
