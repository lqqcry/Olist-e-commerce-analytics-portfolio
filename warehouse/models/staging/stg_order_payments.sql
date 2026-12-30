-- Staging: payment rows are at payment-installment/sequence grain, not order grain.
select
    cast(order_id as varchar)                            as order_id,
    cast(payment_sequential as integer)                  as payment_sequential,
    lower(trim(cast(payment_type as varchar)))           as payment_type,
    cast(payment_installments as integer)                as payment_installments,
    cast(round(payment_value, 2) as decimal(18, 2))      as payment_value_brl
from {{ source('raw', 'order_payments') }}
