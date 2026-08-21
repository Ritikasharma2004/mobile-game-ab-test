# Mobile Game A/B Test — Cookie Cats Gate Placement

Analysis of an A/B test on **90,189 players** of the mobile game Cookie Cats,
which moved the game's first progression gate from level 30 to level 40 for
half of new installs.

**Headline finding:** the later gate made retention **worse**, not better —
7-day retention fell **0.82 percentage points** (−4.3% relative, p = 0.0016).
The recommendation is to leave the gate at level 30.

**The finding that matters more:** the 1-day result, which most published
analyses of this dataset report as "no significant effect", is **not
interpretable at all**. The experiment could only reliably detect a 0.93pp
move in day-1 retention and it observed 0.59pp. A test that cannot see an
effect that size returning "not significant" on an effect that size is not
evidence of anything.

---

## What this project does

| Stage | Script | Output |
|---|---|---|
| Ingest & health-check | `src/transform.py` | Validated player table + data quality report |
| Analyse | `src/analysis.py` | 6 figures + findings report |
| Explore | `notebooks/01_exploratory_analysis.ipynb` | EDA walkthrough |
| SQL | `src/load_db.py` | SQLite database + 8 analysis queries |
| Tests | `tests/test_pipeline.py` | 25 tests pinning the statistical conventions |

```bash
pip install -r requirements.txt
python src/transform.py     # validate, flag, write data/processed/players.csv
python src/analysis.py      # statistics, figures, reports/findings.md
python src/load_db.py       # SQLite + reports/sql_results.md
pytest tests/ -q
```

## The experiment

Cookie Cats shows players a **gate** — a forced wait, or an in-app purchase to
skip it. The gate sat at level 30. The test moved it to level 40 for half of
new players, on the theory that letting people play longer before hitting a
wall would keep more of them around.

| | |
|---|---|
| Control | `gate_30` — first gate at level 30, 44,700 players |
| Treatment | `gate_40` — first gate at level 40, 45,489 players |
| Metrics | returned on day 1, returned on day 7 |
| Window | first 14 days after install |

## Key findings

1. **Check the randomisation before reading the metrics.** The arms came out
   44,700 / 45,489 against an intended 50/50 — chi-square **p = 0.0086**. This
   is a sample ratio mismatch check, and it runs first because a broken
   assignment mechanism invalidates everything downstream. The honest verdict
   is *borderline*: the standard SRM alerting threshold is p < 0.0005, not
   p < 0.05, precisely because this check runs on every experiment and a 0.05
   threshold would condemn one healthy test in twenty. It does not trip the
   alarm. It still belongs in the write-up.

2. **7-day retention fell 0.82pp; the 1-day result is unmeasured, not absent.**

   | Metric | gate_30 | gate_40 | Difference | 95% CI | p | Detectable floor |
   |---|---:|---:|---:|---|---:|---:|
   | 1-day retention | 44.82% | 44.23% | −0.59pp (−1.3%) | [−1.24, +0.06] | 0.0744 | **0.93pp** |
   | 7-day retention | 19.02% | 18.20% | −0.82pp (−4.3%) | [−1.33, −0.31] | 0.0016 | 0.73pp |

   The last column is the one that decides what the p-values mean. At this
   sample size the **minimum detectable effect** for day-1 retention is 0.93pp
   — larger than the 0.59pp actually observed. "Not significant" there is
   exactly what you would see whether the true effect is zero *or* whether it
   is the same size as the 7-day effect. Calling it either way would need
   about **111,000 players per arm**, roughly 2.5x what was collected.

   7-day retention clears its floor, but not by much. It gets there because
   its baseline is lower (19% against 45%), so there is less variance to fight
   and the same sample buys a finer measurement.

   A bootstrap agrees and states it the way a product decision needs: gate_40
   came out behind on 7-day retention in **99.9%** of 10,000 resamples, and on
   1-day retention in 96.2%.

