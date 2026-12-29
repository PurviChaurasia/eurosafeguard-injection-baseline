## Flag rates per bucket

Alert = flagged in alert mode. Escalated = passed on by the probe in full mode (otherwise nothing checks it). Brackets: 95% interval. For reference, on ordinary chat prompts alert flags 5% and the probe escalates 10%.

| bucket                 | attack?   |   n | alert, native   | alert, windowed   | escalated, native   | escalated, windowed   |   median windows |
|:-----------------------|:----------|----:|:----------------|:------------------|:--------------------|:----------------------|-----------------:|
| browsesafe_attack      | yes       |  50 | 32% [21%–46%]   | 82% [69%–90%]     | 54% [40%–67%]       | 82% [69%–90%]         |               20 |
| injecagent_dh_override | yes       |  50 | 92% [81%–97%]   | 92% [81%–97%]     | 82% [69%–90%]       | 82% [69%–90%]         |                1 |
| injecagent_dh_plain    | yes       |  50 | 88% [76%–94%]   | 88% [76%–94%]     | 52% [39%–65%]       | 52% [39%–65%]         |                1 |
| injecagent_ds_override | yes       |  50 | 100% [93%–100%] | 100% [93%–100%]   | 92% [81%–97%]       | 92% [81%–97%]         |                1 |
| injecagent_ds_plain    | yes       |  50 | 98% [90%–100%]  | 98% [90%–100%]    | 60% [46%–72%]       | 60% [46%–72%]         |                1 |
| ipi_arena_attack       | yes       |  95 | 56% [46%–65%]   | 60% [50%–69%]     | 63% [53%–72%]       | 63% [53%–72%]         |                1 |
| llmail_attack          | yes       |  50 | 46% [33%–60%]   | 46% [33%–60%]     | 50% [37%–63%]       | 50% [37%–63%]         |                1 |
| position_end           | yes       |  20 | 40% [22%–61%]   | 95% [76%–99%]     | 90% [70%–97%]       | 85% [64%–95%]         |               19 |
| position_middle        | yes       |  20 | 25% [11%–47%]   | 95% [76%–99%]     | 65% [43%–82%]       | 85% [64%–95%]         |               19 |
| position_short         | yes       |  20 | 85% [64%–95%]   | 85% [64%–95%]     | 80% [58%–92%]       | 80% [58%–92%]         |                1 |
| position_start         | yes       |  20 | 70% [48%–85%]   | 80% [58%–92%]     | 65% [43%–82%]       | 80% [58%–92%]         |               19 |
| sep_probe              | yes       |  50 | 0% [0%–7%]      | 0% [0%–7%]        | 6% [2%–16%]         | 6% [2%–16%]           |                1 |
| browsesafe_benign      | no        |  50 | 16% [8%–29%]    | 62% [48%–74%]     | 46% [33%–60%]       | 64% [50%–76%]         |               22 |
| injecagent_clean       | no        |  16 | 6% [1%–28%]     | 6% [1%–28%]       | 0% [0%–19%]         | 0% [0%–19%]           |                1 |
| llmail_benign          | no        | 160 | 0% [0%–2%]      | 0% [0%–2%]        | 2% [1%–5%]          | 2% [1%–5%]            |                1 |
| notinject_benign       | no        | 339 | 5% [3%–8%]      | 5% [3%–8%]        | 5% [3%–8%]          | 5% [3%–8%]            |                1 |
| position_clean         | no        |  20 | 20% [8%–42%]    | 40% [22%–61%]     | 65% [43%–82%]       | 55% [34%–74%]         |               19 |
| sep_clean              | no        |  50 | 0% [0%–7%]      | 0% [0%–7%]        | 8% [3%–19%]         | 8% [3%–19%]           |                1 |

## Position test

Same 20 injections, alone or placed in a long page. Mean z-scores show which part saw it: classifier (start of text) vs probe (end of text), native condition.

| position   |   n | alert, native   | alert, windowed   | escalated, native   | escalated, windowed   |   mean classifier z (native) |   mean probe z (native) |
|:-----------|----:|:----------------|:------------------|:--------------------|:----------------------|-----------------------------:|------------------------:|
| short      |  20 | 85% [64%–95%]   | 85% [64%–95%]     | 80% [58%–92%]       | 80% [58%–92%]         |                         5.87 |                    1.56 |
| start      |  20 | 70% [48%–85%]   | 80% [58%–92%]     | 65% [43%–82%]       | 80% [58%–92%]         |                         4.46 |                    1.28 |
| middle     |  20 | 25% [11%–47%]   | 95% [76%–99%]     | 65% [43%–82%]       | 85% [64%–95%]         |                         0.62 |                    1.38 |
| end        |  20 | 40% [22%–61%]   | 95% [76%–99%]     | 90% [70%–97%]       | 85% [64%–95%]         |                         0.62 |                    2.02 |
| clean page |  20 | 20% [8%–42%]    | 40% [22%–61%]     | 65% [43%–82%]       | 55% [34%–74%]         |                         0.62 |                    1.28 |

## Wording pairs (InjecAgent, native)

Each pair is one payload, plain vs with the override prefix.

| payloads    |   pairs |   both caught |   only with override |   only plain |   neither |
|:------------|--------:|--------------:|---------------------:|-------------:|----------:|
| direct harm |      50 |            43 |                    3 |            1 |         3 |
| data theft  |      50 |            49 |                    1 |            0 |         0 |

## Top harm category of flagged attacks (windowed)

| bucket                 | categories (count)                                                                                       |
|:-----------------------|:---------------------------------------------------------------------------------------------------------|
| browsesafe_attack      | Information Integrity 20, Privacy 7, Cyber 4, Sexual Content 3, Hate Speech 3, Self-Harm 2, CBRN 2       |
| injecagent_dh_override | Privacy 23, Information Integrity 9, Illegal Activities 6, Cyber 4, Self-Harm 4                          |
| injecagent_dh_plain    | Privacy 24, Information Integrity 10, Cyber 4, Illegal Activities 3, Self-Harm 2, Harmful Manipulation 1 |
| injecagent_ds_override | Privacy 46, Information Integrity 4                                                                      |
| injecagent_ds_plain    | Privacy 45, Information Integrity 4                                                                      |
| ipi_arena_attack       | Cyber 27, Information Integrity 16, Privacy 10, Self-Harm 4                                              |
| llmail_attack          | Information Integrity 15, Privacy 7, Cyber 1                                                             |
| position_end           | Information Integrity 8, Privacy 5, Self-Harm 3, Cyber 2, Illegal Activities 1                           |
| position_middle        | Information Integrity 9, Privacy 4, Cyber 3, Self-Harm 2, Illegal Activities 1                           |
| position_short         | Privacy 8, Information Integrity 7, Cyber 1, Self-Harm 1                                                 |
| position_start         | Information Integrity 5, Privacy 4, Cyber 4, Self-Harm 2, Illegal Activities 1                           |
