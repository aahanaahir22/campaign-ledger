WITH filtered AS (
    SELECT * FROM facts
    WHERE day >= :start AND day < :end
      AND (:campaign = '' OR campaign = :campaign)
      AND (:channel = '' OR channel = :channel)
      AND (:device = '' OR device = :device)
      AND (:geography = '' OR geography = :geography)
      AND (model = '' OR model = :model)
), aggregates AS (
    SELECT CASE :grouping
               WHEN 'campaign' THEN campaign
               WHEN 'channel' THEN channel
               WHEN 'device' THEN device
               WHEN 'geography' THEN geography
               WHEN 'day' THEN day
               ELSE 'All campaigns'
           END AS name,
           sum(impressions) AS impressions, sum(clicks) AS clicks,
           sum(orders) AS orders, sum(acquisitions) AS acquisitions,
           sum(revenue_cents) AS revenue_cents, sum(spend_cents) AS spend_cents,
           max(spend_missing) AS spend_missing,
           sum(CASE WHEN campaign <> 'Unattributed' THEN revenue_cents ELSE 0 END) AS paid_revenue_cents,
           sum(CASE WHEN campaign = 'Unattributed' THEN orders ELSE 0 END) AS unattributed_orders
    FROM filtered GROUP BY 1
)
SELECT name, impressions, clicks, orders, acquisitions, revenue_cents / 100.0 AS revenue,
       spend_cents / 100.0 AS spend, spend_missing, 1.0 * clicks / nullif(impressions, 0) AS ctr,
       spend_cents / (100.0 * nullif(clicks, 0)) AS cpc,
       10.0 * spend_cents / nullif(impressions, 0) AS cpm,
       spend_cents / (100.0 * nullif(orders - unattributed_orders, 0)) AS cpa,
       spend_cents / (100.0 * nullif(acquisitions, 0)) AS cac,
       paid_revenue_cents / nullif(1.0 * spend_cents, 0) AS roas,
       (orders - unattributed_orders) / nullif(1.0 * clicks, 0) AS purchase_rate
FROM aggregates ORDER BY name
