-- Grain: one row per order_id. All child tables are pre-aggregated to order grain first.
-- Amounts are in BRL. No status filtering here; reporting marts choose the analysis universe.
select
    o.order_id,
    o.customer_id,
    c.customer_unique_id,
    c.customer_city,
    c.customer_state,
    o.order_status,
    o.purchase_date,
    cast(date_trunc('month', cast(o.purchase_date as timestamp)) as date) as purchase_month,
    o.purchased_at,
    o.approved_at,
    o.handed_to_carrier_at,
    o.delivered_to_customer_at,
    o.estimated_delivery_at,
    coalesce(i.item_count, 0)                              as item_count,
    coalesce(i.product_count, 0)                           as product_count,
    coalesce(i.seller_count, 0)                            as seller_count,
    coalesce(i.merchandise_value_brl, 0)                   as gmv_brl,
    coalesce(i.freight_value_brl, 0)                       as freight_brl,
    coalesce(i.order_value_with_freight_brl, 0)            as order_value_with_freight_brl,
    coalesce(p.payment_row_count, 0)                       as payment_row_count,
    coalesce(p.payment_method_count, 0)                    as payment_method_count,
    coalesce(p.max_payment_installments, 0)                as max_payment_installments,
    coalesce(p.total_paid_brl, 0)                          as total_paid_brl,
    (p.order_id is not null)                               as has_payment_record,
    r.latest_review_id,
    r.latest_review_score,
    coalesce(r.review_count, 0)                            as review_count,
    r.average_review_score,
    coalesce(r.has_conflicting_review_scores, false)       as has_conflicting_review_scores,
    o.is_delivered_with_timestamp,
    o.is_valid_delivery_timing,
    o.is_late_delivery,
    o.order_to_approval_days,
    o.approval_to_carrier_days,
    o.carrier_to_customer_days,
    o.delivery_days_actual,
    o.delivery_days_estimated,
    o.delivery_days_vs_estimate,
    o.is_carrier_before_purchase,
    o.is_carrier_before_approval,
    o.is_delivered_before_carrier
from {{ ref('int_orders_delivery_metrics') }} o
left join {{ ref('stg_customers') }} c
    on c.customer_id = o.customer_id
left join {{ ref('int_order_items_aggregated') }} i
    on i.order_id = o.order_id
left join {{ ref('int_order_payments_aggregated') }} p
    on p.order_id = o.order_id
left join {{ ref('int_order_reviews_scored') }} r
    on r.order_id = o.order_id
