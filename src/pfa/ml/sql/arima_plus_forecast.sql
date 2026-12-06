-- Forecast from the ARIMA_PLUS model trained by arima_plus_train.sql.
select
    account_id,
    cast(forecast_timestamp as date) as week_start,
    forecast_value,
    prediction_interval_lower_bound,
    prediction_interval_upper_bound
from ML.FORECAST(
    model `{project}.pfa_ml.discretionary_spend_arima`,
    struct({horizon} as horizon, 0.8 as confidence_level)
)
