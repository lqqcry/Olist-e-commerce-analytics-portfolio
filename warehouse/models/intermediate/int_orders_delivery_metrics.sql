-- Grain: one row per order. Delivery metrics are derived but never filter orders here.
-- Late = delivered timestamp strictly later than the estimated delivery timestamp.
select
    *,
    coalesce(handed_to_carrier_at < purchased_at, false)   as is_carrier_before_purchase,
    coalesce(handed_to_carrier_at < approved_at, false)    as is_carrier_before_approval,
    coalesce(delivered_to_customer_at < handed_to_carrier_at, false) as is_delivered_before_carrier,
    (
        order_status = 'delivered'
        and delivered_to_customer_at is not null
    )                                                      as is_delivered_with_timestamp,
    (
        order_status = 'delivered'
        and delivered_to_customer_at is not null
        and estimated_delivery_at is not null
        and purchased_at is not null
    )                                                      as is_valid_delivery_timing,
    case
        when order_status = 'delivered'
             and delivered_to_customer_at is not null
             and estimated_delivery_at is not null
             and purchased_at is not null
        then (delivered_to_customer_at > estimated_delivery_at)
        else null
    end                                                    as is_late_delivery,
    date_diff('second', purchased_at, approved_at) / 86400.0            as order_to_approval_days,
    date_diff('second', approved_at, handed_to_carrier_at) / 86400.0     as approval_to_carrier_days,
    date_diff('second', handed_to_carrier_at, delivered_to_customer_at) / 86400.0 as carrier_to_customer_days,
    date_diff('second', purchased_at, delivered_to_customer_at) / 86400.0 as delivery_days_actual,
    date_diff('second', purchased_at, estimated_delivery_at) / 86400.0    as delivery_days_estimated,
    date_diff('second', estimated_delivery_at, delivered_to_customer_at) / 86400.0 as delivery_days_vs_estimate
from {{ ref('stg_orders') }}
