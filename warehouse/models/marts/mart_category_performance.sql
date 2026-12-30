-- Grain: one row per displayed category, delivered order line items only.
-- Merchandise GMV is sum(item price); freight is kept separate. Category unknown is kept visible.
with items as (
    select *
    from {{ ref('fct_order_items') }}
    where order_status = 'delivered'
),
aggregated as (
    select
        category_display,
        count(distinct order_id)                                              as orders_n,
        count(*)                                                              as units_n,
        count(distinct product_id)                                            as products_n,
        count(distinct seller_id)                                             as sellers_n,
        cast(sum(item_price_brl) as decimal(18, 2))                           as gmv_brl,
        cast(sum(freight_value_brl) as decimal(18, 2))                        as freight_brl
    from items
    group by category_display
)
select
    category_display,
    orders_n,
    units_n,
    products_n,
    sellers_n,
    gmv_brl,
    freight_brl,
    round(gmv_brl / nullif(units_n, 0), 2)                                    as avg_item_price_brl,
    round(100.0 * gmv_brl / nullif(sum(gmv_brl) over (), 0), 2)              as gmv_share_pct
from aggregated
