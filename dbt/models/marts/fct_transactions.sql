{{ config(
    partition_by=(
        {'field': 'transaction_date', 'data_type': 'date', 'granularity': 'month'}
        if target.type == 'bigquery' and var('use_partitioning') else none
    ),
    cluster_by=(['account_id', 'category'] if target.type == 'bigquery' else none)
) }}

with txns as (

    select * from {{ ref('int_transactions__categorised') }}

),

categories as (

    select * from {{ ref('dim_category') }}

),

recurring as (

    select account_id, merchant_name from {{ ref('fct_recurring_payments') }}

)

select
    txns.transaction_id,
    txns.account_id,
    txns.transaction_ts,
    txns.transaction_date,
    {{ dbt.hash('txns.merchant_name') }} as merchant_id,
    txns.merchant_name,
    txns.merchant_key,
    txns.category,
    categories.category_group,
    categories.is_spending,
    txns.category_source,
    txns.direction,
    txns.amount,
    txns.abs_amount,
    -- Spending is positive; refunds in a spending category reduce it.
    case when categories.is_spending then -txns.amount else 0 end as spend_amount,
    -- Payments to a detected recurring payee (rent, bills, subscriptions). Forecasting
    -- treats these as known and only predicts the rest.
    (recurring.merchant_name is not null and txns.direction = 'out') as is_recurring_payment,
    txns.transaction_type,
    txns.raw_description,
    txns.balance_after
from txns
left join categories
    on txns.category = categories.category
left join recurring
    on txns.account_id = recurring.account_id
    and txns.merchant_name = recurring.merchant_name
