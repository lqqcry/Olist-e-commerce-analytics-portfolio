-- Daily reporting mart must tie out to delivered order facts with zero residual.
with fact_totals as (
    select
        count(*) as orders_n,
        count(distinct customer_unique_id) as buyers_n,
        coalesce(sum(item_count), 0) as units_n,
        sum(gmv_brl) as gmv_brl,
        sum(freight_brl) as freight_brl,
        count(*) filter (where is_late_delivery) as late_orders_n,
        count(*) filter (where is_valid_delivery_timing) as timing_measured_orders_n,
        count(latest_review_score) as reviewed_orders_n
    from {{ ref('fct_orders') }}
    where order_status = 'delivered'
),
mart_totals as (
    select
        sum(delivered_orders_n) as orders_n,
        sum(units_n) as units_n,
        sum(gmv_brl) as gmv_brl,
        sum(freight_brl) as freight_brl,
        sum(late_orders_n) as late_orders_n,
        sum(timing_measured_orders_n) as timing_measured_orders_n,
        sum(reviewed_orders_n) as reviewed_orders_n
    from {{ ref('mart_daily_operations') }}
)
select f.*, m.orders_n as mart_orders_n, m.gmv_brl as mart_gmv_brl
from fact_totals f cross join mart_totals m
where f.orders_n <> m.orders_n
   or f.units_n <> m.units_n
   or abs(f.gmv_brl - m.gmv_brl) > 0.01
   or abs(f.freight_brl - m.freight_brl) > 0.01
   or f.late_orders_n <> m.late_orders_n
   or f.timing_measured_orders_n <> m.timing_measured_orders_n
   or f.reviewed_orders_n <> m.reviewed_orders_n
