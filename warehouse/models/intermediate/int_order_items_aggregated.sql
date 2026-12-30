-- Grain: one row per order. Roll line items up so joins to order-level facts never fan out.
select
    order_id,
    count(*)                                                as item_count,
    count(distinct product_id)                              as product_count,
    count(distinct seller_id)                               as seller_count,
    cast(sum(price_brl) as decimal(18, 2))                  as merchandise_value_brl,
    cast(sum(freight_value_brl) as decimal(18, 2))          as freight_value_brl,
    cast(sum(price_brl + freight_value_brl) as decimal(18, 2)) as order_value_with_freight_brl
from {{ ref('stg_order_items') }}
group by order_id
