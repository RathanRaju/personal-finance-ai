-- Phase 5 starter: weeks whose spending the ARIMA_PLUS model finds unlikely.
-- Run after arima_plus_train.sql; compare the weeks it flags with fct_anomaly_flags.
select
    account_id,
    cast(week_start as date) as week_start,
    discretionary_spend,
    is_anomaly,
    anomaly_probability
from ML.DETECT_ANOMALIES(
    model `{project}.pfa_ml.discretionary_spend_arima`,
    struct(0.95 as anomaly_prob_threshold)
)
where is_anomaly
order by anomaly_probability desc
