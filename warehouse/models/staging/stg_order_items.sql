-- Staging: one row per order line item; money in BRL with two decimal places.
select
    cast(order_id as varchar)                            as order_id,
    cast(order_item_id as integer)                       as order_item_id,
    cast(product_id as varchar)                          as product_id,
    cast(seller_id as varchar)                           as seller_id,
    cast(shipping_limit_date as timestamp)               as shipping_limit_at,
    cast(round(price, 2) as decimal(18, 2))              as price_brl,
    cast(round(freight_value, 2) as decimal(18, 2))      as freight_value_brl
from {{ source('raw', 'order_items') }}
