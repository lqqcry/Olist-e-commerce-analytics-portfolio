-- Grain: one row per real customer (customer_unique_id), not per order-scoped customer_id.
-- Location attributes use the mode because 122 customers have records in multiple cities/states;
-- order-level geography must come from the order's own customer_id, not this attribute.
select
    customer_unique_id                                      as customer_key,
    cast(mode(customer_state) as varchar)                   as primary_state,
    cast(mode(customer_city) as varchar)                    as primary_city,
    cast(count(distinct customer_id) as integer)            as customer_profile_count,
    cast(count(distinct customer_state) as integer)         as distinct_state_count,
    cast(count(distinct customer_city) as integer)          as distinct_city_count
from {{ ref('stg_customers') }}
group by customer_unique_id
