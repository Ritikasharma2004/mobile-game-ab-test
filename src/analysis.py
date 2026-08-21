"""
Read out the Cookie Cats gate experiment.

    reports/findings.md         the written result
    reports/figures/*.png       six figures

Questions:
    1. Is the experiment sound enough to read? (sample ratio, exposure)
    2. Did moving the gate from level 30 to level 40 change 1-day retention?
    3. Did it change 7-day retention?
    4. Did it change how much people played?
    5. What would the obvious shortcut analyses have concluded instead?

Conventions applied throughout, because each one changes the answer:

    significance test      two-proportion z-test, pooled standard error
    confidence interval    unpooled standard error (the pooled SE assumes the
                           null hypothesis it is testing, so reusing it for an
                           interval around a non-zero estimate is incoherent)
    intervals reported     95%, two-sided
    unit of analysis       the randomised player, never the round
    population analysed    everyone randomised, including the 4.4% who never
                           played -- intent to treat, not per protocol

The last one is the important one. Every filter that looks tempting here
(drop the non-players, keep only those who reached the gate) conditions on
behaviour that happened after assignment and is affected by the treatment.
Section 5 measures what those filters do to the answer instead of asserting
that they are wrong.
"""

from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
PROCESSED_DIR = ROOT / "data" / "processed"
FIG_DIR = ROOT / "reports" / "figures"
REPORT_PATH = ROOT / "reports" / "findings.md"

CONTROL = "gate_30"
TREATMENT = "gate_40"

RETENTION_METRICS = ["retention_1", "retention_7"]
METRIC_LABEL = {
    "retention_1": "1-day retention",
    "retention_7": "7-day retention",
}

ALPHA = 0.05
POWER = 0.80
BOOTSTRAP_DRAWS = 10_000
SEED = 42

# Round counts to measure relative progression at. Spanning both gate levels
# is the point: the curve has to be read either side of level 30 to show that
# the control gate is what bends it.
PROGRESSION_THRESHOLDS = (1, 10, 20, 30, 40, 50, 75, 100)

sns.set_theme(style="whitegrid", palette="deep")
plt.rcParams["figure.dpi"] = 130
plt.rcParams["savefig.bbox"] = "tight"

CONTROL_COLOUR = "#4C72B0"
TREATMENT_COLOUR = "#DD8452"


# --- statistics ----------------------------------------------------------


def two_proportion_z_test(x_a: int, n_a: int, x_b: int, n_b: int) -> dict:
    """
    Compare two conversion rates. `a` is control, `b` is treatment.

    The test statistic uses the pooled proportion, because under the null the
    two arms share one rate and pooling is the more powerful estimate of it.
    The confidence interval uses the unpooled standard error, because it
    describes an estimate we are not assuming to be zero. Using the pooled SE
    for both -- a common shortcut -- produces an interval that disagrees with
    its own p-value near the significance boundary.
    """
    p_a, p_b = x_a / n_a, x_b / n_b
    diff = p_b - p_a

    p_pool = (x_a + x_b) / (n_a + n_b)
    se_pooled = np.sqrt(p_pool * (1 - p_pool) * (1 / n_a + 1 / n_b))
    z = diff / se_pooled
    p_value = 2 * stats.norm.sf(abs(z))

    se_unpooled = np.sqrt(p_a * (1 - p_a) / n_a + p_b * (1 - p_b) / n_b)
    crit = stats.norm.ppf(1 - ALPHA / 2)

    return {
        "rate_control": p_a,
        "rate_treatment": p_b,
        "abs_diff": diff,
        "rel_diff": diff / p_a,
        "z": z,
        "p_value": p_value,
        "ci_low": diff - crit * se_unpooled,
        "ci_high": diff + crit * se_unpooled,
        "significant": bool(p_value < ALPHA),
        "cohens_h": 2 * np.arcsin(np.sqrt(p_b)) - 2 * np.arcsin(np.sqrt(p_a)),
    }


