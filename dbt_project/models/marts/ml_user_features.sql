-- One row per user for the conversion model.
-- Features use only the first 7 days after signup. The label looks at days 7-30.
-- A user whose 30-day window has not closed yet has no label and is scored, not trained on.
{% set data_end = "date '2025-06-30'" %}

with first_week as (
    select
        u.user_id,
        count(distinct a.event_date) as active_days_first_week
    from {{ ref('dim_users') }} u
    left join {{ ref('fct_activity') }} a
        on a.user_id = u.user_id
        and a.event_date < u.signed_up_at + interval 7 day
    group by 1
),

converted as (
    select distinct o.user_id
    from {{ ref('fct_orders') }} o
    join {{ ref('dim_users') }} u on u.user_id = o.user_id
    where o.status = 'paid'
        and o.ordered_at <= u.signed_up_at + interval 30 day
)

select
    u.user_id,
    u.signed_up_at,
    u.country,
    u.platform,
    f.active_days_first_week,
    u.signed_up_at + interval 30 day <= {{ data_end }} as is_window_closed,
    u.signed_up_at + interval 7 day <= {{ data_end }} as has_full_features,
    case
        when u.signed_up_at + interval 30 day <= {{ data_end }}
            then (c.user_id is not null)::int
    end as converted
from {{ ref('dim_users') }} u
join first_week f on f.user_id = u.user_id
left join converted c on c.user_id = u.user_id
