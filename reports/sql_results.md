# SQL analysis results

Source: `sql/analysis.sql` against `ab_test.db` (90,189 rows, one per randomised player).

## Q1. Assignment balance

| version   |   players |   share_pct |   vs_even_split |
|:----------|----------:|------------:|----------------:|
| gate_30   |     44700 |      49.563 |            -394 |
| gate_40   |     45489 |      50.437 |             395 |


## Q2. Headline retention by variant

| version   |   players |   retention_1_pct |   retention_7_pct |   ret_1_diff_pp |   ret_7_diff_pp |
|:----------|----------:|------------------:|------------------:|----------------:|----------------:|
| gate_30   |     44700 |            44.819 |             19.02 |           0     |            0    |
| gate_40   |     45489 |            44.228 |             18.2  |          -0.591 |           -0.82 |


## Q3. Retention by engagement band

| engagement_band         | version   |   players |   retention_1_pct |   retention_7_pct |
|:------------------------|:----------|----------:|------------------:|------------------:|
| 0 rounds (never played) | gate_30   |      1937 |              2.12 |              0.83 |
| 0 rounds (never played) | gate_40   |      2057 |              2.24 |              0.63 |
| 1-5                     | gate_30   |     10119 |              7.31 |              1.29 |
| 1-5                     | gate_40   |     10604 |              8.1  |              1.44 |
| 6-30                    | gate_30   |     16286 |             37.39 |              6.69 |
| 6-30                    | gate_40   |     16559 |             36.95 |              6.13 |
| 31-40                   | gate_30   |      3070 |             65.24 |             16.22 |
| 31-40                   | gate_40   |      2669 |             66.54 |             15.81 |
| 41-100                  | gate_30   |      7193 |             78.73 |             33.6  |
| 41-100                  | gate_40   |      7310 |             77.59 |             30.03 |
| 100+                    | gate_30   |      6095 |             90.21 |             71.39 |
| 100+                    | gate_40   |      6290 |             89.78 |             71.24 |


## Q4. Day-1 and day-7 return, cross-tabulated

| version   | return_pattern   |   players |   pct_of_arm |
|:----------|:-----------------|----------:|-------------:|
| gate_30   | neither          |     22840 |        51.1  |
| gate_30   | day 1 only       |     13358 |        29.88 |
| gate_30   | both days        |      6676 |        14.94 |
| gate_30   | day 7 only       |      1826 |         4.09 |
| gate_40   | neither          |     23597 |        51.87 |
| gate_40   | day 1 only       |     13613 |        29.93 |
| gate_40   | both days        |      6506 |        14.3  |
| gate_40   | day 7 only       |      1773 |         3.9  |


## Q5. Progression curve: the evidence that "reached N rounds" is not a safe filter

|   min_rounds |   gate_30_pct |   gate_40_pct |   control_over_treatment |
|-------------:|--------------:|--------------:|-------------------------:|
|            1 |        95.667 |        95.478 |                   1.002  |
|           10 |        62.338 |        61.745 |                   1.0096 |
|           20 |        46.389 |        45.47  |                   1.0202 |
|           30 |        37.262 |        36.521 |                   1.0203 |
|           40 |        30.349 |        30.396 |                   0.9984 |
|           50 |        25.345 |        26.019 |                   0.9741 |
|           75 |        18.016 |        18.424 |                   0.9778 |
|          100 |        13.799 |        13.955 |                   0.9888 |


## Q6. Rounds played: distribution, not means

| version   |   players |   p25 |   median |   p75 |   p95 |   p99 |   max_rounds |
|:----------|----------:|------:|---------:|------:|------:|------:|-------------:|
| gate_30   |     44699 |     5 |       17 |    50 |   222 |   493 |         2961 |
| gate_40   |     45489 |     5 |       16 |    52 |   220 |   492 |         2640 |


## Q7. What one row does to the mean

| population            |   gate_30_mean |   gate_40_mean |   gap |
|:----------------------|---------------:|---------------:|------:|
| all players           |         52.456 |         51.299 | 1.157 |
| excluding flagged bot |         51.342 |         51.299 | 0.043 |


## Q8. The same effect measured on three populations

| population                        |   players |   gate_30_pct |   gate_40_pct |   effect_pp |
|:----------------------------------|----------:|--------------:|--------------:|------------:|
| everyone randomised (ITT)         |     90189 |        19.02  |        18.2   |      -0.82  |
| dropping players who never played |     86195 |        19.844 |        19.032 |      -0.812 |
| only players reaching 40 rounds   |     27393 |        50.287 |        48.507 |      -1.781 |

