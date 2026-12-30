-- Grain: one row per purchase date, delivered orders only (realized operations view).
-- Rates use their correct denominators: late rate over orders with valid timing,
-- review metrics over orders that actually have a review. Amounts are in BRL.
with delivered as (
    select *
    from {{ ref('fct_orders') }}
    where order_status = 'delivered'
),
daily as (
    select
        purchase_date,
        count(*)                                                             as delivered_orders_n,
        count(distinct customer_unique_id)                                   as buyers_n,
        coalesce(sum(item_count), 0)                                         as units_n,
        cast(sum(gmv_brl) as decimal(18, 2))                                 as gmv_brl,
        cast(sum(freight_brl) as decimal(18, 2))                             as freight_brl,
        cast(sum(order_value_with_freight_brl) as decimal(18, 2))            as gmv_with_freight_brl,
        count(*) filter (where is_late_delivery)                             as late_orders_n,
        count(*) filter (where is_valid_delivery_timing)                     as timing_measured_orders_n,
        avg(delivery_days_actual) filter (where is_valid_delivery_timing)    as avg_delivery_days,
        count(latest_review_score)                                           as reviewed_orders_n,
        count(*) filter (where latest_review_score <= 2)                    as low_review_orders_n,
        avg(cast(latest_review_score as double))                             as avg_review_score
    from delivered
    group by purchase_date
)
select
    purchase_date,
    delivered_orders_n,
    buyers_n,
    units_n,
    gmv_brl,
    freight_brl,
    gmv_with_freight_brl,
    round(gmv_brl / nullif(delivered_orders_n, 0), 2)                         as aov_brl,
    round(units_n / nullif(delivered_orders_n, 0), 2)                         as items_per_order,
    late_orders_n,
    timing_measured_orders_n,
    round(100.0 * late_orders_n / nullif(timing_measured_orders_n, 0), 2)     as late_rate_pct,
    round(avg_delivery_days, 2)                                               as avg_delivery_days,
    reviewed_orders_n,
    low_review_orders_n,
    round(100.0 * low_review_orders_n / nullif(reviewed_orders_n, 0), 2)      as low_review_rate_pct,
    round(avg_review_score, 2)                                                as avg_review_score
from daily
