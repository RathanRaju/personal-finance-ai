# Evaluation report

Generated 2026-12-06 16:05 on the synthetic dataset. The rules were written alongside the generator, so treat high scores as proof the plumbing works - the real test is the false-positive list and real data.

## Categorisation

| step   |   transactions | share   | accuracy   |
|:-------|---------------:|:--------|:-----------|
| llm    |            516 | 7.6%    | 95.3%      |
| rule   |           6266 | 92.4%   | 100.0%     |

Overall accuracy (uncategorised counts as wrong): **99.6%**

Most common mistakes:

| true_category    | category   |   transactions |
|:-----------------|:-----------|---------------:|
| Other income     | Transfers  |             14 |
| Freelance income | Salary     |             10 |

## Anomaly detection (rules in dbt)

Transaction-level precision **81.2%**, recall **100.0%** (69 flagged, 56 injected).

| rule                   |   flags |   true positives | precision   |
|:-----------------------|--------:|-----------------:|:------------|
| duplicate_charge       |       8 |                8 | 100.0%      |
| new_subscription       |       4 |                4 | 100.0%      |
| recurring_price_change |      36 |               36 | 100.0%      |
| suspicious_card_spend  |       4 |                4 | 100.0%      |
| unusual_large_spend    |      18 |                5 | 27.8%       |

| injected anomaly       |   count |   caught | recall   |
|:-----------------------|--------:|---------:|:---------|
| duplicate_charge       |       8 |        8 | 100.0%   |
| new_subscription       |       4 |        4 | 100.0%   |
| recurring_price_change |      36 |       36 | 100.0%   |
| suspicious_card_spend  |       4 |        4 | 100.0%   |
| unusual_large_spend    |       4 |        4 | 100.0%   |

False positives (worth reading - most are real but expected events):

| transaction_date   | merchant_name   |   amount | anomaly_type        |
|:-------------------|:----------------|---------:|:--------------------|
| 2025-02-18         | Toby Carvery    |   154.6  | unusual_large_spend |
| 2025-03-01         | Admiral         |   670.45 | unusual_large_spend |
| 2025-06-09         | Jet2holidays    |  2023.2  | unusual_large_spend |
| 2026-03-16         | Admiral         |   696.35 | unusual_large_spend |
| 2026-05-31         | Next            |   144.89 | unusual_large_spend |
| 2026-06-14         | Jet2holidays    |  1778.81 | unusual_large_spend |
| 2025-01-31         | Trainline       |   116.87 | unusual_large_spend |
| 2026-08-08         | Airbnb          |   510.38 | unusual_large_spend |
| 2026-09-14         | ATG Tickets     |   117.3  | unusual_large_spend |
| 2026-01-18         | Trainline       |   119.22 | unusual_large_spend |
| 2025-01-25         | Nando's         |   115.08 | unusual_large_spend |
| 2025-01-26         | Amazon          |   135.35 | unusual_large_spend |
| 2025-08-25         | Airbnb          |   638.93 | unusual_large_spend |
