{#
  Categorise every transaction in three steps:
    1. rules  - the merchant_rules seed, matched on whole words, longest pattern wins
                (so "UBER EATS" beats "UBER", and "TESCO PFS" beats "TESCO")
    2. llm    - the merchant_llm_cache seed, written by `pfa categorise-merchants`
                (Gemini is asked once per unknown merchant, then the answer is cached in git)
    3. none   - left as Uncategorised (money out) or Other income (money in)
#}

with txns as (

    select * from {{ ref('stg_bank__transactions') }}

),

rules as (

    select * from {{ ref('merchant_rules') }}

),

llm_cache as (

    select * from {{ ref('merchant_llm_cache') }}

),

rule_matches as (

    select
        txns.transaction_id,
        rules.merchant_name,
        rules.category,
        row_number() over (
            partition by txns.transaction_id
            order by length(rules.pattern) desc, rules.pattern
        ) as match_rank
    from txns
    inner join rules
        on concat(' ', txns.merchant_key, ' ') like concat('% ', rules.pattern, ' %')

),

best_rule as (

    select * from rule_matches where match_rank = 1

)

select
    txns.*,
    coalesce(best_rule.merchant_name, llm_cache.merchant_name, txns.merchant_key) as merchant_name,
    coalesce(
        best_rule.category,
        llm_cache.category,
        case when txns.direction = 'in' then 'Other income' else 'Uncategorised' end
    ) as category,
    case
        when best_rule.category is not null then 'rule'
        when llm_cache.category is not null then 'llm'
        else 'none'
    end as category_source
from txns
left join best_rule
    on txns.transaction_id = best_rule.transaction_id
left join llm_cache
    on txns.merchant_key = llm_cache.merchant_key
