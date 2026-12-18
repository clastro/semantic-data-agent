-- Model scores re-enter the warehouse here, so the semantic layer can serve them like any other metric.
-- Built after ml/train_conversion_model.py has written the source table.
select
    user_id,
    signed_up_at,
    conversion_score
from {{ source('ml', 'ml_conversion_scores') }}
