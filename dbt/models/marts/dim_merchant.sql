select
    merchant_id,
    merchant_name,
    min(category) as category,
    min(category_source) as category_source,
    count(*) as transaction_count,
    min(transaction_date) as first_seen_date,
    max(transaction_date) as last_seen_date,
    sum(spend_amount) as lifetime_spend
from {{ ref('fct_transactions') }}
group by merchant_id, merchant_name
