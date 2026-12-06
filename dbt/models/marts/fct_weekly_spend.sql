{# Weekly spending per account (ISO weeks), with zero-spend weeks filled in.
   discretionary_spend leaves out recurring payments (rent, bills, subscriptions):
   those are already known from fct_recurring_payments, so the models forecast the rest. #}

with weeks as (

    select
        week_start,
        count(*) as days_in_data
    from {{ ref('dim_date') }}
    group by week_start

),

accounts as (

    select account_id from {{ ref('dim_account') }}

),

spend as (

    select
        account_id,
        {{ week_start('transaction_date') }} as week_start,
        sum(spend_amount) as weekly_spend,
        sum(case when is_recurring_payment then 0 else spend_amount end) as discretionary_spend,
        count(*) as transaction_count
    from {{ ref('fct_transactions') }}
    where is_spending
    group by 1, 2

)

select
    concat(accounts.account_id, '_', cast(weeks.week_start as {{ dbt.type_string() }})) as weekly_spend_id,
    accounts.account_id,
    weeks.week_start,
    coalesce(spend.weekly_spend, 0) as weekly_spend,
    coalesce(spend.discretionary_spend, 0) as discretionary_spend,
    coalesce(spend.transaction_count, 0) as transaction_count,
    weeks.days_in_data = 7 as is_complete_week
from accounts
cross join weeks
left join spend
    on accounts.account_id = spend.account_id
    and weeks.week_start = spend.week_start
