# Findings

An A/B test on **90,189 Cookie Cats players**, splitting them between a first gate at level 30 (control) and a first gate at level 40 (treatment), measured on whether they came back one day and seven days after installing.

**The result: moving the gate later made retention worse, not better.** 7-day retention fell **0.82 percentage points** (-4.3% relative, p = 0.0016). The recommendation is to leave the gate at level 30.

That headline is the easy part, and almost every published analysis of this dataset reaches it. The four findings below are the ones that change what the result is worth.

---

## 1. Check the randomisation before reading the metrics

The arms came out at **44,700** and **45,489** against an intended 50/50 split — a chi-square goodness-of-fit p of **0.0086**.

This is a sample ratio mismatch check, and it runs first because it can invalidate everything after it. If assignment is dropping users non-randomly, the retention gap measures that fault as much as it measures the gate, and no amount of rigour in the significance test recovers the experiment.

Here the honest verdict is *borderline, and worth writing down*. The standard alerting threshold for SRM is p < 0.0005 rather than p < 0.05, precisely because this check runs on every experiment and a 0.05 threshold would condemn one in twenty healthy tests. At 0.0086 this does not trip the alarm, but it is not the clean 50/50 the design called for either. It goes in the report rather than being quietly passed over.

## 2. The 7-day effect is real. The 1-day effect is unmeasured, not absent

| Metric | gate_30 | gate_40 | Difference | 95% CI | p | Verdict |
|---|---:|---:|---:|---|---:|---|
| 1-day retention | 44.82% | 44.23% | -0.59pp (-1.3%) | [-1.24, +0.06]pp | 0.0744 | not significant |
| 7-day retention | 19.02% | 18.20% | -0.82pp (-4.3%) | [-1.33, -0.31]pp | 0.0016 | significant |

The 1-day row is where most analyses stop, conclude "no effect on day-1 retention", and move on. That conclusion is not supported, and the reason is a number the p-value does not contain.

At 90,189 players split roughly evenly, with a day-1 baseline of 44.82%, the **minimum detectable effect at 80% power is 0.93pp**. The observed effect was 0.59pp — **below the detection floor**. A test that cannot see a 0.6pp effect returning "not significant" on a 0.6pp effect tells us nothing about whether that effect is real.

To call an effect this size on day-1 retention would need roughly **111,333 players per arm** — about 2.5x the sample actually collected.

7-day retention escapes this, but not by much: its MDE is 0.73pp against an observed 0.82pp. The lower baseline (19.02% against 44.82%) means less variance to fight, so the same sample buys a finer measurement.

The bootstrap agrees and puts it in the terms a product decision actually needs: across 10,000 resamples, gate_40 came out behind on 7-day retention in **99.9%** of them, and behind on 1-day retention in 96.2%.

## 3. Almost the entire engagement gap was one bot

Mean rounds played in the first 14 days: **52.46** for gate_30 against **51.30** for gate_40 — a gap of +1.16 rounds that looks like more evidence for the same story.

One player accounts for **96%** of it.

`userid` 6390605 is recorded with 49,854 rounds in 14 days: 3,561 a day, one every 24 seconds without sleeping, and 17x the next highest player in the file. Removing that single row out of 90,189 collapses the gap from +1.16 rounds to **+0.04** — effectively nothing.

| | gate_30 mean | gate_40 mean | Gap | Median (both) |
|---|---:|---:|---:|---|
| All players | 52.46 | 51.30 | +1.16 | 17 / 16 |
| Excluding the bot | 51.34 | 51.30 | +0.04 | 17 / 16 |

The medians never moved, which is the tell. Rounds played is heavily right-skewed, so a mean comparison on it is fragile by construction and a t-test on that mean would be reporting the tail rather than the treatment. Mann-Whitney on the cleaned data gives **p = 0.0509** — right at the boundary, and a much weaker claim than the raw means suggested.

The general point: a difference in means that one row out of ninety thousand can erase was never a finding. Checking that before reporting it costs one line of code.

## 4. The tempting filters make the effect bigger and the answer wrong

A gate at level 30 cannot affect a player who never reached level 30. So the natural instinct is to drop the players it could not have touched and measure a cleaner effect on the ones it could. Doing that inflates the 7-day effect from **-0.82pp** to **-1.78pp** — more than double, and a much more publishable-looking number.

It is also invalid, and the data says so directly:

| Reached at least | gate_30 rate | gate_40 rate | Ratio |
|---|---:|---:|---:|
| 1 rounds | 95.67% | 95.48% | 1.0020 |
| 10 rounds | 62.34% | 61.74% | 1.0096 |
| 20 rounds | 46.39% | 45.47% | 1.0202 |
| 30 rounds | 37.26% | 36.52% | 1.0203 |
| 40 rounds | 30.35% | 30.40% | 0.9984 |
| 50 rounds | 25.34% | 26.02% | 0.9741 |
| 75 rounds | 18.02% | 18.42% | 0.9778 |
| 100 rounds | 13.80% | 13.96% | 0.9888 |

If the gate had no bearing on how far players got, that last column would be flat — at 1.0, or at any other height. It is not flat, and **where it bends is the whole argument**.

Control runs slightly ahead of treatment through the early thresholds, peaking at **1.0203** at 30 rounds. It then crosses below 1.0 between 30 and 40 and bottoms out at **0.9741** by 50 rounds. The crossover sits in the window between the two gate levels — which is exactly where a gate at level 30 would start holding the control arm up, and nowhere a coincidence would prefer.

(One caveat the column headings hide: `sum_gamerounds` counts rounds played, not levels cleared, and a player can replay a level. "Reached 30 rounds" is a proxy for progression, not a literal record of arriving at the gate. That is good enough for the argument being made, which turns on the *direction* the filter moves rather than its exact calibration.)

That is the whole problem. "Reached level 40" is not a property of the player, it is partly an outcome of the treatment. Filtering on it selects a differently-composed group from each arm — the control players who got there had to push through a gate first, so they are the more determined ones — and the comparison stops being between equivalent populations. Randomisation guaranteed balance on everything measured before assignment; it guarantees nothing after it.

The 4.4% who never played once are kept for the same reason. They dilute the estimate toward zero, and they are the price of an unbiased one.

## What to do

**Keep the gate at level 30.** Moving it to 40 cost 0.82pp of 7-day retention (-4.3% relative) on the only population that can be measured without bias, and nothing in the data suggests a compensating gain — the direction is consistent across both retention metrics, both the z-test and the bootstrap, and every population cut tried here.

**Do not read the day-1 result either way.** It was underpowered by design. Detecting an effect of that size needs about 111,333 players per arm.

**Ask why the split came out uneven** before running the next experiment on this assignment system.

---

Figures in `reports/figures/`. Regenerate everything with `python src/transform.py && python src/analysis.py`.