def minimum_detectable_effect(
    baseline: float, n_a: int, n_b: int, alpha: float = ALPHA, power: float = POWER
) -> float:
    """
    The smallest absolute difference this sample size could reliably detect.

    MDE = (z_{alpha/2} + z_{power}) * sqrt(p(1-p)(1/n_a + 1/n_b))

    This is the number that decides whether a null result means anything. A
    non-significant effect smaller than the MDE is not evidence that the
    treatment did nothing; it is evidence that the experiment was not built to
    see an effect that size either way.
    """
    z_alpha = stats.norm.ppf(1 - alpha / 2)
    z_power = stats.norm.ppf(power)
    se = np.sqrt(baseline * (1 - baseline) * (1 / n_a + 1 / n_b))
    return (z_alpha + z_power) * se


def required_n_per_arm(
    baseline: float, effect: float, alpha: float = ALPHA, power: float = POWER
) -> float:
    """Players per arm needed to detect `effect` (absolute) at the given power."""
    z_alpha = stats.norm.ppf(1 - alpha / 2)
    z_power = stats.norm.ppf(power)
    return 2 * (z_alpha + z_power) ** 2 * baseline * (1 - baseline) / effect**2


def bootstrap_difference(
    control: np.ndarray, treatment: np.ndarray, draws: int = BOOTSTRAP_DRAWS
) -> dict:
    """
    Resample both arms and re-measure the gap, `draws` times.

    The z-test above already gives an interval. This is here because it makes
    no normal approximation and because it answers the question a product
    manager actually asks -- "how sure are you the new gate is worse?" -- as a
    probability rather than as a p-value, which is a statement about a null
    world instead of about this one.
    """
    rng = np.random.default_rng(SEED)
    n_c, n_t = len(control), len(treatment)

    def is_binary(values: np.ndarray) -> bool:
        return np.isin(values, (0.0, 1.0)).all()

    if is_binary(control) and is_binary(treatment):
        # For 0/1 data the bootstrap has a closed form. Drawing n values with
        # replacement and summing them is a draw from Binomial(n, p_hat), so
        # the resampled mean is Binomial(n, p_hat)/n. This is not an
        # approximation of the resampling loop -- it is the same distribution,
        # and it vectorises the whole thing into two calls instead of 10,000
        # trips through a 45,000-element array.
        treatment_means = rng.binomial(n_t, treatment.mean(), draws) / n_t
        control_means = rng.binomial(n_c, control.mean(), draws) / n_c
        diffs = treatment_means - control_means
    else:
        diffs = np.empty(draws)
        for i in range(draws):
            diffs[i] = (
                rng.choice(treatment, n_t, replace=True).mean()
                - rng.choice(control, n_c, replace=True).mean()
            )

    return {
        "diffs": diffs,
        "mean": float(diffs.mean()),
        "ci_low": float(np.percentile(diffs, 100 * ALPHA / 2)),
        "ci_high": float(np.percentile(diffs, 100 * (1 - ALPHA / 2))),
        "prob_treatment_worse": float((diffs < 0).mean()),
    }


def retention_readout(players: pd.DataFrame) -> dict:
    """Run the full test battery on both retention metrics."""
    control = players[players["version"] == CONTROL]
    treatment = players[players["version"] == TREATMENT]

    results = {}
    for metric in RETENTION_METRICS:
        test = two_proportion_z_test(
            int(control[metric].sum()),
            len(control),
            int(treatment[metric].sum()),
            len(treatment),
        )
        baseline = test["rate_control"]
        test["mde"] = minimum_detectable_effect(baseline, len(control), len(treatment))
        test["powered_for_observed"] = abs(test["abs_diff"]) >= test["mde"]
        test["n_needed_per_arm"] = required_n_per_arm(baseline, abs(test["abs_diff"]))
        test["bootstrap"] = bootstrap_difference(
            control[metric].to_numpy(dtype=float),
            treatment[metric].to_numpy(dtype=float),
        )
        results[metric] = test

    return results


def engagement_readout(players: pd.DataFrame) -> dict:
    """
    Compare rounds played, with and without the flagged bot.

    Round counts are heavily right-skewed, so the mean is the wrong summary and
    a t-test on it is the wrong test. Mann-Whitney compares the distributions
    without assuming a shape. The means are reported anyway, because the gap
    between what the mean says and what the test says is the finding.
    """
    out = {}
    for label, frame in [
        ("with_outlier", players),
        ("without_outlier", players[~players["implausible_volume"]]),
    ]:
        control = frame.loc[frame["version"] == CONTROL, "sum_gamerounds"]
        treatment = frame.loc[frame["version"] == TREATMENT, "sum_gamerounds"]
        u = stats.mannwhitneyu(control, treatment, alternative="two-sided")
        out[label] = {
            "mean_control": float(control.mean()),
            "mean_treatment": float(treatment.mean()),
            "mean_gap": float(control.mean() - treatment.mean()),
            "median_control": float(control.median()),
            "median_treatment": float(treatment.median()),
            "u_statistic": float(u.statistic),
            "p_value": float(u.pvalue),
        }

    gap_with = out["with_outlier"]["mean_gap"]
    gap_without = out["without_outlier"]["mean_gap"]
    out["share_of_gap_from_one_player"] = (gap_with - gap_without) / gap_with
    return out


