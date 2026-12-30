-- Calendar spine covering every order purchase date in the raw data.
with bounds as (
    select
        min(purchase_date) as min_date,
        max(purchase_date) as max_date
    from {{ ref('stg_orders') }}
),
date_spine as (
    select cast(gs as date) as date_day
    from bounds,
         generate_series(
             cast(bounds.min_date as timestamp),
             cast(bounds.max_date as timestamp),
             interval 1 day
         ) as t(gs)
)
select
    date_day,
    cast(extract(year from date_day) as integer)      as calendar_year,
    cast(extract(quarter from date_day) as integer)   as calendar_quarter,
    cast(extract(month from date_day) as integer)     as calendar_month,
    cast(extract(day from date_day) as integer)       as day_of_month,
    cast(extract(isodow from date_day) as integer)    as iso_day_of_week,
    cast(extract(week from date_day) as integer)      as iso_week,
    (extract(isodow from date_day) >= 6)              as is_weekend
from date_spine
