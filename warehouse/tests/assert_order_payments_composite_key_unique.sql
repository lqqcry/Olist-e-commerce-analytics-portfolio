-- Fails if (order_id, payment_sequential) is ever duplicated.
select order_id, payment_sequential, count(*) as duplicate_rows
from {{ ref('stg_order_payments') }}
group by order_id, payment_sequential
having count(*) > 1
