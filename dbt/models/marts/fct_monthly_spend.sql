{# Monthly spending per account and category - the table most questions are answered from. #}

select
    concat(
        account_id, '_', cast({{ month_start('transaction_date') }} as {{ dbt.type_string() }}),
        '_', category
    ) as monthly_spend_id,
    account_id,
    {{ month_start('transaction_date') }} as month_start,
    category,
    min(category_group) as category_group,
    sum(spend_amount) as spend_amount,
    count(*) as transaction_count
from {{ ref('fct_transactions') }}
where is_spending
group by account_id, {{ month_start('transaction_date') }}, category