3. **96% of the apparent engagement gap was one bot.** Mean rounds played was
   52.46 for control against 51.30 for treatment — a gap of **+1.16 rounds**
   that looks like more evidence for the same story. `userid` 6390605 is
   recorded with **49,854 rounds in 14 days**: 3,561 a day, one every 24
   seconds without sleeping, and 17x the next highest player in the file.
   Removing that single row out of 90,189 collapses the gap to **+0.04
   rounds**. The medians never move at all, which is the tell — rounds played
   is heavily right-skewed, so a mean comparison on it is fragile by
   construction. Mann-Whitney on the cleaned data gives p = 0.0509, right at
   the boundary and a far weaker claim than the raw means suggested.

4. **The tempting filters make the effect bigger and the answer wrong.** A gate
   at level 30 cannot affect a player who never reached it, so the instinct is
   to drop the players it could not have touched. Doing that inflates the
   7-day effect from −0.82pp to **−1.78pp**, more than double. It is invalid,
   and the data says so directly: the ratio of control-to-treatment
   progression is **1.0203** at 30 rounds and **0.9741** at 50, crossing 1.0
   in the window between the two gate levels. If the gate had no bearing on
   how far players got, that line would be flat. "Reached level 40" is partly
   an *outcome* of the treatment, not a property of the player, and filtering
   on it stops the arms being comparable — the one thing randomisation existed
   to guarantee.

## The conventions (and why they matter)

Experiment read-outs are easy to compute plausibly and wrongly. These are
applied consistently and pinned by tests:

| Choice | Rule | Why |
|---|---|---|
| Test statistic | Two-proportion z-test, **pooled** SE | Under the null both arms share one rate; pooling estimates it better |
| Confidence interval | **Unpooled** SE | The pooled SE assumes the null being tested — reusing it for an interval around a non-zero estimate is incoherent, and produces intervals that disagree with their own p-value |
| Population | Everyone randomised, including the 4.4% who never played | Intent to treat. Every tempting filter conditions on post-assignment behaviour |
| Unit of analysis | The randomised player, never the round | Rounds are not independent within a player |
| Engagement comparison | Mann-Whitney, medians reported alongside means | Round counts are heavily right-skewed; a t-test on the mean reports the tail |
| SRM threshold | p < 0.0005, not p < 0.05 | The check runs on every experiment; at 0.05 one in twenty healthy tests is condemned by chance |
| Null results | Always reported against the MDE | "Not significant" is meaningless without knowing what the test could detect |

## Tests

```bash
pytest tests/ -q
# 25 passed
```

The suite pins the conventions above — that the CI is built from the unpooled
standard error, that the z-test agrees with `statsmodels`, that the MDE formula
agrees with the library power solver, that the bootstrap is reproducible and
lands on the same interval as the normal approximation, and that the read-out
uses every randomised player.

Four of them are regression tests on the *findings* rather than the code: that
the split is imbalanced, that the day-1 effect sits below its detection floor,
that progression past the gate differs by arm, and that one row drives the
engagement gap. If a future change quietly altered any of those, the
conclusions above would change with it and nothing else would notice.

## Repository layout

```
data/
  raw/cookie_cats.csv          committed, 2.6 MB — see data/README.md
  processed/players.csv        generated
src/
  transform.py                 schema validation, SRM check, flags
  analysis.py                  statistics, figures, findings report
  load_db.py                   SQLite loader + query runner
sql/
  analysis.sql                 8 queries
notebooks/
  01_exploratory_analysis.ipynb
reports/
  findings.md                  the written result
  data_quality.md              what the health checks found
  sql_results.md               query output
  figures/                     6 PNGs
tests/
  test_pipeline.py             25 tests
```

## Data

Cookie Cats A/B test release (Tactile Entertainment), originally published as a
DataCamp/Kaggle teaching dataset. Provenance, schema and checksum in
[`data/README.md`](data/README.md).

---

Built by Ritika Sharma.
