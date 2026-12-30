-- Staging: Portuguese category name -> English category name.
select
    trim(cast(product_category_name as varchar))          as category_name_pt,
    trim(cast(product_category_name_english as varchar))  as category_name_en
from {{ source('raw', 'category_translation') }}