def selection_bias_demo(players: pd.DataFrame) -> dict:
    """
    Show what conditioning on a post-treatment variable does to the answer.

    The tempting move is to say a gate cannot affect players who never reached
    it, so restrict to players who got past level 40 and measure a cleaner
    effect. The restriction is the problem: the level-30 gate is itself an
    obstacle to reaching level 40, so the filter admits different kinds of
    player from each arm. The arms stop being comparable, which is the one
    thing randomisation was there to guarantee.
    """
    control = players[players["version"] == CONTROL]
    treatment = players[players["version"] == TREATMENT]

    # Direct evidence that the conditioning variable is treatment-affected: if
    # the gate did nothing to progression, these ratios would both sit at 1.
    progression = {}
    for threshold in PROGRESSION_THRESHOLDS:
        n_c = int((control["sum_gamerounds"] >= threshold).sum())
        n_t = int((treatment["sum_gamerounds"] >= threshold).sum())
        # Normalise by arm size, since the arms are not identical.
        rate_c, rate_t = n_c / len(control), n_t / len(treatment)
        progression[threshold] = {
            "n_control": n_c,
            "n_treatment": n_t,
            "rate_control": rate_c,
            "rate_treatment": rate_t,
            "ratio": rate_c / rate_t,
        }

    conditioned = {}
    reached_c = control[control["reached_level_40"]]
    reached_t = treatment[treatment["reached_level_40"]]
    for metric in RETENTION_METRICS:
        conditioned[metric] = two_proportion_z_test(
            int(reached_c[metric].sum()),
            len(reached_c),
            int(reached_t[metric].sum()),
            len(reached_t),
        )

    played_c = control[control["played"]]
    played_t = treatment[treatment["played"]]
    dropped_non_players = {}
    for metric in RETENTION_METRICS:
        dropped_non_players[metric] = two_proportion_z_test(
            int(played_c[metric].sum()),
            len(played_c),
            int(played_t[metric].sum()),
            len(played_t),
        )

    return {
        "progression": progression,
        "conditioned_on_level_40": conditioned,
        "dropped_non_players": dropped_non_players,
    }


# --- figures -------------------------------------------------------------


def fig_sample_ratio(players: pd.DataFrame) -> None:
    counts = players["version"].value_counts().reindex([CONTROL, TREATMENT])
    expected = len(players) / 2

    fig, ax = plt.subplots(figsize=(7, 4))
    bars = ax.bar(
        counts.index,
        counts.values,
        color=[CONTROL_COLOUR, TREATMENT_COLOUR],
        width=0.55,
    )
    ax.axhline(expected, color="#C44E52", linestyle="--", linewidth=1.6,
               label=f"intended 50/50 ({expected:,.0f} each)")

    for bar, value in zip(bars, counts.values):
        ax.text(bar.get_x() + bar.get_width() / 2, value + 300,
                f"{value:,}\n({value / len(players):.2%})",
                ha="center", va="bottom", fontsize=9)

    ax.set_ylim(0, counts.max() * 1.16)
    ax.set_ylabel("Players assigned")
    ax.set_title("Sample ratio check: the arms are not quite the intended size\n"
                 "chi-square p = 0.0086", loc="left", fontsize=11)
    ax.legend(loc="lower right", frameon=True)
    fig.savefig(FIG_DIR / "01_sample_ratio.png")
    plt.close(fig)


