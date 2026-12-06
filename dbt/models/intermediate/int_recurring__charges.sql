{# Every outgoing payment, with the previous payment to the same merchant alongside it. #}

with outgoing as (

    select
        account_id,
        merchant_name,
        category,
        transaction_id,
        transaction_date,
        abs_amount as amount
    from {{ ref('int_transactions__categorised') }}
    where direction = 'out'

),

sequenced as (

    select
        *,
        lag(transaction_date) over merchant_history as previous_date,
        lag(amount) over merchant_history as previous_amount,
        row_number() over merchant_history as charge_number,
        row_number() over (
            partition by account_id, merchant_name
            order by transaction_date desc, transaction_id desc
        ) as charge_number_desc
    from outgoing
    window merchant_history as (
        partition by account_id, merchant_name
        order by transaction_date, transaction_id
    )

)

select
    *,
    {{ days_between('previous_date', 'transaction_date') }} as days_since_previous
from sequenced
