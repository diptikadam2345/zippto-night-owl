-- Stage 2: Analytical views built on cleaned tables in zippto.duckdb

CREATE OR REPLACE VIEW v_post_launch_orders AS
WITH store_night_counts AS (
    SELECT
        store_id,
        night_date,
        night_orders,
        night_store_cost
    FROM store_nights_calendar
)
SELECT
    o.order_id,
    o.customer_id,
    o.store_id,
    o.rider_id,
    o.city,
    o.created_at_ist,
    o.order_date,
    o.order_hour,
    o.hour_band,
    o.is_night,
    o.week_num,
    o.source_system,
    o.gmv,
    o.discount,
    o.delivery_fee,
    o.promo_code,
    o.promised_minutes,
    o.delivered_minutes,
    o.is_on_time,
    o.is_refunded,
    o.refund_gmv,
    o.net_gmv,
    o.night_enabled,
    o.experiment_group,
    o.rider_cost,
    o.packaging_cost,
    -- Primary net revenue uses net_gmv (GMV minus refunds) per cost_sheet.json 22% goods margin
    0.22 * (o.net_gmv - o.discount) + o.delivery_fee AS net_revenue,
    0.22 * (o.gmv - o.discount) + o.delivery_fee AS net_revenue_gross_basis,
    (0.22 * (o.net_gmv - o.discount) + o.delivery_fee) - o.rider_cost - o.packaging_cost AS variable_margin,
    CASE
        WHEN o.is_night THEN COALESCE(snc.night_store_cost / NULLIF(snc.night_orders, 0), 0.0)
        ELSE 0.0
    END AS alloc_night_store_cost
FROM orders_clean AS o
LEFT JOIN store_night_counts AS snc
    ON o.is_night
    AND o.store_id = snc.store_id
    AND o.order_date = snc.night_date
WHERE o.since_launch = TRUE;


CREATE OR REPLACE VIEW v_night_store_nights AS
SELECT
    snc.store_id,
    snc.city,
    snc.night_date,
    snc.week_num,
    snc.night_orders,
    snc.night_store_cost,
    COALESCE(SUM(o.gmv), 0.0) AS gmv,
    COALESCE(SUM(o.refund_gmv), 0.0) AS refund_gmv,
    COALESCE(SUM(o.net_gmv), 0.0) AS net_gmv,
    COALESCE(SUM(o.net_revenue), 0.0) AS net_revenue,
    COALESCE(SUM(o.variable_margin), 0.0) AS variable_margin,
    COALESCE(SUM(o.variable_margin), 0.0) - snc.night_store_cost AS contribution_margin
FROM store_nights_calendar AS snc
LEFT JOIN v_post_launch_orders AS o
    ON o.is_night
    AND o.store_id = snc.store_id
    AND o.order_date = snc.night_date
GROUP BY
    snc.store_id,
    snc.city,
    snc.night_date,
    snc.week_num,
    snc.night_orders,
    snc.night_store_cost;
