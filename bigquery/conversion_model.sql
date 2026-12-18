-- The conversion model as BigQuery ML. In a BigQuery deployment these three statements
-- replace ml/train_conversion_model.py; the feature table and the metric on top stay the same.
-- Not run in CI: it needs a BigQuery project. Replace `analytics` with your dataset.

-- 1. Train on users whose 30-day window has closed. The split is by signup date:
--    the latest quarter of labelled signups is held out for evaluation.
CREATE OR REPLACE MODEL `analytics.conversion_model`
OPTIONS (
  model_type = 'LOGISTIC_REG',
  input_label_cols = ['converted'],
  data_split_method = 'CUSTOM',
  data_split_col = 'is_eval'
) AS
SELECT
  country,
  platform,
  active_days_first_week,
  converted,
  PERCENT_RANK() OVER (ORDER BY signed_up_at) >= 0.75 AS is_eval
FROM `analytics.ml_user_features`
WHERE is_window_closed;

-- 2. Evaluate on the held-out signups.
SELECT roc_auc, log_loss
FROM ML.EVALUATE(MODEL `analytics.conversion_model`);

-- 3. Score users whose window is still open. This table is the dbt source `ml.ml_conversion_scores`.
CREATE OR REPLACE TABLE `analytics.ml_conversion_scores` AS
SELECT
  user_id,
  signed_up_at,
  (SELECT prob FROM UNNEST(predicted_converted_probs) WHERE label = 1) AS conversion_score
FROM ML.PREDICT(
  MODEL `analytics.conversion_model`,
  (
    SELECT user_id, signed_up_at, country, platform, active_days_first_week
    FROM `analytics.ml_user_features`
    WHERE NOT is_window_closed AND has_full_features
  )
);
