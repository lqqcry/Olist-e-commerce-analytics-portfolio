-- Joins to child aggregates must preserve exactly one output row per source order.
with source_count as (
    select count(*) as n from {{ ref('stg_orders') }}
),
fact_count as (
    select count(*) as n from {{ ref('fct_orders') }}
)
select source_count.n as source_orders, fact_count.n as fact_orders
from source_count cross join fact_count
where source_count.n <> fact_count.n
