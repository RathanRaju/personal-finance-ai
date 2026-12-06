with bounds as (

    select
        min(transaction_date) as start_date,
        max(transaction_date) as end_date
    from {{ ref('stg_bank__transactions') }}

),

spine as (

    {{ date_spine('bounds', 'start_date', 'end_date') }}

)

select
    date_day,
    extract(year from date_day) as year,
    extract(month from date_day) as month,
    {{ month_start('date_day') }} as month_start,
    {{ week_start('date_day') }} as week_start,
    {{ iso_day_of_week('date_day') }} as iso_day_of_week,
    {{ iso_day_of_week('date_day') }} in (6, 7) as is_weekend
from spine
