select
    event_id,
    user_id,
    event_date
from {{ ref('raw_events') }}