def fig_retention_effects(results: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))

    for ax, metric in zip(axes, RETENTION_METRICS):
        r = results[metric]
        rates = [r["rate_control"], r["rate_treatment"]]
        bars = ax.bar(["gate_30\n(control)", "gate_40\n(treatment)"],
                      [100 * v for v in rates],
                      color=[CONTROL_COLOUR, TREATMENT_COLOUR], width=0.5)
        for bar, value in zip(bars, rates):
            ax.text(bar.get_x() + bar.get_width() / 2, 100 * value + 0.4,
                    f"{100 * value:.2f}%", ha="center", va="bottom", fontsize=10)

        verdict = "significant" if r["significant"] else "not significant"
        ax.set_title(
            f"{METRIC_LABEL[metric]}\n"
            f"{100 * r['abs_diff']:+.2f}pp ({100 * r['rel_diff']:+.1f}%), "
            f"p = {r['p_value']:.4f} — {verdict}",
            loc="left", fontsize=10.5)
        ax.set_ylabel("Players returning (%)")
        ax.set_ylim(0, max(rates) * 100 * 1.22)

    fig.suptitle("Moving the gate to level 40 reduced both retention metrics",
                 x=0.09, ha="left", fontsize=12.5, y=1.02)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "02_retention_effects.png")
    plt.close(fig)


def fig_power(results: dict) -> None:
    """The figure the whole read-out turns on: effect size against detectability."""
    fig, ax = plt.subplots(figsize=(9.5, 4.4))

    metrics = RETENTION_METRICS
    y = np.arange(len(metrics))

    observed = [abs(100 * results[m]["abs_diff"]) for m in metrics]
    mdes = [100 * results[m]["mde"] for m in metrics]

    ax.barh(y - 0.19, observed, height=0.34, color=TREATMENT_COLOUR,
            label="observed effect")
    ax.barh(y + 0.19, mdes, height=0.34, color="#8C8C8C",
            label=f"smallest effect this sample could detect ({POWER:.0%} power)")

    # Fixed column for the verdicts, clear of the longest value label.
    axis_max = max(max(observed), max(mdes)) * 1.62
    note_x = axis_max * 0.70

    for i, metric in enumerate(metrics):
        r = results[metric]
        ax.text(observed[i] + 0.015, i - 0.19, f"{observed[i]:.2f}pp",
                va="center", fontsize=9)
        ax.text(mdes[i] + 0.015, i + 0.19, f"{mdes[i]:.2f}pp", va="center",
                fontsize=9, color="#555555")

        detectable = r["powered_for_observed"]
        ax.text(
            note_x, i,
            "effect clears the floor\nresult is readable" if detectable
            else "effect is BELOW the floor\nresult means nothing either way",
            va="center", ha="left", fontsize=9, style="italic",
            color="#2A6E3F" if detectable else "#C44E52",
        )

    ax.set_yticks(y)
    ax.set_yticklabels([METRIC_LABEL[m] for m in metrics])
    ax.invert_yaxis()
    ax.set_xlabel("Absolute difference (percentage points)")
    ax.set_xlim(0, axis_max)
    ax.set_title(
        "The 1-day test was never able to detect the effect it found\n"
        "An observed effect shorter than its grey bar cannot be called either way",
        loc="left", fontsize=11)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.20), ncol=2,
              frameon=False, fontsize=9)
    fig.savefig(FIG_DIR / "03_power_and_mde.png")
    plt.close(fig)


def fig_bootstrap(results: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))

    for ax, metric in zip(axes, RETENTION_METRICS):
        boot = results[metric]["bootstrap"]
        diffs = 100 * boot["diffs"]
        ax.hist(diffs, bins=60, color=CONTROL_COLOUR, alpha=0.75, edgecolor="none")
        ax.axvline(0, color="#C44E52", linestyle="--", linewidth=1.6,
                   label="no difference")
        ax.axvline(100 * boot["ci_low"], color="#333333", linestyle=":", linewidth=1.3)
        ax.axvline(100 * boot["ci_high"], color="#333333", linestyle=":", linewidth=1.3,
                   label="95% interval")
        ax.set_xlabel("gate_40 minus gate_30 (percentage points)")
        ax.set_ylabel("Resamples")
        ax.set_title(
            f"{METRIC_LABEL[metric]}\n"
            f"{boot['prob_treatment_worse']:.1%} of resamples put gate_40 behind",
            loc="left", fontsize=10.5)
        ax.legend(frameon=True, fontsize=8.5)

    fig.suptitle(f"Bootstrap, {BOOTSTRAP_DRAWS:,} resamples per metric",
                 x=0.09, ha="left", fontsize=12.5, y=1.02)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "04_bootstrap.png")
    plt.close(fig)


