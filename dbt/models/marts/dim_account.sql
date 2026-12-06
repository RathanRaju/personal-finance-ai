with accounts as (

    select * from {{ ref('stg_bank__accounts') }}

),

ranked as (

    select
        account_id,
        transaction_date,
        balance_after,
        row_number() over (
            partition by account_id order by transaction_ts desc, transaction_id desc
        ) as recency_rank,
        count(*) over (partition by account_id) as transaction_count,
        min(transaction_date) over (partition by account_id) as first_transaction_date
    from {{ ref('stg_bank__transactions') }}

)

select
    accounts.account_id,
    accounts.persona_id,
    accounts.owner_name,
    accounts.profile,
    accounts.account_type,
    accounts.currency,
    accounts.opening_balance,
    accounts.opening_date,
    ranked.first_transaction_date,
    ranked.transaction_date as last_transaction_date,
    ranked.transaction_count,
    ranked.balance_after as current_balance
from accounts
left join ranked
    on accounts.account_id = ranked.account_id
    and ranked.recency_rank = 1
