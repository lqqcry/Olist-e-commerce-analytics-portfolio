-- The boolean late flag must be the sign of delivery_days_vs_estimate.
select order_id, is_late_delivery, delivery_days_vs_estimate, is_valid_delivery_timing
from {{ ref('int_orders_delivery_metrics') }}
where is_valid_delivery_timing
  and is_late_delivery <> (delivery_days_vs_estimate > 0)
