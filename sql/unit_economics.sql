-- Stage 2: M2 Unit Economics Waterfall Views / Queries (Post-Launch, W9-W16)

-- U1: Segment waterfall (Night vs Day)
WITH seg AS (
    SELECT
        is_night,
        COUNT(*) AS orders,
        SUM(gmv) AS gmv,
        SUM(refund_gmv) AS refund_gmv,
        SUM(net_gmv) AS net_gmv,
        SUM(discount) AS discount,
        SUM(delivery_fee) AS delivery_fee,
        SUM(net_revenue) AS net_revenue,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost,
        SUM(variable_margin) AS variable_margin
    FROM v_post_launch_orders
    GROUP BY is_night
),
store_fixed AS (
    SELECT TRUE AS is_night, SUM(night_store_cost) AS night_store_cost
    FROM store_nights_calendar
)
SELECT
    CASE WHEN s.is_night THEN 'Night (00-04)' ELSE 'Day (04-23)' END AS segment,
    s.orders,
    ROUND(s.gmv / s.orders, 2) AS gmv_per_order,
    ROUND(s.refund_gmv / s.orders, 2) AS refund_per_order,
    ROUND(s.net_gmv / s.orders, 2) AS net_gmv_per_order,
    ROUND(s.discount / s.orders, 2) AS discount_per_order,
    ROUND(0.22 * (s.net_gmv - s.discount) / s.orders, 2) AS goods_margin_per_order,
    ROUND(s.delivery_fee / s.orders, 2) AS delivery_fee_per_order,
    ROUND(s.net_revenue / s.orders, 2) AS net_revenue_per_order,
    ROUND(-s.rider_cost / s.orders, 2) AS rider_cost_per_order,
    ROUND(-s.packaging_cost / s.orders, 2) AS packaging_cost_per_order,
    ROUND(s.variable_margin / s.orders, 2) AS variable_margin_per_order,
    ROUND(-COALESCE(sf.night_store_cost, 0.0) / s.orders, 2) AS night_store_cost_per_order,
    ROUND((s.variable_margin - COALESCE(sf.night_store_cost, 0.0)) / s.orders, 2) AS contribution_margin_per_order,
    ROUND(s.variable_margin - COALESCE(sf.night_store_cost, 0.0), 2) AS total_contribution_inr
FROM seg AS s
LEFT JOIN store_fixed AS sf
    ON s.is_night = sf.is_night
ORDER BY s.is_night DESC;

-- U2: Night waterfall by hour band (00-01, 01-02, 02-03, 03-04)
-- Shows both pro-rata store-night order allocation and equal hourly fixed cost (575 INR / store-hour)
WITH total_sn AS (
    SELECT COUNT(*) AS store_nights, SUM(night_store_cost) AS total_cost
    FROM store_nights_calendar
)
SELECT
    o.hour_band,
    COUNT(*) AS orders,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS share_of_night_orders_pct,
    ROUND(AVG(o.gmv), 2) AS gmv_per_order,
    ROUND(AVG(o.refund_gmv), 2) AS refund_per_order,
    ROUND(AVG(o.net_gmv), 2) AS net_gmv_per_order,
    ROUND(AVG(o.discount), 2) AS discount_per_order,
    ROUND(AVG(o.delivery_fee), 2) AS delivery_fee_per_order,
    ROUND(AVG(o.net_revenue), 2) AS net_revenue_per_order,
    ROUND(-AVG(o.rider_cost), 2) AS rider_cost_per_order,
    ROUND(-AVG(o.packaging_cost), 2) AS packaging_cost_per_order,
    ROUND(AVG(o.variable_margin), 2) AS variable_margin_per_order,
    ROUND(-AVG(o.alloc_night_store_cost), 2) AS prorata_store_cost_per_order,
    ROUND(AVG(o.variable_margin - o.alloc_night_store_cost), 2) AS cm_prorata_per_order,
    ROUND(-(MAX(tsn.total_cost) / 4.0) / COUNT(*), 2) AS hourly_fixed_store_cost_per_order,
    ROUND(AVG(o.variable_margin) - (MAX(tsn.total_cost) / 4.0) / COUNT(*), 2) AS cm_hourly_fixed_per_order,
    ROUND(SUM(o.variable_margin) - (MAX(tsn.total_cost) / 4.0), 2) AS total_cm_hourly_fixed_inr
FROM v_post_launch_orders AS o
CROSS JOIN total_sn AS tsn
WHERE o.is_night = TRUE
GROUP BY o.hour_band
ORDER BY o.hour_band;

-- U3: Night waterfall by city
WITH city_store AS (
    SELECT city, COUNT(*) AS store_nights, SUM(night_store_cost) AS night_store_cost
    FROM store_nights_calendar
    GROUP BY city
)
SELECT
    o.city,
    COUNT(*) AS orders,
    cs.store_nights,
    ROUND(COUNT(*) * 1.0 / cs.store_nights, 2) AS orders_per_store_night,
    ROUND(AVG(o.gmv), 2) AS gmv_per_order,
    ROUND(AVG(o.refund_gmv), 2) AS refund_per_order,
    ROUND(AVG(o.net_gmv), 2) AS net_gmv_per_order,
    ROUND(AVG(o.discount), 2) AS discount_per_order,
    ROUND(AVG(o.delivery_fee), 2) AS delivery_fee_per_order,
    ROUND(AVG(o.net_revenue), 2) AS net_revenue_per_order,
    ROUND(-AVG(o.rider_cost), 2) AS rider_cost_per_order,
    ROUND(-AVG(o.packaging_cost), 2) AS packaging_cost_per_order,
    ROUND(AVG(o.variable_margin), 2) AS variable_margin_per_order,
    ROUND(-cs.night_store_cost / COUNT(*), 2) AS night_store_cost_per_order,
    ROUND((SUM(o.variable_margin) - cs.night_store_cost) / COUNT(*), 2) AS contribution_margin_per_order,
    ROUND(SUM(o.variable_margin) - cs.night_store_cost, 2) AS total_contribution_inr
FROM v_post_launch_orders AS o
JOIN city_store AS cs
    ON o.city = cs.city
WHERE o.is_night = TRUE
GROUP BY o.city, cs.store_nights, cs.night_store_cost
ORDER BY contribution_margin_per_order DESC;

-- U4: Night waterfall by city x hour band (hourly fixed store cost = 575 INR / store-hour)
WITH city_sn AS (
    SELECT city, COUNT(*) AS store_nights, SUM(night_store_cost) AS total_cost
    FROM store_nights_calendar
    GROUP BY city
)
SELECT
    o.city,
    o.hour_band,
    COUNT(*) AS orders,
    ROUND(AVG(o.variable_margin), 2) AS variable_margin_per_order,
    ROUND(-AVG(o.alloc_night_store_cost), 2) AS prorata_store_cost_per_order,
    ROUND(AVG(o.variable_margin - o.alloc_night_store_cost), 2) AS cm_prorata_per_order,
    ROUND(-(MAX(csn.total_cost) / 4.0) / COUNT(*), 2) AS hourly_fixed_store_cost_per_order,
    ROUND(AVG(o.variable_margin) - (MAX(csn.total_cost) / 4.0) / COUNT(*), 2) AS cm_hourly_fixed_per_order
FROM v_post_launch_orders AS o
JOIN city_sn AS csn
    ON o.city = csn.city
WHERE o.is_night = TRUE
GROUP BY o.city, o.hour_band
ORDER BY o.city, o.hour_band;
