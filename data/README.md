# Data

## `raw/cookie_cats.csv` (committed)

The Cookie Cats A/B test release: 90,189 players, one row each.

| Column | Type | Meaning |
|---|---|---|
| `userid` | int | Unique player id |
| `version` | str | Assignment — `gate_30` (control) or `gate_40` (treatment) |
| `sum_gamerounds` | int | Rounds played in the first 14 days after install |
| `retention_1` | bool | Came back the day after installing |
| `retention_7` | bool | Came back seven days after installing |

`retention_1` and `retention_7` are **independent returns, not a funnel** — a
player can be `False` on day 1 and `True` on day 7, and 3,000-odd of them are.

### Provenance

Originally published as a DataCamp/Kaggle teaching dataset from the mobile game
Cookie Cats (Tactile Entertainment). Retrieved from the public mirror at
`github.com/ryanschaub/Mobile-Games-A-B-Testing-with-Cookie-Cats`.

```
size    2,707,297 bytes
sha256  5ab54d761fbddcd50de7b88e4eaf7837cba4569474f50c043a4d17ee342c46bd
rows    90,189 (plus header)
```

Verify with:

```bash
sha256sum data/raw/cookie_cats.csv
```

### Known issues in the raw file

Documented in full in [`../reports/data_quality.md`](../reports/data_quality.md),
and handled explicitly by `src/transform.py` rather than silently:

1. **The split is not 50/50.** 44,700 / 45,489, chi-square p = 0.0086. Larger
   than chance at the 0.05 level; does not trip the p < 0.0005 SRM alarm.
2. **One impossible row.** `userid` 6390605 is recorded with 49,854 rounds in
   14 days — 17x the next highest player. Flagged, not deleted.
3. **4.4% never played.** 3,994 players logged zero rounds. Kept, because they
   were randomised and dropping them would bias the estimate.

## `processed/players.csv` (generated, git-ignored)

The raw table plus derived flags. Rebuild with:

```bash
python src/transform.py
```

## `ab_test.db` (generated, git-ignored)

SQLite database holding the `players` table, for `sql/analysis.sql`. Rebuild
with:

```bash
python src/load_db.py
```
