-- ARIMA_PLUS: trained per account, with UK holidays. More tuning options than TimesFM.
-- Placeholders filled by pfa/ml/forecast.py: {project}, {cutoff}, {horizon}
-- Free tier: BigQuery ML's CREATE MODEL allowance covers this many times over.
create or replace model `{project}.pfa_ml.discretionary_spend_arima`
options (
    model_type = 'ARIMA_PLUS',
    time_series_timestamp_col = 'week_start',
    time_series_data_col = 'discretionary_spend',
    time_series_id_col = 'account_id',
    data_frequency = 'WEEKLY',
    holiday_region = 'GB',
    horizon = {horizon}
) as
select
    account_id,
    cast(week_start as timestamp) as week_start,
    cast(discretionary_spend as float64) as discretionary_spend
from `{project}.pfa_marts.fct_weekly_spend`
where is_complete_week
  and week_start < '{cutoff}'
