-- Income, tax and transfers must never count as spending.

select transaction_id, category, spend_amount
from {{ ref('fct_transactions') }}
where not is_spending
  and spend_amount <> 0
