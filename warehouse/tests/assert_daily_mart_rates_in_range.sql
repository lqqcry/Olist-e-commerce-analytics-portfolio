-- Guard against impossible rates or negative operational metrics.
select *
from {{ ref('mart_daily_operations') }}
where late_rate_pct not between 0 and 100
   or low_review_rate_pct not between 0 and 100
   or avg_review_score not between 1 and 5
   or gmv_brl < 0
   or freight_brl < 0
   or late_orders_n < 0
   or delivered_orders_n <= 0
