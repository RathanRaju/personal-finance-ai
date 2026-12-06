{{ config(severity='warn') }}

-- Warns when more than 5% of transactions have no category from the rules or the
-- LLM cache. Fix: run `pfa categorise-merchants`, then `dbt build` again.

select
    count(*) as transactions,
    sum(case when category_source = 'none' then 1 else 0 end) as uncategorised
from {{ ref('fct_transactions') }}
having sum(case when category_source = 'none' then 1 else 0 end) > 0.05 * count(*)
