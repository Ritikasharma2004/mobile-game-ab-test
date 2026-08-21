"""
Turn the raw Cookie Cats export into an analysis table, and check whether the
experiment is healthy enough to analyse at all.

    data/processed/players.csv      one row per player, with derived flags
    reports/data_quality.md         what the checks found

The raw file is one row per player: which variant they were assigned, how many
rounds they played in their first 14 days, and whether they came back on day 1
and on day 7. That is simple enough that the temptation is to go straight to
the retention comparison. Three things have to be settled first.

  * Randomisation health. An experiment whose arms are not the size they were
    meant to be has something wrong upstream of its metrics, and no amount of
    care in the significance test repairs it. The sample ratio is checked here,
    before anything is compared.
  * Impossible volume. One player is recorded with 49,854 rounds in 14 days --
    3,561 a day, one every 24 seconds without ever sleeping, and 17x the next
    highest player in the file. That is a bot or a logging fault, not a user.
  * Players who never played. 4.4% of the sample played zero rounds. A gate at
    level 30 cannot have affected someone who never finished level 1, so they
    carry no information about the treatment -- but they were randomised, and
    dropping them quietly would bias the estimate rather than sharpen it.

Nothing is dropped in this file. Rows are flagged, the flags are explained in
the quality report, and the analysis decides what to do with them.
"""

from pathlib import Path

import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
RAW_CSV = ROOT / "data" / "raw" / "cookie_cats.csv"
PROCESSED_DIR = ROOT / "data" / "processed"
QUALITY_REPORT = ROOT / "reports" / "data_quality.md"

# The window the raw fields are defined over: sum_gamerounds counts rounds in
# the player's first 14 days, retention_1 and retention_7 are returns on the
# day after install and seven days after install.
TRIAL_DAYS = 14

# gate_30 is the control -- the gate was already at level 30 before the test.
CONTROL = "gate_30"
TREATMENT = "gate_40"
VARIANTS = (CONTROL, TREATMENT)

# The level each variant places the first gate at. Used to derive the
# progression flags, and to make the point that a player who never reached
# these levels was never actually exposed to the thing being tested.
GATE_LEVEL = {CONTROL: 30, TREATMENT: 40}

EXPECTED_SCHEMA = {
    "userid": "int64",
    "version": "object",
    "sum_gamerounds": "int64",
    "retention_1": "bool",
    "retention_7": "bool",
}

# A round of Cookie Cats takes on the order of half a minute. Even at eight
# hours a day for the whole window that is roughly 13,000 rounds, so anything
# above this is not a person playing a game.
IMPLAUSIBLE_ROUNDS = 10_000

# Sample ratio mismatch alerting threshold, deliberately far stricter than the
# 0.05 used on the metrics. An SRM check runs on every experiment an
# organisation ships; at 0.05 one experiment in twenty would be condemned by
# chance alone. 0.0005 is the usual industry setting.
SRM_ALPHA = 0.0005

# Engagement bands, for describing the distribution rather than testing on it.
# The cuts sit either side of both gate levels so the bands stay meaningful
# when the two variants are compared.
ENGAGEMENT_BINS = [-1, 0, 5, 30, 40, 100, float("inf")]
ENGAGEMENT_LABELS = [
    "0 rounds (never played)",
    "1-5",
    "6-30",
    "31-40",
    "41-100",
    "100+",
]


def load_raw(path: Path = RAW_CSV) -> pd.DataFrame:
    """Read the raw export and refuse anything that is not the file we expect."""
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. See data/README.md for how to fetch it."
        )

    df = pd.read_csv(path)

    missing = set(EXPECTED_SCHEMA) - set(df.columns)
    if missing:
        raise ValueError(f"missing expected columns: {sorted(missing)}")

    wrong = {
        col: (dtype, str(df[col].dtype))
        for col, dtype in EXPECTED_SCHEMA.items()
        if str(df[col].dtype) != dtype
    }
    if wrong:
        raise ValueError(f"unexpected dtypes (expected, got): {wrong}")

    unknown = set(df["version"].unique()) - set(VARIANTS)
    if unknown:
        raise ValueError(f"unknown variant labels: {sorted(unknown)}")

    return df


