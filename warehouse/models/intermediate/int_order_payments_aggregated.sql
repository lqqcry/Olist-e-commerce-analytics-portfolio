-- Grain: one row per order. Payments are aggregated for comparison/payment analysis only.
select
    order_id,
    count(*)                                                as payment_row_count,
    count(distinct payment_type)                            as payment_method_count,
    max(payment_installments)                               as max_payment_installments,
    cast(sum(payment_value_brl) as decimal(18, 2))          as total_paid_brl
from {{ ref('stg_order_payments') }}
group by order_id
