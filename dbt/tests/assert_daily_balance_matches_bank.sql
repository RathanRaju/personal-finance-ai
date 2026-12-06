-- Reconciliation: our rebuilt end-of-day balance must equal the balance the bank
-- itself reported after the last transaction of each day. Any row returned = a break.

with bank_end_of_day as (

    select
        account_id,
        transaction_date,
        balance_after,
        row_number() over (
            partition by account_id, transaction_date
            order by transaction_ts desc, transaction_id desc
        ) as recency_rank
    from {{ ref('stg_bank__transactions') }}

)

select
    bank.account_id,
    bank.transaction_date,
    bank.balance_after as bank_balance,
    daily.closing_balance as rebuilt_balance
from bank_end_of_day as bank
inner join {{ ref('fct_daily_balance') }} as daily
    on bank.account_id = daily.account_id
    and bank.transaction_date = daily.date_day
where bank.recency_rank = 1
  and abs(bank.balance_after - daily.closing_balance) > 0.005
