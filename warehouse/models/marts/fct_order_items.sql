-- Grain: one row per order line item. Line-level fact for category and seller analysis.
select
    i.order_id || ':' || cast(i.order_item_id as varchar)  as order_item_key,
    i.order_id,
    i.order_item_id,
    c.customer_unique_id,
    o.order_status,
    o.purchase_date,
    cast(date_trunc('month', cast(o.purchase_date as timestamp)) as date) as purchase_month,
    i.product_id,
    p.category_name_pt,
    p.category_name_en,
    p.category_display,
    i.seller_id,
    s.seller_state,
    i.shipping_limit_at,
    i.price_brl                                            as item_price_brl,
    i.freight_value_brl,
    cast(i.price_brl + i.freight_value_brl as decimal(18, 2)) as item_total_brl
from {{ ref('stg_order_items') }} i
inner join {{ ref('stg_orders') }} o
    on o.order_id = i.order_id
left join {{ ref('stg_customers') }} c
    on c.customer_id = o.customer_id
left join {{ ref('dim_products') }} p
    on p.product_id = i.product_id
left join {{ ref('dim_sellers') }} s
    on s.seller_id = i.seller_id
