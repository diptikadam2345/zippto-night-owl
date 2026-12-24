# M3: Answers to the 12 Business Questions

All queries executed directly in DuckDB (`data_cleaned/zippto.duckdb`) against `sql/00_schema_and_views.sql` and `sql/12_questions.sql`, and independently verified in `pandas` via [02_unit_economics_and_12q.py](file:///D:/Zippto%20Night%20Owl/scripts/02_unit_economics_and_12q.py).

## Accounting Basis Note (Refunds and Night Store Cost)
- **Net revenue formula**: `0.22 * (net_gmv - discount) + delivery_fee`, where `net_gmv = gmv + refund_gmv` (realized goods value after refunds). On gross-GMV basis (`0.22 * (gmv - discount) + delivery_fee`, ignoring refunds), night CM is `-₹21.52` and day CM is `+₹97.17`; under full 100% refund write-off, night CM is `-₹34.44` and day CM is `+₹86.76`. Hyderabad remains the worst city and night remains negative under all three conventions.
- **Night store cost**: `896` store-nights (`16` night-enabled stores × `56` post-launch nights from `2026-09-28` to `2026-11-22`) × `₹2,300` = `₹2,060,800` total (`store_nights_calendar`, including zero-order checks).
- **Q10 duplicate breakdown**: `3,702` total duplicate `order_id` rows removed (`3,579` non-refund order duplicates + `123` `-R` refund duplicates; `1,133` exact raw duplicates + `2,569` non-exact duplicates).

## Summary Answer Table

| # | Question | Verified Answer |
|---|---|---|
| Q1 | Delivered orders (all 16 weeks) | **316,981** |
| Q2 | Net GMV by city since launch (ranked) | 1. Bengaluru ₹32,123,771.74; 2. Mumbai ₹29,164,027.49; 3. Gurugram ₹17,017,372.66; 4. Hyderabad ₹16,815,852.52 |
| Q3 | Night share of post-launch orders | **16.89%** (`29,343` / `173,726`) |
| Q4 | AOV (GMV) since launch | Night: **₹475.08**; Day: **₹575.30** |
| Q5 | On-time % since launch | Night: **80.31%**; Day: **66.58%** |
| Q6 | Contribution margin / order since launch | Night: **-₹24.36** (var. margin +₹45.87); Day: **+₹94.88** |
| Q7 | Most negative night CM city | **Hyderabad** (**-₹54.67**/order; Gurugram -₹53.49) |
| Q8 | Night repeat rate (2+ night orders) | **85.72%** (`7,687` / `8,968`) |
| Q9 | Refund rate (refunded GMV / GMV) | Night: **2.72%**; Day: **1.81%** |
| Q10 | Duplicate order rows removed | **3,702** (`3,579` order + `123` refund duplicates) |
| Q11 | Raw rows stamped in UTC | **102,224** (`source_system = 'legacy_pos'`) |
| Q12 | Night orders per assigned user & lift | Free delivery: **0.7467**; Control: **0.6501**; Lift: **+14.85%** |

---

## Detailed Query Results and SQL

### 1. Delivered orders after cleaning (all 16 weeks)

| delivered_orders |
| --- |
| 316981 |

```sql
-- Q1: Total delivered orders after cleaning (all 16 weeks)
SELECT
    COUNT(*) AS delivered_orders
FROM orders_clean;
```

### 2. Net GMV (GMV minus refunds) by city since launch, ranked

| city | delivered_orders | gross_gmv | refund_gmv | net_gmv | city_rank |
| --- | --- | --- | --- | --- | --- |
| Bengaluru | 58749 | 32,768,928.70 | -645,156.96 | 32,123,771.74 | 1 |
| Mumbai | 53326 | 29,750,190.00 | -586,162.51 | 29,164,027.49 | 2 |
| Gurugram | 31009 | 17,351,666.92 | -334,294.26 | 17,017,372.66 | 3 |
| Hyderabad | 30642 | 17,133,019.82 | -317,167.30 | 16,815,852.52 | 4 |

```sql
-- Q2: Net GMV (GMV minus refunds) by city since launch, ranked
SELECT
    city,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_gmv), 2) AS refund_gmv,
    ROUND(SUM(net_gmv), 2) AS net_gmv,
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank
FROM v_post_launch_orders
GROUP BY city
ORDER BY net_gmv DESC;
```

### 3. Share of orders since launch that are night orders (%)

| night_orders | total_post_launch_orders | night_share_pct |
| --- | --- | --- |
| 29,343.00 | 173,726.00 | 16.89 |

```sql
-- Q3: Share of orders since launch that are night orders (%)
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_post_launch_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_share_pct
FROM v_post_launch_orders;
```

### 4. Average order value (GMV) of night and day orders since launch

| segment | orders | aov_gmv | aov_net_gmv |
| --- | --- | --- | --- |
| Night | 29343 | 475.08 | 462.16 |
| Day | 144383 | 575.30 | 564.89 |

```sql
-- Q4: Average order value (GMV) of night and day orders since launch
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS segment,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(net_gmv), 2) AS aov_net_gmv
FROM v_post_launch_orders
GROUP BY is_night
ORDER BY is_night DESC;
```

### 5. On-time % for night and day orders since launch

| segment | orders | on_time_orders | on_time_pct |
| --- | --- | --- | --- |
| Night | 29343 | 23,566.00 | 80.31 |
| Day | 144383 | 96,136.00 | 66.58 |

```sql
-- Q5: On-time % (delivered_minutes <= promised_minutes) for night and day since launch
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS segment,
    COUNT(*) AS orders,
    SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM v_post_launch_orders
GROUP BY is_night
ORDER BY is_night DESC;
```

### 6. Contribution margin per order for night and day since launch

| segment | orders | net_revenue_per_order | rider_cost_per_order | packaging_cost_per_order | variable_margin_per_order | night_store_cost_per_order | contribution_margin_per_order |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Night | 29343 | 110.87 | 58.00 | 7 | 45.87 | 70.23 | -24.36 |
| Day | 144383 | 136.69 | 34.81 | 7 | 94.88 | 0 | 94.88 |

```sql
-- Q6: Contribution margin per order for night and day since launch
-- Night store cost comes from store_nights_calendar (all 896 store-nights, incl. zero-order nights)
WITH seg_totals AS (
    SELECT
        is_night,
        COUNT(*) AS orders,
        SUM(net_revenue) AS total_net_revenue,
        SUM(rider_cost) AS total_rider_cost,
        SUM(packaging_cost) AS total_packaging_cost,
        SUM(variable_margin) AS total_variable_margin
    FROM v_post_launch_orders
    GROUP BY is_night
),
store_fixed AS (
    SELECT
        TRUE AS is_night,
        SUM(night_store_cost) AS total_night_store_cost
    FROM store_nights_calendar
)
SELECT
    CASE WHEN s.is_night THEN 'Night' ELSE 'Day' END AS segment,
    s.orders,
    ROUND(s.total_net_revenue / s.orders, 2) AS net_revenue_per_order,
    ROUND(s.total_rider_cost / s.orders, 2) AS rider_cost_per_order,
    ROUND(s.total_packaging_cost / s.orders, 2) AS packaging_cost_per_order,
    ROUND(s.total_variable_margin / s.orders, 2) AS variable_margin_per_order,
    ROUND(COALESCE(sf.total_night_store_cost, 0.0) / s.orders, 2) AS night_store_cost_per_order,
    ROUND((s.total_variable_margin - COALESCE(sf.total_night_store_cost, 0.0)) / s.orders, 2) AS contribution_margin_per_order
FROM seg_totals AS s
LEFT JOIN store_fixed AS sf
    ON s.is_night = sf.is_night
ORDER BY s.is_night DESC;
```

### 7. City with the most negative contribution margin per night order

| city | night_orders | store_nights | variable_margin_per_order | night_store_cost_per_order | contribution_margin_per_order |
| --- | --- | --- | --- | --- | --- |
| Hyderabad | 5061 | 224 | 47.12 | 101.80 | -54.67 |
| Gurugram | 5239 | 224 | 44.85 | 98.34 | -53.49 |
| Mumbai | 8973 | 224 | 45.08 | 57.42 | -12.34 |
| Bengaluru | 10070 | 224 | 46.47 | 51.16 | -4.69 |

```sql
-- Q7: City with the most negative contribution margin per night order
WITH city_orders AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM(net_revenue) AS total_net_revenue,
        SUM(rider_cost) AS total_rider_cost,
        SUM(packaging_cost) AS total_packaging_cost,
        SUM(variable_margin) AS total_variable_margin
    FROM v_post_launch_orders
    WHERE is_night = TRUE
    GROUP BY city
),
city_store_cost AS (
    SELECT
        city,
        COUNT(*) AS store_nights,
        SUM(night_store_cost) AS total_night_store_cost
    FROM store_nights_calendar
    GROUP BY city
)
SELECT
    co.city,
    co.night_orders,
    csc.store_nights,
    ROUND(co.total_variable_margin / co.night_orders, 2) AS variable_margin_per_order,
    ROUND(csc.total_night_store_cost / co.night_orders, 2) AS night_store_cost_per_order,
    ROUND((co.total_variable_margin - csc.total_night_store_cost) / co.night_orders, 2) AS contribution_margin_per_order
FROM city_orders AS co
JOIN city_store_cost AS csc
    ON co.city = csc.city
ORDER BY contribution_margin_per_order ASC;
```

### 8. Night repeat rate since launch

| night_customers | repeat_night_customers | night_repeat_rate_pct |
| --- | --- | --- |
| 8,968.00 | 7,687.00 | 85.72 |

```sql
-- Q8: Night repeat rate (% of customers with >=1 night order who placed 2+ night orders since launch)
WITH cust_night AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM v_post_launch_orders
    WHERE is_night = TRUE
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_night_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_repeat_rate_pct
FROM cust_night;
```

### 9. Refund rate (refunded GMV as % of GMV) for night and day since launch

| segment | orders | refunded_orders | gross_gmv | refunded_gmv_abs | refund_rate_gmv_pct | refund_rate_order_pct |
| --- | --- | --- | --- | --- | --- | --- |
| Night | 29343 | 1,357.00 | 13,940,154.26 | 378,998.28 | 2.7188 | 4.6246 |
| Day | 144383 | 4,320.00 | 83,063,651.18 | 1,503,782.75 | 1.8104 | 2.992 |

```sql
-- Q9: Refund rate (refunded GMV as % of GMV) for night and day orders since launch
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS segment,
    COUNT(*) AS orders,
    SUM(CASE WHEN is_refunded THEN 1 ELSE 0 END) AS refunded_orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(ABS(SUM(refund_gmv)), 2) AS refunded_gmv_abs,
    ROUND(100.0 * ABS(SUM(refund_gmv)) / SUM(gmv), 4) AS refund_rate_gmv_pct,
    ROUND(100.0 * AVG(CASE WHEN is_refunded THEN 1.0 ELSE 0.0 END), 4) AS refund_rate_order_pct
FROM v_post_launch_orders
GROUP BY is_night
ORDER BY is_night DESC;
```

### 10. Duplicate order rows removed

| raw_rows | unique_order_ids | duplicate_order_rows_removed | non_refund_order_dups | refund_row_dups |
| --- | --- | --- | --- | --- |
| 340,249.00 | 336,547.00 | 3,702.00 | 3,579.00 | 123.00 |

```sql
-- Q10: Duplicate order rows removed from raw dataset/orders.csv
SELECT
    COUNT(*) AS raw_rows,
    COUNT(DISTINCT order_id) AS unique_order_ids,
    COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_order_rows_removed,
    SUM(CASE WHEN status <> 'REFUNDED' THEN 1 ELSE 0 END) - COUNT(DISTINCT CASE WHEN status <> 'REFUNDED' THEN order_id END) AS non_refund_order_dups,
    SUM(CASE WHEN status = 'REFUNDED' THEN 1 ELSE 0 END) - COUNT(DISTINCT CASE WHEN status = 'REFUNDED' THEN order_id END) AS refund_row_dups
FROM read_csv_auto('dataset/orders.csv');
```

### 11. Raw rows stamped in UTC

| raw_utc_rows |
| --- |
| 102224 |

```sql
-- Q11: Raw rows with timestamps stamped in UTC
SELECT
    COUNT(*) AS raw_utc_rows
FROM read_csv_auto('dataset/orders.csv')
WHERE source_system = 'legacy_pos';
```

### 12. Experiment night orders per assigned user and % lift

| experiment_group | assigned_users | total_night_orders | night_orders_per_user | lift_vs_control_pct |
| --- | --- | --- | --- | --- |
| free_delivery | 21098 | 15,754.00 | 0.7467 | 14.85 |
| control | 20902 | 13,589.00 | 0.6501 | 0 |

```sql
-- Q12: Experiment night orders per assigned user (all 42,000 users) and % lift
WITH user_night_orders AS (
    SELECT
        c.customer_id,
        c.experiment_group,
        COUNT(o.order_id) AS night_orders
    FROM customers_clean AS c
    LEFT JOIN v_post_launch_orders AS o
        ON c.customer_id = o.customer_id
        AND o.is_night = TRUE
    GROUP BY c.customer_id, c.experiment_group
),
grp_summary AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        AVG(night_orders) AS night_orders_per_user
    FROM user_night_orders
    GROUP BY experiment_group
)
SELECT
    experiment_group,
    assigned_users,
    total_night_orders,
    ROUND(night_orders_per_user, 6) AS night_orders_per_user,
    ROUND(
        100.0 * (
            night_orders_per_user
            - MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_user END) OVER ()
        ) / MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_user END) OVER (),
        2
    ) AS lift_vs_control_pct
FROM grp_summary
ORDER BY experiment_group DESC;
```

---

## M2: Unit Economics Waterfall Summary

### Night vs Day (Post-Launch)

| segment | orders | gmv_per_order | refund_per_order | net_gmv_per_order | discount_per_order | goods_margin_per_order | delivery_fee_per_order | net_revenue_per_order | rider_cost_per_order | packaging_cost_per_order | variable_margin_per_order | night_store_cost_per_order | contribution_margin_per_order | total_contribution_inr |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Night (00-04) | 29343 | 475.08 | -12.92 | 462.16 | 10.84 | 99.29 | 11.58 | 110.87 | -58.00 | -7 | 45.87 | -70.23 | -24.36 | -714,893.05 |
| Day (04-23) | 144383 | 575.30 | -10.42 | 564.89 | 11.73 | 121.69 | 15.00 | 136.69 | -34.81 | -7 | 94.88 | -0 | 94.88 | 13,699,481.55 |

### Night by Hour Band (Pro-Rata Store-Night vs Hourly Fixed ₹575/Store-Hour)

| hour_band | orders | share_of_night_orders_pct | gmv_per_order | refund_per_order | net_gmv_per_order | discount_per_order | delivery_fee_per_order | net_revenue_per_order | rider_cost_per_order | packaging_cost_per_order | variable_margin_per_order | prorata_store_cost_per_order | cm_prorata_per_order | hourly_fixed_store_cost_per_order | cm_hourly_fixed_per_order | total_cm_hourly_fixed_inr |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 00-01 | 12281 | 41.85 | 475.64 | -13.32 | 462.33 | 10.69 | 11.56 | 110.92 | -58.00 | -7 | 45.92 | -70.09 | -24.17 | -41.95 | 3.97 | 48,782.64 |
| 01-02 | 8796 | 29.98 | 473.46 | -11.68 | 461.78 | 10.93 | 11.44 | 110.63 | -58.00 | -7 | 45.63 | -70.04 | -24.41 | -58.57 | -12.95 | -113,873.40 |
| 02-03 | 5303 | 18.07 | 475.11 | -12.57 | 462.55 | 11.02 | 11.83 | 111.17 | -58.00 | -7 | 46.17 | -70.49 | -24.32 | -97.15 | -50.99 | -270,373.80 |
| 03-04 | 2963 | 10.10 | 477.45 | -15.55 | 461.90 | 10.86 | 11.59 | 110.82 | -58.00 | -7 | 45.82 | -70.92 | -25.10 | -173.88 | -128.06 | -379,428.49 |

### Night by City

| city | orders | store_nights | orders_per_store_night | gmv_per_order | refund_per_order | net_gmv_per_order | discount_per_order | delivery_fee_per_order | net_revenue_per_order | rider_cost_per_order | packaging_cost_per_order | variable_margin_per_order | night_store_cost_per_order | contribution_margin_per_order | total_contribution_inr |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Bengaluru | 10070 | 224 | 44.96 | 477.32 | -13.29 | 464.03 | 10.74 | 11.75 | 111.47 | -58.00 | -7 | 46.47 | -51.16 | -4.69 | -47,252.86 |
| Mumbai | 8973 | 224 | 40.06 | 472.94 | -13.32 | 459.62 | 10.77 | 11.33 | 110.08 | -58.00 | -7 | 45.08 | -57.42 | -12.34 | -110,717.87 |
| Gurugram | 5239 | 224 | 23.39 | 471.39 | -12.88 | 458.51 | 10.92 | 11.38 | 109.85 | -58.00 | -7 | 44.85 | -98.34 | -53.49 | -280,221.90 |
| Hyderabad | 5061 | 224 | 22.59 | 478.21 | -11.50 | 466.71 | 11.08 | 11.89 | 112.12 | -58.00 | -7 | 47.12 | -101.80 | -54.67 | -276,700.42 |
