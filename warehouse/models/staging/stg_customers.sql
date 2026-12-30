-- Staging: order-level buyer profile. customer_unique_id is the real person key.
select
    cast(customer_id as varchar)                         as customer_id,
    cast(customer_unique_id as varchar)                  as customer_unique_id,
    cast(customer_zip_code_prefix as varchar)            as customer_zip_code_prefix,
    trim(cast(customer_city as varchar))                 as customer_city,
    upper(trim(cast(customer_state as varchar)))          as customer_state
from {{ source('raw', 'customers') }}
