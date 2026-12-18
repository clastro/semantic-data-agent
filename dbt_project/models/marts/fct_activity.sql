select
    event_id,
    user_id,
    event_date
from {{ ref('stg_events') }}
