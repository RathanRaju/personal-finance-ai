-- TimesFM via AI.FORECAST: a pre-trained model, so nothing to train or manage.
-- Placeholders filled by pfa/ml/forecast.py: {project}, {cutoff}, {horizon}
select
    account_id,
    cast(forecast_timestamp as date) as week_start,
    forecast_value,
    prediction_interval_lower_bound,
    prediction_interval_upper_bound
from AI.FORECAST(
    (
        select
            account_id,
            cast(week_start as timestamp) as week_start,
            cast(discretionary_spend as float64) as discretionary_spend
        from `{project}.pfa_marts.fct_weekly_spend`
        where is_complete_week
          and week_start < '{cutoff}'
    ),
    data_col => 'discretionary_spend',
    timestamp_col => 'week_start',
    id_cols => ['account_id'],
    horizon => {horizon},
    confidence_level => 0.8
)
