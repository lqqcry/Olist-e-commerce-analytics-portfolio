-- Staging: one row per seller.
select
    cast(seller_id as varchar)                           as seller_id,
    cast(seller_zip_code_prefix as varchar)              as seller_zip_code_prefix,
    trim(cast(seller_city as varchar))                   as seller_city,
    upper(trim(cast(seller_state as varchar)))            as seller_state
from {{ source('raw', 'sellers') }}
