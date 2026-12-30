-- Fails if (order_id, order_item_id) is ever duplicated.
select order_id, order_item_id, count(*) as duplicate_rows
from {{ ref('stg_order_items') }}
group by order_id, order_item_id
having count(*) > 1
