-- Revenue counts paid orders only. Refunded orders stay in the table with net_amount = 0
-- so that order counts and refund rates remain answerable.
select
    order_id,
    user_id,
    ordered_at,
    plan,
    status,
    amount as gross_amount,
    case when status = 'paid' then amount else 0 end as net_amount,
    case when status = 'paid' then user_id end as paying_user_id
from {{ ref('stg_orders') }}
