{#
  Detects recurring payments (subscriptions, bills, standing orders) from payment
  history alone - no merchant list needed. A merchant counts as recurring when it has
  at least 3 payments, most gaps between them sit in one cadence band, and the amount
  barely moves (price rises are allowed).

  Note: this is a batch view over the full history, so it "knows" a merchant became
  recurring even at its earliest payments. Fine for analytics; a real-time alerting
  system would recompute it as of each transaction date.
#}

with charges as (

    select * from {{ ref('int_recurring__charges') }}

),

as_of as (

    select max(date_day) as as_of_date from {{ ref('dim_date') }}

),

stats as (

    select
        account_id,
        merchant_name,
        min(category) as category,
        count(*) as charge_count,
        min(transaction_date) as first_charge_date,
        max(transaction_date) as last_charge_date,
        avg(days_since_previous) as avg_interval_days,
        avg(case when days_since_previous is null then null
                 when days_since_previous between 27 and 29 then 1.0 else 0.0 end) as share_four_weekly,
        avg(case when days_since_previous is null then null
                 when days_since_previous between 25 and 38 then 1.0 else 0.0 end) as share_monthly,
        avg(case when days_since_previous is null then null
                 when days_since_previous between 5 and 9 then 1.0 else 0.0 end) as share_weekly,
        stddev_samp(amount) / nullif(avg(amount), 0) as amount_variation
    from charges
    group by account_id, merchant_name

),

latest as (

    select account_id, merchant_name, amount as latest_amount, previous_amount
    from charges
    where charge_number_desc = 1

),

classified as (

    select
        stats.*,
        latest.latest_amount,
        latest.previous_amount,
        case
            when stats.charge_count < 3 then null
            when stats.share_four_weekly >= 0.8 then 'four_weekly'
            when stats.share_monthly >= 0.75 then 'monthly'
            when stats.share_weekly >= 0.75 then 'weekly'
        end as cadence,
        as_of.as_of_date
    from stats
    inner join latest
        on stats.account_id = latest.account_id
        and stats.merchant_name = latest.merchant_name
    cross join as_of

)

select
    concat(account_id, '_', merchant_name) as recurring_id,
    account_id,
    merchant_name,
    category,
    cadence,
    charge_count,
    first_charge_date,
    last_charge_date,
    round(avg_interval_days, 1) as avg_interval_days,
    latest_amount,
    previous_amount,
    latest_amount <> coalesce(previous_amount, latest_amount) as changed_at_last_charge,
    latest_amount * case cadence when 'monthly' then 12 when 'four_weekly' then 13 else 52 end
        as annualised_cost,
    {{ add_days('last_charge_date',
                "case cadence when 'monthly' then 30 when 'four_weekly' then 28 else 7 end") }}
        as next_expected_date,
    {{ days_between('last_charge_date', 'as_of_date') }}
        <= case cadence when 'weekly' then 14 else 45 end as is_active
from classified
where cadence is not null
  and coalesce(amount_variation, 0) <= 0.25
