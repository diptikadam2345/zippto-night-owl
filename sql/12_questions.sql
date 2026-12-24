-- Stage 2: Standalone SQL queries for the 12 business questions

-- Q1: Total delivered orders after cleaning (all 16 weeks)
SELECT
    COUNT(*) AS delivered_orders
FROM orders_clean;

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

-- Q3: Share of orders since launch that are night orders (%)
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_post_launch_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_share_pct
FROM v_post_launch_orders;

-- Q4: Average order value (GMV) of night and day orders since launch
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS segment,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(net_gmv), 2) AS aov_net_gmv
FROM v_post_launch_orders
GROUP BY is_night
ORDER BY is_night DESC;

-- Q5: On-time % (delivered_minutes <= promised_minutes) for night and day since launch
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS segment,
    COUNT(*) AS orders,
    SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM v_post_launch_orders
GROUP BY is_night
ORDER BY is_night DESC;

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

-- Q10: Duplicate order rows removed from raw dataset/orders.csv
SELECT
    COUNT(*) AS raw_rows,
    COUNT(DISTINCT order_id) AS unique_order_ids,
    COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_order_rows_removed,
    SUM(CASE WHEN status <> 'REFUNDED' THEN 1 ELSE 0 END) - COUNT(DISTINCT CASE WHEN status <> 'REFUNDED' THEN order_id END) AS non_refund_order_dups,
    SUM(CASE WHEN status = 'REFUNDED' THEN 1 ELSE 0 END) - COUNT(DISTINCT CASE WHEN status = 'REFUNDED' THEN order_id END) AS refund_row_dups
FROM read_csv_auto('dataset/orders.csv');

-- Q11: Raw rows with timestamps stamped in UTC
SELECT
    COUNT(*) AS raw_utc_rows
FROM read_csv_auto('dataset/orders.csv')
WHERE source_system = 'legacy_pos';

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
