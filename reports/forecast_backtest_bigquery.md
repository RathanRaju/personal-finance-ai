# Forecast backtest - weekly discretionary spend

Generated 2026-12-06 15:44. Hold-out: last 12 complete weeks per account; averaged over 4 accounts. 'total error' = how far off the whole period's spend was (absolute).

| model                    | MAE (£/week)   | MAPE   | total error   |
|:-------------------------|:---------------|:-------|:--------------|
| TimesFM (AI.FORECAST)    | £107.93        | 50.8%  | 13.2%         |
| median of last 8 weeks   | £110.22        | 47.6%  | 20.6%         |
| ARIMA_PLUS (BigQuery ML) | £124.12        | 69.4%  | 10.2%         |
| same week last year      | £176.54        | 87.4%  | 20.5%         |
| exponential smoothing    | £227.78        | 126.0% | 67.1%         |
| mean of last 4 weeks     | £253.88        | 139.9% | 70.9%         |
| naive (last week)        | £677.38        | 317.2% | 210.8%        |

Best so far: **TimesFM (AI.FORECAST)**.
