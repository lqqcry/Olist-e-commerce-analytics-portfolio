-- Grain: one row per seller, delivered order line items only.
-- Order-level review/late metrics are intentionally NOT attributed to sellers here:
-- multi-seller orders would double count them. Seller experience analysis needs
-- an explicit attribution rule in a separate analysis model.
with items as (
    select *
    from {{ ref('fct_order_items') }}
    where order_status = 'delivered'
),
aggregated as (
    select
        seller_id,
        cast(mode(seller_state) as varchar)                                   as seller_state,
        count(distinct order_id)                                              as orders_n,
        count(*)                                                              as units_n,
        count(distinct product_id)                                            as products_n,
        cast(sum(item_price_brl) as decimal(18, 2))                           as gmv_brl,
        cast(sum(freight_value_brl) as decimal(18, 2))                        as freight_brl
    from items
    group by seller_id
)
select
    seller_id,
    seller_state,
    orders_n,
    units_n,
    products_n,
    gmv_brl,
    freight_brl,
    round(gmv_brl / nullif(units_n, 0), 2)                                    as avg_item_price_brl,
    round(100.0 * gmv_brl / nullif(sum(gmv_brl) over (), 0), 2)              as gmv_share_pct
from aggregated