def check_sample_ratio(df: pd.DataFrame, expected_split: float = 0.5) -> dict:
    """
    Test the observed arm sizes against the intended split.

    A chi-square goodness-of-fit test. If this fails, the assignment mechanism
    is dropping or double-counting users somewhere, and the retention
    comparison downstream is measuring that fault as much as it is measuring
    the gate.
    """
    counts = [int((df["version"] == v).sum()) for v in VARIANTS]
    total = sum(counts)
    expected = [total * expected_split, total * (1 - expected_split)]

    chi2, p_value = stats.chisquare(counts, f_exp=expected)

    return {
        "counts": dict(zip(VARIANTS, counts)),
        "observed_split": counts[0] / total,
        "expected_split": expected_split,
        "chi2": float(chi2),
        "p_value": float(p_value),
        # Two thresholds, because they answer different questions: whether the
        # imbalance is larger than chance, and whether it is large enough to
        # stop an experiment over.
        "significant_at_05": bool(p_value < 0.05),
        "trips_srm_alarm": bool(p_value < SRM_ALPHA),
    }


def add_flags(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add the derived columns the analysis needs.

    Note that reached_own_gate, reached_level_40 and engagement_band are all
    functions of sum_gamerounds, which is measured *after* assignment and is
    therefore affected by the treatment. They are here for describing the
    sample, not for filtering it -- splitting on a post-treatment variable and
    then comparing arms reintroduces exactly the selection bias that
    randomising was supposed to remove. analysis.py demonstrates that rather
    than asking the reader to take it on faith.
    """
    out = df.copy()

    out["played"] = out["sum_gamerounds"] > 0
    out["gate_level"] = out["version"].map(GATE_LEVEL)

    # Whether the player got as far as the gate their own variant placed.
    out["reached_own_gate"] = out["sum_gamerounds"] >= out["gate_level"]
    # Whether they got as far as level 40, the later of the two gates. This
    # threshold means the same thing in both arms, unlike the column above.
    out["reached_level_40"] = out["sum_gamerounds"] >= GATE_LEVEL[TREATMENT]

    out["implausible_volume"] = out["sum_gamerounds"] >= IMPLAUSIBLE_ROUNDS

    out["engagement_band"] = pd.cut(
        out["sum_gamerounds"],
        bins=ENGAGEMENT_BINS,
        labels=ENGAGEMENT_LABELS,
        ordered=True,
    )

    return out


def integrity_checks(df: pd.DataFrame) -> dict:
    """Everything that would invalidate a row rather than the whole experiment."""
    flagged = df[df["implausible_volume"]]
    clean_max = int(df.loc[~df["implausible_volume"], "sum_gamerounds"].max())

    return {
        "rows": len(df),
        "duplicate_userids": int(df["userid"].duplicated().sum()),
        "null_cells": int(df.isna().sum().sum()),
        "negative_rounds": int((df["sum_gamerounds"] < 0).sum()),
        # Returning on day 7 without returning on day 1 is legitimate: a player
        # can lapse and come back. It is reported rather than treated as an
        # error, because the two flags are independent returns, not a funnel.
        "day7_without_day1": int((df["retention_7"] & ~df["retention_1"]).sum()),
        "never_played": int((~df["played"]).sum()),
        "never_played_pct": float((~df["played"]).mean()),
        "implausible_rows": int(len(flagged)),
        "implausible_userids": flagged["userid"].tolist(),
        "implausible_max": int(flagged["sum_gamerounds"].max()) if len(flagged) else 0,
        "next_highest": clean_max,
    }


def write_quality_report(srm: dict, checks: dict) -> None:
    """Write the findings of the checks above to a readable report."""
    counts = srm["counts"]
    total = sum(counts.values())
    per_day = checks["implausible_max"] / TRIAL_DAYS if checks["implausible_rows"] else 0

    if srm["trips_srm_alarm"]:
        verdict = (
            "**Fails the SRM alarm.** The experiment should not be analysed "
            "until the assignment mechanism is fixed."
        )
    elif srm["significant_at_05"]:
        verdict = (
            "**Does not trip the SRM alarm, but the imbalance is larger than "
            "chance at the 0.05 level.** Worth recording and worth asking the "
            "engineer who owns assignment about; not grounds for discarding "
            "the experiment."
        )
    else:
        verdict = "**Clean.** The arms are the size they were meant to be."

    lines = [
        "# Data quality report",
        "",
        f"Source: `data/raw/cookie_cats.csv` — {checks['rows']:,} players, one row "
        f"each, covering the first {TRIAL_DAYS} days after install.",
        "",
        "## 1. Randomisation health (sample ratio mismatch)",
        "",
        "The first question is not whether retention differs between the arms. It "
        "is whether the two arms were built the way the experiment intended.",
        "",
        "| Variant | Players | Share |",
        "|---|---:|---:|",
    ]
    for variant, n in counts.items():
        lines.append(f"| `{variant}` | {n:,} | {n / total:.2%} |")
    lines += [
        f"| **Total** | **{total:,}** | |",
        "",
        f"Chi-square goodness of fit against the intended 50/50 split: "
        f"**chi2 = {srm['chi2']:.3f}, p = {srm['p_value']:.4f}**.",
        "",
        verdict,
        "",
        f"The observed split is {srm['observed_split']:.2%} / "
        f"{1 - srm['observed_split']:.2%}, an imbalance of "
        f"{abs(counts[CONTROL] - counts[TREATMENT]):,} players. The alarm "
        f"threshold used here is p < {SRM_ALPHA}, not p < 0.05, because this "
        "check runs on every experiment an organisation ships: at 0.05, one "
        "experiment in twenty would be declared broken by chance alone.",
        "",
        "## 2. Row-level integrity",
        "",
        "| Check | Result |",
        "|---|---|",
        f"| Rows | {checks['rows']:,} |",
        f"| Duplicate `userid` | {checks['duplicate_userids']} |",
        f"| Null cells | {checks['null_cells']} |",
        f"| Negative round counts | {checks['negative_rounds']} |",
        f"| Returned day 7 but not day 1 | {checks['day7_without_day1']:,} "
        "(legitimate — the two flags are independent returns, not a funnel) |",
        "",
        "## 3. Impossible play volume",
        "",
    ]

    if checks["implausible_rows"]:
        lines += [
            f"One player (`userid {checks['implausible_userids'][0]}`) is recorded "
            f"with **{checks['implausible_max']:,} rounds** in {TRIAL_DAYS} days. "
            f"That is {per_day:,.0f} rounds a day — one every "
            f"{86400 / per_day:.0f} seconds, around the clock, for two weeks — and "
            f"**{checks['implausible_max'] / checks['next_highest']:.0f}x** the next "
            f"highest player in the file ({checks['next_highest']:,}).",
            "",
            "The row is flagged as `implausible_volume` rather than deleted, so the "
            "engagement comparison can be reported both ways. It matters far more "
            "than one row in 90,000 sounds like it should — see finding 3 in "
            "`findings.md`.",
        ]
    else:
        lines.append("No rows exceed the plausibility threshold.")

    lines += [
        "",
        "## 4. Players who never played",
        "",
        f"**{checks['never_played']:,} players ({checks['never_played_pct']:.2%})** "
        "played zero rounds. They installed the game and never started it.",
        "",
        "A gate at level 30 or level 40 cannot have changed the behaviour of "
        "someone who never finished level 1, so these players dilute the measured "
        "effect toward zero. They are kept anyway: they were randomised, the "
        "dilution falls equally on both arms, and removing them would answer a "
        "different and narrower question than the one the experiment asked. What "
        "that costs in sensitivity is quantified in `findings.md`.",
        "",
        "---",
        "",
        "Regenerate with `python src/transform.py`.",
        "",
    ]

    QUALITY_REPORT.parent.mkdir(parents=True, exist_ok=True)
    QUALITY_REPORT.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    raw = load_raw()
    print(f"loaded {len(raw):,} players from {RAW_CSV.name}")

    srm = check_sample_ratio(raw)
    print(
        f"sample ratio: {srm['counts'][CONTROL]:,} / {srm['counts'][TREATMENT]:,} "
        f"({srm['observed_split']:.2%} control), chi2={srm['chi2']:.3f}, "
        f"p={srm['p_value']:.4f}"
    )
    if srm["trips_srm_alarm"]:
        print(f"  !! trips the SRM alarm (p < {SRM_ALPHA})")
    elif srm["significant_at_05"]:
        print(f"  ~  imbalance exceeds chance at 0.05 but not the {SRM_ALPHA} alarm")

    players = add_flags(raw)
    checks = integrity_checks(players)
    print(
        f"integrity: {checks['duplicate_userids']} duplicate ids, "
        f"{checks['null_cells']} nulls, {checks['implausible_rows']} implausible "
        f"volume, {checks['never_played']:,} never played "
        f"({checks['never_played_pct']:.2%})"
    )

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    out_path = PROCESSED_DIR / "players.csv"
    players.to_csv(out_path, index=False)
    print(f"wrote {out_path.relative_to(ROOT)}  ({len(players):,} rows)")

    write_quality_report(srm, checks)
    print(f"wrote {QUALITY_REPORT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