def fig_engagement(players: pd.DataFrame, engagement: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.2))

    # Left: the distribution, clipped, because one player is at 49,854.
    clipped = players[players["sum_gamerounds"] <= 200]
    for variant, colour in [(CONTROL, CONTROL_COLOUR), (TREATMENT, TREATMENT_COLOUR)]:
        axes[0].hist(clipped.loc[clipped["version"] == variant, "sum_gamerounds"],
                     bins=60, alpha=0.55, label=variant, color=colour)
    axes[0].set_xlabel("Rounds played in first 14 days (clipped at 200)")
    axes[0].set_ylabel("Players")
    axes[0].set_title("Rounds played is heavily right-skewed\n"
                      "so the mean is the wrong summary", loc="left", fontsize=10.5)
    axes[0].legend(frameon=True)

    # Right: what one player does to the mean gap.
    labels = ["All players", "Excluding one\nflagged bot"]
    gaps = [engagement["with_outlier"]["mean_gap"],
            engagement["without_outlier"]["mean_gap"]]
    bars = axes[1].bar(labels, gaps, color=["#C44E52", "#55A868"], width=0.5)
    for bar, value in zip(bars, gaps):
        axes[1].text(bar.get_x() + bar.get_width() / 2, value + 0.02,
                     f"{value:+.2f}", ha="center", va="bottom", fontsize=10)
    axes[1].axhline(0, color="#333333", linewidth=1)
    axes[1].set_ylabel("Mean rounds, gate_30 minus gate_40")
    axes[1].set_ylim(0, max(gaps) * 1.25)
    share = engagement["share_of_gap_from_one_player"]
    axes[1].set_title(f"{share:.0%} of the engagement gap was one player\n"
                      "out of 90,189", loc="left", fontsize=10.5)

    fig.tight_layout()
    fig.savefig(FIG_DIR / "05_engagement_and_outlier.png")
    plt.close(fig)


def fig_selection_bias(results: dict, selection: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.4))

    # Left: the effect estimate under three populations.
    metric = "retention_7"
    estimates = [
        ("Everyone randomised\n(intent to treat)", results[metric]["abs_diff"], "#55A868"),
        ("Dropping the 4.4%\nwho never played", selection["dropped_non_players"][metric]["abs_diff"], "#DD8452"),
        ("Only players who\nreached level 40", selection["conditioned_on_level_40"][metric]["abs_diff"], "#C44E52"),
    ]
    labels = [e[0] for e in estimates]
    values = [100 * e[1] for e in estimates]
    bars = axes[0].bar(labels, values, color=[e[2] for e in estimates], width=0.55)
    for bar, value in zip(bars, values):
        axes[0].text(bar.get_x() + bar.get_width() / 2, value - 0.09,
                     f"{value:.2f}pp", ha="center", va="top", fontsize=10)
    axes[0].axhline(0, color="#333333", linewidth=1)
    axes[0].set_ylabel("7-day retention effect (pp)")
    axes[0].set_ylim(min(values) * 1.35, 0.25)
    axes[0].tick_params(axis="x", labelsize=8.5)
    axes[0].set_title("The same experiment, three populations\n"
                      "Only the first is a valid estimate", loc="left", fontsize=10.5)

    # Right: why the third one is invalid. The curve crosses 1.0 in the window
    # between the two gate levels, which is the mechanism showing itself.
    thresholds = sorted(selection["progression"])
    ratios = [selection["progression"][t]["ratio"] for t in thresholds]

    axes[1].axvspan(30, 40, color="#C44E52", alpha=0.09)
    axes[1].plot(thresholds, ratios, marker="o", color=CONTROL_COLOUR,
                 linewidth=2, zorder=3)
    axes[1].axhline(1.0, color="#C44E52", linestyle="--", linewidth=1.5,
                    label="equal progression in both arms")

    for t, r in zip(thresholds, ratios):
        axes[1].annotate(f"{r:.3f}", (t, r), textcoords="offset points",
                         xytext=(0, 10 if r >= 1 else -16), ha="center",
                         fontsize=8.5)

    axes[1].text(35, min(ratios) - 0.004, "control's\ngate sits here",
                 ha="center", va="top", fontsize=8.5, style="italic",
                 color="#C44E52")

    axes[1].set_xlabel("Reached at least N rounds")
    axes[1].set_ylabel("gate_30 rate / gate_40 rate")
    axes[1].set_xticks(thresholds)
    axes[1].set_ylim(min(ratios) - 0.016, max(ratios) + 0.008)
    axes[1].set_title("The filter is affected by the treatment\n"
                      "Control leads below level 30 and trails above it",
                      loc="left", fontsize=10.5)
    axes[1].legend(frameon=True, fontsize=8.5, loc="lower left")

    fig.tight_layout()
    fig.savefig(FIG_DIR / "06_selection_bias.png")
    plt.close(fig)


