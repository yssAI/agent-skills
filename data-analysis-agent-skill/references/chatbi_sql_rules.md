# ChatBI SQL Rules

## Safety

- Use read-only SQL only.
- Allowed leading statements: `SELECT`, `WITH`, `SHOW`, `DESCRIBE`, `DESC`.
- Never run mutating/admin SQL (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `TRUNCATE`, `ALTER`, `CREATE`, `GRANT`, `REVOKE`, `REPLACE`, `MERGE`, `CALL`, `EXEC`, `EXECUTE`).
- Prefer explicit columns over `SELECT *` for production analyses.

## Query design

1. Confirm table grain before aggregation.
2. Always define metric formula in SQL (`SUM`, `COUNT DISTINCT`, ratio logic).
3. Ensure time filters and timezone assumptions are explicit.
4. Add deterministic ordering in trend/ranking queries.
5. Use `LIMIT` for exploratory queries.

## Common ChatBI patterns

### Trends

```sql
SELECT date_col, SUM(metric_col) AS metric
FROM fact_table
WHERE date_col BETWEEN '2026-01-01' AND '2026-03-31'
GROUP BY date_col
ORDER BY date_col;
```

### Rankings

```sql
SELECT dimension_col, SUM(metric_col) AS metric
FROM fact_table
GROUP BY dimension_col
ORDER BY metric DESC
LIMIT 20;
```

### Funnels

```sql
SELECT step_name, COUNT(DISTINCT user_id) AS users
FROM funnel_events
GROUP BY step_name
ORDER BY MIN(step_order);
```

### Retention

```sql
WITH cohort AS (
  SELECT user_id, DATE(MIN(event_time)) AS cohort_date
  FROM events
  GROUP BY user_id
), active AS (
  SELECT e.user_id,
         DATE(e.event_time) AS activity_date,
         c.cohort_date,
         DATEDIFF(DATE(e.event_time), c.cohort_date) AS day_n
  FROM events e
  JOIN cohort c ON e.user_id = c.user_id
)
SELECT cohort_date, day_n, COUNT(DISTINCT user_id) AS retained_users
FROM active
GROUP BY cohort_date, day_n
ORDER BY cohort_date, day_n;
```
