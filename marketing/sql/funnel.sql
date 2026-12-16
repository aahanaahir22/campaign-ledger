SELECT count(*) AS clicks, coalesce(sum(identified), 0) AS identified,
       coalesce(sum(landed), 0) AS landed, coalesce(sum(checkout), 0) AS checkout,
       coalesce(sum(purchased), 0) AS purchased
FROM journeys
WHERE day >= :start AND day < :end
  AND (:campaign = '' OR campaign = :campaign)
  AND (:channel = '' OR channel = :channel)
  AND (:device = '' OR device = :device)
  AND (:geography = '' OR geography = :geography)
