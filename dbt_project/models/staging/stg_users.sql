select
    user_id,
    signed_up_at,
    country,
    platform
from {{ ref('raw_users') }}
