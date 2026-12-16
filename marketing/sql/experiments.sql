SELECT experiment, variant, count(*) AS assigned, sum(mature) AS eligible,
       sum(purchased) AS outcomes
FROM assignments
GROUP BY experiment, variant
ORDER BY experiment, variant
