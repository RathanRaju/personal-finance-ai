{#
  Rule-based anomaly flags - the transparent baseline that ML models must beat.
  Grain: one row per (transaction, rule). A transaction can trip more than one rule.

    duplicate_charge        same merchant + same amount again within 2 hours
    recurring_price_change  a recurring payment changed amount (any direction)
    new_subscription        first payment to a subscription merchant after the warm-up period
    unusual_large_spend     far above this account's recent spending in the category
    suspicious_card_spend   night-time card payment at a never-seen merchant

  Scored against the injected labels by `pfa evaluate`.
#}

with txns as (

    select * from {{ ref('fct_transactions') }}

),

history as (

    select account_id, min(transaction_date) as history_start
    from txns
    group by account_id

),

enriched as (

    select
        txns.*,
        history.history_start,
        {{ days_between('history.history_start', 'txns.transaction_date') }} as days_into_history,
        lag(txns.transaction_ts) over (
            partition by txns.account_id, txns.merchant_key, txns.amount
            order by txns.transaction_ts, txns.transaction_id
        ) as previous_identical_ts,
        row_number() over (
            partition by txns.account_id, txns.merchant_name
            order by txns.transaction_ts, txns.transaction_id
        ) as merchant_sequence,
        avg(txns.abs_amount) over recent_in_category as trailing_avg,
        stddev_samp(txns.abs_amount) over recent_in_category as trailing_std,
        count(*) over recent_in_category as trailing_count
    from txns
    inner join history
        on txns.account_id = history.account_id
    window recent_in_category as (
        partition by txns.account_id, txns.category, txns.direction
        order by txns.transaction_ts, txns.transaction_id
        rows between 60 preceding and 1 preceding
    )

),

duplicate_charge as (

    select
        transaction_id,
        'duplicate_charge' as anomaly_type,
        'high' as severity,
        concat(merchant_name, ' charged ', '£', {{ money_text('abs_amount') }}, ' again within ',
               cast({{ minutes_between('previous_identical_ts', 'transaction_ts') }} as {{ dbt.type_string() }}),
               ' minutes') as reason
    from enriched
    where direction = 'out'
      and transaction_type = 'CARD_PAYMENT'
      and previous_identical_ts is not null
      and {{ minutes_between('previous_identical_ts', 'transaction_ts') }} <= 120

),

recurring_price_change as (

    select
        charges.transaction_id,
        'recurring_price_change' as anomaly_type,
        case when charges.amount > charges.previous_amount then 'medium' else 'low' end as severity,
        concat(charges.merchant_name, ' changed from ', '£', {{ money_text('charges.previous_amount') }},
               ' to ', '£', {{ money_text('charges.amount') }}) as reason
    from {{ ref('int_recurring__charges') }} as charges
    inner join {{ ref('fct_recurring_payments') }} as recurring
        on charges.account_id = recurring.account_id
        and charges.merchant_name = recurring.merchant_name
    where charges.previous_amount is not null
      and abs(charges.amount - charges.previous_amount) > 0.01 * charges.previous_amount

),

new_subscription as (

    select
        transaction_id,
        'new_subscription' as anomaly_type,
        'medium' as severity,
        concat('New subscription: first payment of ', '£', {{ money_text('abs_amount') }},
               ' to ', merchant_name) as reason
    from enriched
    where direction = 'out'
      and category = 'Subscriptions'
      and merchant_sequence = 1
      and days_into_history >= {{ var('warmup_days') }}

),

unusual_large_spend as (

    select
        transaction_id,
        'unusual_large_spend' as anomaly_type,
        'medium' as severity,
        case
            when trailing_count >= 10 then concat(
                '£', {{ money_text('abs_amount') }}, ' at ', merchant_name, ' vs a typical ',
                '£', {{ money_text('trailing_avg') }}, ' for ', category)
            else concat('£', {{ money_text('abs_amount') }}, ' at ', merchant_name,
                        ' - large for a category you rarely spend in')
        end as reason
    from enriched
    where direction = 'out'
      and is_spending
      and transaction_type = 'CARD_PAYMENT'
      and abs_amount >= 100
      and (
          (trailing_count >= 10 and abs_amount > trailing_avg + 4 * coalesce(trailing_std, 0))
          or (trailing_count < 10 and abs_amount >= 500)
      )

),

suspicious_card_spend as (

    select
        transaction_id,
        'suspicious_card_spend' as anomaly_type,
        'high' as severity,
        concat('Card payment of ', '£', {{ money_text('abs_amount') }},
               ' in the middle of the night to a merchant never seen before: ',
               merchant_name) as reason
    from enriched
    where direction = 'out'
      and transaction_type = 'CARD_PAYMENT'
      and extract(hour from transaction_ts) < 5
      and merchant_sequence = 1
      and abs_amount >= 40
      and days_into_history >= {{ var('warmup_days') }}

),

flags as (

    select * from duplicate_charge
    union all
    select * from recurring_price_change
    union all
    select * from new_subscription
    union all
    select * from unusual_large_spend
    union all
    select * from suspicious_card_spend

)

select
    concat(flags.transaction_id, '_', flags.anomaly_type) as flag_id,
    flags.transaction_id,
    txns.account_id,
    txns.transaction_ts,
    txns.transaction_date,
    txns.merchant_name,
    txns.category,
    txns.abs_amount as amount,
    flags.anomaly_type,
    flags.severity,
    flags.reason
from flags
inner join txns
    on flags.transaction_id = txns.transaction_id
