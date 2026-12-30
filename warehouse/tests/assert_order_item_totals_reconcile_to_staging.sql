-- Aggregation must preserve unit count and total merchandise/freight value.
with staging_totals as (
    select
        count(*) as item_rows,
        sum(price_brl) as price_total,
        sum(freight_value_brl) as freight_total
    from {{ ref('stg_order_items') }}
),
aggregated_totals as (
    select
        sum(item_count) as item_rows,
        sum(merchandise_value_brl) as price_total,
        sum(freight_value_brl) as freight_total
    from {{ ref('int_order_items_aggregated') }}
)
select s.*, a.*
from staging_totals s cross join aggregated_totals a
where s.item_rows <> a.item_rows
   or abs(s.price_total - a.price_total) > 0.01
   or abs(s.freight_total - a.freight_total) > 0.01
