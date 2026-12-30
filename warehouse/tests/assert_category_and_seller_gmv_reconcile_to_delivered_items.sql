-- Both dimension marts are alternative slices of the same delivered line-item universe.
with item_totals as (
    select
        count(*) as units_n,
        sum(item_price_brl) as gmv_brl,
        sum(freight_value_brl) as freight_brl
    from {{ ref('fct_order_items') }}
    where order_status = 'delivered'
),
category_totals as (
    select
        sum(units_n) as units_n,
        sum(gmv_brl) as gmv_brl,
        sum(freight_brl) as freight_brl
    from {{ ref('mart_category_performance') }}
),
seller_totals as (
    select
        sum(units_n) as units_n,
        sum(gmv_brl) as gmv_brl,
        sum(freight_brl) as freight_brl
    from {{ ref('mart_seller_performance') }}
)
select i.*, c.gmv_brl as category_gmv, s.gmv_brl as seller_gmv
from item_totals i cross join category_totals c cross join seller_totals s
where i.units_n <> c.units_n or i.units_n <> s.units_n
   or abs(i.gmv_brl - c.gmv_brl) > 0.01
   or abs(i.gmv_brl - s.gmv_brl) > 0.01
   or abs(i.freight_brl - c.freight_brl) > 0.01
   or abs(i.freight_brl - s.freight_brl) > 0.01
