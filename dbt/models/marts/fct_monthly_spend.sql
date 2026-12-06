{# Monthly spending per account and category - the table most questions are answered from.
   The month is worked out in its own step so the GROUP BY uses plain columns, which
   BigQuery requires (it won't match an expression nested inside another function). #}

with spending as (

    select
        account_id,
        {{ month_start('transaction_date') }} as month_start,
        category,
        category_group,
        spend_amount
    from {{ ref('fct_transactions') }}
    where is_spending

),

monthly as (

    select
        account_id,
        month_start,
        category,
        min(category_group) as category_group,
        sum(spend_amount) as spend_amount,
        count(*) as transaction_count
    from spending
    group by account_id, month_start, category

)

select
    concat(account_id, '_', cast(month_start as {{ dbt.type_string() }}), '_', category)
        as monthly_spend_id,
    account_id,
    month_start,
    category,
    category_group,
    spend_amount,
    transaction_count
from monthly
