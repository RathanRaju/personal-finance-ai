with source as (

    select * from {{ source('bank', 'transactions') }}

)

select
    transaction_id,
    account_id,
    transaction_ts,
    cast(transaction_ts as date) as transaction_date,
    description as raw_description,
    {{ clean_descriptor('description') }} as merchant_key,
    amount,
    abs(amount) as abs_amount,
    case when amount < 0 then 'out' else 'in' end as direction,
    transaction_type,
    balance_after,
    currency
from source
