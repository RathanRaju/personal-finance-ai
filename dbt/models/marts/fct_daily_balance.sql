{# One row per account per day, including days with no transactions. #}

with accounts as (

    select account_id, opening_balance, opening_date from {{ ref('dim_account') }}

),

days as (

    select date_day from {{ ref('dim_date') }}

),

daily as (

    select
        account_id,
        transaction_date,
        sum(case when amount > 0 then amount else 0 end) as money_in,
        sum(case when amount < 0 then -amount else 0 end) as money_out,
        sum(amount) as net_flow,
        sum(spend_amount) as spend_amount,
        count(*) as transaction_count
    from {{ ref('fct_transactions') }}
    group by account_id, transaction_date

),

grid as (

    select accounts.account_id, accounts.opening_balance, days.date_day
    from accounts
    cross join days
    where days.date_day >= accounts.opening_date

)

select
    concat(grid.account_id, '_', cast(grid.date_day as {{ dbt.type_string() }})) as daily_balance_id,
    grid.account_id,
    grid.date_day,
    coalesce(daily.money_in, 0) as money_in,
    coalesce(daily.money_out, 0) as money_out,
    coalesce(daily.net_flow, 0) as net_flow,
    coalesce(daily.spend_amount, 0) as spend_amount,
    coalesce(daily.transaction_count, 0) as transaction_count,
    grid.opening_balance + sum(coalesce(daily.net_flow, 0)) over (
        partition by grid.account_id
        order by grid.date_day
        rows between unbounded preceding and current row
    ) as closing_balance
from grid
left join daily
    on grid.account_id = daily.account_id
    and grid.date_day = daily.transaction_date
