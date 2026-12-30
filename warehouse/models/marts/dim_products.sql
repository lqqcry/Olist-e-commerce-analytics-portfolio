-- Grain: one row per product. Category keeps a deterministic fallback chain.
select
    p.product_id,
    p.category_name_pt,
    t.category_name_en,
    coalesce(t.category_name_en, p.category_name_pt, 'unknown') as category_display,
    p.product_name_length,
    p.product_description_length,
    p.product_photos_qty,
    p.product_weight_g,
    p.product_length_cm,
    p.product_height_cm,
    p.product_width_cm
from {{ ref('stg_products') }} p
left join {{ ref('stg_category_translation') }} t
    on t.category_name_pt = p.category_name_pt
