# Data quality report

Source: `data/raw/cookie_cats.csv` — 90,189 players, one row each, covering the first 14 days after install.

## 1. Randomisation health (sample ratio mismatch)

The first question is not whether retention differs between the arms. It is whether the two arms were built the way the experiment intended.

| Variant | Players | Share |
|---|---:|---:|
| `gate_30` | 44,700 | 49.56% |
| `gate_40` | 45,489 | 50.44% |
| **Total** | **90,189** | |

Chi-square goodness of fit against the intended 50/50 split: **chi2 = 6.902, p = 0.0086**.

**Does not trip the SRM alarm, but the imbalance is larger than chance at the 0.05 level.** Worth recording and worth asking the engineer who owns assignment about; not grounds for discarding the experiment.

The observed split is 49.56% / 50.44%, an imbalance of 789 players. The alarm threshold used here is p < 0.0005, not p < 0.05, because this check runs on every experiment an organisation ships: at 0.05, one experiment in twenty would be declared broken by chance alone.

## 2. Row-level integrity

| Check | Result |
|---|---|
| Rows | 90,189 |
| Duplicate `userid` | 0 |
| Null cells | 0 |
| Negative round counts | 0 |
| Returned day 7 but not day 1 | 3,599 (legitimate — the two flags are independent returns, not a funnel) |

## 3. Impossible play volume

One player (`userid 6390605`) is recorded with **49,854 rounds** in 14 days. That is 3,561 rounds a day — one every 24 seconds, around the clock, for two weeks — and **17x** the next highest player in the file (2,961).

The row is flagged as `implausible_volume` rather than deleted, so the engagement comparison can be reported both ways. It matters far more than one row in 90,000 sounds like it should — see finding 3 in `findings.md`.

## 4. Players who never played

**3,994 players (4.43%)** played zero rounds. They installed the game and never started it.

A gate at level 30 or level 40 cannot have changed the behaviour of someone who never finished level 1, so these players dilute the measured effect toward zero. They are kept anyway: they were randomised, the dilution falls equally on both arms, and removing them would answer a different and narrower question than the one the experiment asked. What that costs in sensitivity is quantified in `findings.md`.

---

Regenerate with `python src/transform.py`.
