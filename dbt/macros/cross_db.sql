{#
  Small cross-database helpers so the same models run on DuckDB (local, `default__`)
  and BigQuery (`bigquery__`). Each one is the smallest difference that matters.
#}

{# Normalise a bank descriptor: upper-case, letters and spaces only, single spaces.
   "AMZN MKTP UK*2K4LT8" -> "AMZN MKTP UK K LT"   "TESCO STORES 3021 LEEDS" -> "TESCO STORES LEEDS" #}
{% macro clean_descriptor(column) -%}
  {{ return(adapter.dispatch('clean_descriptor')(column)) }}
{%- endmacro %}

{% macro default__clean_descriptor(column) -%}
  trim(regexp_replace(regexp_replace(upper({{ column }}), '[^A-Z ]', ' ', 'g'), ' +', ' ', 'g'))
{%- endmacro %}

{% macro bigquery__clean_descriptor(column) -%}
  trim(regexp_replace(regexp_replace(upper({{ column }}), r'[^A-Z ]', ' '), r' +', ' '))
{%- endmacro %}


{% macro month_start(column) -%}
  {{ return(adapter.dispatch('month_start')(column)) }}
{%- endmacro %}

{% macro default__month_start(column) -%}
  cast(date_trunc('month', {{ column }}) as date)
{%- endmacro %}

{% macro bigquery__month_start(column) -%}
  date_trunc({{ column }}, month)
{%- endmacro %}


{# ISO weeks start on Monday in both engines. #}
{% macro week_start(column) -%}
  {{ return(adapter.dispatch('week_start')(column)) }}
{%- endmacro %}

{% macro default__week_start(column) -%}
  cast(date_trunc('week', {{ column }}) as date)
{%- endmacro %}

{% macro bigquery__week_start(column) -%}
  date_trunc({{ column }}, isoweek)
{%- endmacro %}


{# 1 = Monday ... 7 = Sunday #}
{% macro iso_day_of_week(column) -%}
  {{ return(adapter.dispatch('iso_day_of_week')(column)) }}
{%- endmacro %}

{% macro default__iso_day_of_week(column) -%}
  isodow({{ column }})
{%- endmacro %}

{% macro bigquery__iso_day_of_week(column) -%}
  mod(extract(dayofweek from {{ column }}) + 5, 7) + 1
{%- endmacro %}


{% macro days_between(start_date, end_date) -%}
  {{ return(adapter.dispatch('days_between')(start_date, end_date)) }}
{%- endmacro %}

{% macro default__days_between(start_date, end_date) -%}
  date_diff('day', {{ start_date }}, {{ end_date }})
{%- endmacro %}

{% macro bigquery__days_between(start_date, end_date) -%}
  date_diff({{ end_date }}, {{ start_date }}, day)
{%- endmacro %}


{% macro minutes_between(start_ts, end_ts) -%}
  {{ return(adapter.dispatch('minutes_between')(start_ts, end_ts)) }}
{%- endmacro %}

{% macro default__minutes_between(start_ts, end_ts) -%}
  date_diff('minute', {{ start_ts }}, {{ end_ts }})
{%- endmacro %}

{% macro bigquery__minutes_between(start_ts, end_ts) -%}
  datetime_diff({{ end_ts }}, {{ start_ts }}, minute)
{%- endmacro %}


{% macro add_days(date_column, days) -%}
  {{ return(adapter.dispatch('add_days')(date_column, days)) }}
{%- endmacro %}

{% macro default__add_days(date_column, days) -%}
  ({{ date_column }} + cast({{ days }} as integer))
{%- endmacro %}

{% macro bigquery__add_days(date_column, days) -%}
  date_add({{ date_column }}, interval cast({{ days }} as int64) day)
{%- endmacro %}


{# Money as text with two decimals, for human-readable reasons ("12.99"). #}
{% macro money_text(column) -%}
  {{ return(adapter.dispatch('money_text')(column)) }}
{%- endmacro %}

{% macro default__money_text(column) -%}
  printf('%.2f', cast({{ column }} as double))
{%- endmacro %}

{% macro bigquery__money_text(column) -%}
  format('%.2f', cast({{ column }} as float64))
{%- endmacro %}


{# One row per day between two columns of a one-row CTE. #}
{% macro date_spine(bounds_cte, start_column, end_column) -%}
  {{ return(adapter.dispatch('date_spine')(bounds_cte, start_column, end_column)) }}
{%- endmacro %}

{% macro default__date_spine(bounds_cte, start_column, end_column) -%}
  select cast(generated_day as date) as date_day
  from (
      select unnest(generate_series(
          cast({{ start_column }} as date), cast({{ end_column }} as date), interval 1 day
      )) as generated_day
      from {{ bounds_cte }}
  )
{%- endmacro %}

{% macro bigquery__date_spine(bounds_cte, start_column, end_column) -%}
  select date_day
  from {{ bounds_cte }},
      unnest(generate_date_array(cast({{ start_column }} as date), cast({{ end_column }} as date))) as date_day
{%- endmacro %}
