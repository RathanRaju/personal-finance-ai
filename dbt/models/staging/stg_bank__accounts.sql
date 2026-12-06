select
    account_id,
    persona_id,
    owner_name,
    profile,
    account_type,
    currency,
    opening_balance,
    opening_date
from {{ source('bank', 'accounts') }}
