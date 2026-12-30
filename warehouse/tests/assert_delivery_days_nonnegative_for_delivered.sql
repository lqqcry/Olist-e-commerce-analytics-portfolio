-- For orders with a valid delivered timestamp, actual delivery cannot precede purchase.
select order_id, purchased_at, delivered_to_customer_at, delivery_days_actual
from {{ ref('int_orders_delivery_metrics') }}
where order_status = 'delivered'
  and delivered_to_customer_at is not null
  and delivery_days_actual < 0
