select
    order_id,
    user_id,
    ordered_at,
    plan,
    amount,
    status
from {{ ref('raw_orders') }}