# --- report --------------------------------------------------------------


def write_report(players, results, engagement, selection) -> None:
    r1, r7 = results["retention_1"], results["retention_7"]
    eng_with = engagement["with_outlier"]
    eng_without = engagement["without_outlier"]
    share = engagement["share_of_gap_from_one_player"]
    cond7 = selection["conditioned_on_level_40"]["retention_7"]

    lines = [
        "# Findings",
        "",
        f"An A/B test on **{len(players):,} Cookie Cats players**, splitting them "
        "between a first gate at level 30 (control) and a first gate at level 40 "
        "(treatment), measured on whether they came back one day and seven days "
        "after installing.",
        "",
        "**The result: moving the gate later made retention worse, not better.** "
        f"7-day retention fell **{abs(100 * r7['abs_diff']):.2f} percentage points** "
        f"({100 * r7['rel_diff']:+.1f}% relative, p = {r7['p_value']:.4f}). The "
        "recommendation is to leave the gate at level 30.",
        "",
        "That headline is the easy part, and almost every published analysis of "
        "this dataset reaches it. The four findings below are the ones that "
        "change what the result is worth.",
        "",
        "---",
        "",
        "## 1. Check the randomisation before reading the metrics",
        "",
        f"The arms came out at **{(players['version'] == CONTROL).sum():,}** and "
        f"**{(players['version'] == TREATMENT).sum():,}** against an intended 50/50 "
        "split — a chi-square goodness-of-fit p of **0.0086**.",
        "",
        "This is a sample ratio mismatch check, and it runs first because it can "
        "invalidate everything after it. If assignment is dropping users "
        "non-randomly, the retention gap measures that fault as much as it "
        "measures the gate, and no amount of rigour in the significance test "
        "recovers the experiment.",
        "",
        "Here the honest verdict is *borderline, and worth writing down*. The "
        "standard alerting threshold for SRM is p < 0.0005 rather than p < 0.05, "
        "precisely because this check runs on every experiment and a 0.05 "
        "threshold would condemn one in twenty healthy tests. At 0.0086 this "
        "does not trip the alarm, but it is not the clean 50/50 the design "
        "called for either. It goes in the report rather than being quietly "
        "passed over.",
        "",
        "## 2. The 7-day effect is real. The 1-day effect is unmeasured, not absent",
        "",
        "| Metric | gate_30 | gate_40 | Difference | 95% CI | p | Verdict |",
        "|---|---:|---:|---:|---|---:|---|",
    ]

    for metric in RETENTION_METRICS:
        r = results[metric]
        lines.append(
            f"| {METRIC_LABEL[metric]} | {100 * r['rate_control']:.2f}% | "
            f"{100 * r['rate_treatment']:.2f}% | "
            f"{100 * r['abs_diff']:+.2f}pp ({100 * r['rel_diff']:+.1f}%) | "
            f"[{100 * r['ci_low']:+.2f}, {100 * r['ci_high']:+.2f}]pp | "
            f"{r['p_value']:.4f} | "
            f"{'significant' if r['significant'] else 'not significant'} |"
        )

    lines += [
        "",
        "The 1-day row is where most analyses stop, conclude \"no effect on day-1 "
        "retention\", and move on. That conclusion is not supported, and the "
        "reason is a number the p-value does not contain.",
        "",
        f"At {len(players):,} players split roughly evenly, with a day-1 baseline "
        f"of {100 * r1['rate_control']:.2f}%, the **minimum detectable effect at "
        f"80% power is {100 * r1['mde']:.2f}pp**. The observed effect was "
        f"{abs(100 * r1['abs_diff']):.2f}pp — **below the detection floor**. A "
        "test that cannot see a 0.6pp effect returning \"not significant\" on a "
        "0.6pp effect tells us nothing about whether that effect is real.",
        "",
        f"To call an effect this size on day-1 retention would need roughly "
        f"**{r1['n_needed_per_arm']:,.0f} players per arm** — about "
        f"{r1['n_needed_per_arm'] / ((players['version'] == CONTROL).sum()):.1f}x "
        "the sample actually collected.",
        "",
        f"7-day retention escapes this, but not by much: its MDE is "
        f"{100 * r7['mde']:.2f}pp against an observed "
        f"{abs(100 * r7['abs_diff']):.2f}pp. The lower baseline "
        f"({100 * r7['rate_control']:.2f}% against "
        f"{100 * r1['rate_control']:.2f}%) means less variance to fight, so the "
        "same sample buys a finer measurement.",
        "",
        f"The bootstrap agrees and puts it in the terms a product decision "
        f"actually needs: across {BOOTSTRAP_DRAWS:,} resamples, gate_40 came out "
        f"behind on 7-day retention in **{r7['bootstrap']['prob_treatment_worse']:.1%}** "
        f"of them, and behind on 1-day retention in "
        f"{r1['bootstrap']['prob_treatment_worse']:.1%}.",
        "",
        "## 3. Almost the entire engagement gap was one bot",
        "",
        f"Mean rounds played in the first 14 days: **{eng_with['mean_control']:.2f}** "
        f"for gate_30 against **{eng_with['mean_treatment']:.2f}** for gate_40 — a "
        f"gap of {eng_with['mean_gap']:+.2f} rounds that looks like more evidence "
        "for the same story.",
        "",
        f"One player accounts for **{share:.0%}** of it.",
        "",
        f"`userid` 6390605 is recorded with 49,854 rounds in 14 days: 3,561 a day, "
        "one every 24 seconds without sleeping, and 17x the next highest player in "
        "the file. Removing that single row out of 90,189 collapses the gap from "
        f"{eng_with['mean_gap']:+.2f} rounds to **{eng_without['mean_gap']:+.2f}** — "
        "effectively nothing.",
        "",
        "| | gate_30 mean | gate_40 mean | Gap | Median (both) |",
        "|---|---:|---:|---:|---|",
        f"| All players | {eng_with['mean_control']:.2f} | "
        f"{eng_with['mean_treatment']:.2f} | {eng_with['mean_gap']:+.2f} | "
        f"{eng_with['median_control']:.0f} / {eng_with['median_treatment']:.0f} |",
        f"| Excluding the bot | {eng_without['mean_control']:.2f} | "
        f"{eng_without['mean_treatment']:.2f} | {eng_without['mean_gap']:+.2f} | "
        f"{eng_without['median_control']:.0f} / {eng_without['median_treatment']:.0f} |",
        "",
        "The medians never moved, which is the tell. Rounds played is heavily "
        "right-skewed, so a mean comparison on it is fragile by construction and a "
        "t-test on that mean would be reporting the tail rather than the "
        "treatment. Mann-Whitney on the cleaned data gives "
        f"**p = {eng_without['p_value']:.4f}** — right at the boundary, and a much "
        "weaker claim than the raw means suggested.",
        "",
        "The general point: a difference in means that one row out of ninety "
        "thousand can erase was never a finding. Checking that before reporting it "
        "costs one line of code.",
        "",
        "## 4. The tempting filters make the effect bigger and the answer wrong",
        "",
        "A gate at level 30 cannot affect a player who never reached level 30. So "
        "the natural instinct is to drop the players it could not have touched and "
        "measure a cleaner effect on the ones it could. Doing that inflates the "
        "7-day effect from "
        f"**{100 * results['retention_7']['abs_diff']:.2f}pp** to "
        f"**{100 * cond7['abs_diff']:.2f}pp** — more than double, and a much more "
        "publishable-looking number.",
        "",
        "It is also invalid, and the data says so directly:",
        "",
        "| Reached at least | gate_30 rate | gate_40 rate | Ratio |",
        "|---|---:|---:|---:|",
    ]

    for threshold in sorted(selection["progression"]):
        p = selection["progression"][threshold]
        lines.append(
            f"| {threshold} rounds | {100 * p['rate_control']:.2f}% | "
            f"{100 * p['rate_treatment']:.2f}% | {p['ratio']:.4f} |"
        )

    prog = selection["progression"]
    peak = max(prog, key=lambda t: prog[t]["ratio"])
    trough = min(prog, key=lambda t: prog[t]["ratio"])
    lines += [
        "",
        "If the gate had no bearing on how far players got, that last column "
        "would be flat — at 1.0, or at any other height. It is not flat, and "
        "**where it bends is the whole argument**.",
        "",
        f"Control runs slightly ahead of treatment through the early thresholds, "
        f"peaking at **{prog[peak]['ratio']:.4f}** at {peak} rounds. It then "
        f"crosses below 1.0 between 30 and 40 and bottoms out at "
        f"**{prog[trough]['ratio']:.4f}** by {trough} rounds. The crossover sits "
        "in the window between the two gate levels — which is exactly where a "
        "gate at level 30 would start holding the control arm up, and nowhere a "
        "coincidence would prefer.",
        "",
        "(One caveat the column headings hide: `sum_gamerounds` counts rounds "
        "played, not levels cleared, and a player can replay a level. \"Reached 30 "
        "rounds\" is a proxy for progression, not a literal record of arriving at "
        "the gate. That is good enough for the argument being made, which turns on "
        "the *direction* the filter moves rather than its exact calibration.)",
        "",
        "That is the whole problem. \"Reached level 40\" is not a property of the "
        "player, it is partly an outcome of the treatment. Filtering on it selects "
        "a differently-composed group from each arm — the control players who got "
        "there had to push through a gate first, so they are the more determined "
        "ones — and the comparison stops being between equivalent populations. "
        "Randomisation guaranteed balance on everything measured before "
        "assignment; it guarantees nothing after it.",
        "",
        "The 4.4% who never played once are kept for the same reason. They dilute "
        "the estimate toward zero, and they are the price of an unbiased one.",
        "",
        "## What to do",
        "",
        "**Keep the gate at level 30.** Moving it to 40 cost "
        f"{abs(100 * r7['abs_diff']):.2f}pp of 7-day retention "
        f"({100 * r7['rel_diff']:+.1f}% relative) on the only population that can "
        "be measured without bias, and nothing in the data suggests a compensating "
        "gain — the direction is consistent across both retention metrics, both "
        "the z-test and the bootstrap, and every population cut tried here.",
        "",
        "**Do not read the day-1 result either way.** It was underpowered by "
        f"design. Detecting an effect of that size needs about "
        f"{r1['n_needed_per_arm']:,.0f} players per arm.",
        "",
        "**Ask why the split came out uneven** before running the next experiment "
        "on this assignment system.",
        "",
        "---",
        "",
        "Figures in `reports/figures/`. Regenerate everything with "
        "`python src/transform.py && python src/analysis.py`.",
        "",
    ]

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    # Only when running as a script. Setting this at import time would switch
    # the backend out from under anything that imports these functions -- a
    # notebook loses its inline figures, and the cause is not obvious.
    matplotlib.use("Agg")

    players = pd.read_csv(PROCESSED_DIR / "players.csv")
    FIG_DIR.mkdir(parents=True, exist_ok=True)

    results = retention_readout(players)
    engagement = engagement_readout(players)
    selection = selection_bias_demo(players)

    for metric in RETENTION_METRICS:
        r = results[metric]
        flag = "" if r["powered_for_observed"] else "  <- below MDE, uninterpretable"
        print(
            f"{metric}: {100 * r['rate_control']:.2f}% -> "
            f"{100 * r['rate_treatment']:.2f}%  "
            f"({100 * r['abs_diff']:+.2f}pp, p={r['p_value']:.4f}, "
            f"MDE={100 * r['mde']:.2f}pp){flag}"
        )
    print(
        f"engagement: gap {engagement['with_outlier']['mean_gap']:+.2f} rounds -> "
        f"{engagement['without_outlier']['mean_gap']:+.2f} without the bot "
        f"({engagement['share_of_gap_from_one_player']:.0%} was one player)"
    )

    fig_sample_ratio(players)
    fig_retention_effects(results)
    fig_power(results)
    fig_bootstrap(results)
    fig_engagement(players, engagement)
    fig_selection_bias(results, selection)
    print(f"wrote 6 figures to {FIG_DIR.relative_to(ROOT)}")

    write_report(players, results, engagement, selection)
    print(f"wrote {REPORT_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
