from pathlib import Path
import re
import duckdb
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data_cleaned"

PALETTE = {
    "slate": "#334155",
    "muted": "#64748B",
    "teal": "#0F766E",
    "blue": "#1D4ED8",
    "red": "#B91C1C",
    "amber": "#B45309",
    "light_teal": "rgba(15, 118, 110, 0.16)",
    "light_teal_wide": "rgba(15, 118, 110, 0.08)",
    "grid": "#E2E8F0",
}

ALL_CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
ALL_HOUR_BANDS = ["00-01", "01-02", "02-03", "03-04", "Day (04-23)"]
NIGHT_BANDS = ["00-01", "01-02", "02-03", "03-04"]
ALL_GROUPS = ["free_delivery", "control"]


@st.cache_data
def load_data() -> dict[str, pd.DataFrame]:
    """Load cleaned parquet tables from data_cleaned/."""
    orders = pd.read_parquet(DATA_DIR / "orders_clean.parquet")
    orders["net_revenue"] = 0.22 * (orders["net_gmv"] - orders["discount"]) + orders["delivery_fee"]
    orders["variable_margin"] = orders["net_revenue"] - orders["rider_cost"] - orders["packaging_cost"]

    return {
        "orders": orders,
        "customers": pd.read_parquet(DATA_DIR / "customers_clean.parquet"),
        "calendar": pd.read_parquet(DATA_DIR / "store_nights_calendar.parquet"),
        "stores": pd.read_parquet(DATA_DIR / "stores_clean.parquet"),
        "exp_balance": pd.read_parquet(DATA_DIR / "exp_balance.parquet"),
        "exp_effects": pd.read_parquet(DATA_DIR / "exp_effects.parquet"),
        "exp_novelty": pd.read_parquet(DATA_DIR / "exp_weekly_novelty.parquet"),
        "halo_exp": pd.read_parquet(DATA_DIR / "bonus_halo_experimental.parquet"),
        "halo_obs": pd.read_parquet(DATA_DIR / "bonus_halo_observational.parquet"),
        "fc_hist": pd.read_parquet(DATA_DIR / "bonus_night_history.parquet"),
        "fc_pred": pd.read_parquet(DATA_DIR / "bonus_night_forecast.parquet"),
    }


def get_duckdb_conn(data: dict[str, pd.DataFrame]) -> duckdb.DuckDBPyConnection:
    """Create an in-memory DuckDB session registered with cleaned tables."""
    con = duckdb.connect(database=":memory:")
    con.register("orders_clean", data["orders"])
    con.register("customers_clean", data["customers"])
    con.register("store_nights_calendar", data["calendar"])
    con.register("stores_clean", data["stores"])
    con.execute(
        """
        CREATE OR REPLACE VIEW v_post_launch_orders AS
        SELECT
            o.*,
            CASE
                WHEN o.is_night THEN COALESCE(s.night_store_cost / NULLIF(s.night_orders, 0), 0.0)
                ELSE 0.0
            END AS alloc_night_store_cost
        FROM orders_clean AS o
        LEFT JOIN store_nights_calendar AS s
            ON o.is_night
            AND o.store_id = s.store_id
            AND o.order_date = s.night_date
        WHERE o.since_launch = TRUE;
        """
    )
    return con


def compute_night_store_cost(
    filtered_orders: pd.DataFrame,
    calendar: pd.DataFrame,
    cities: list[str],
    weeks: list[int],
    hour_bands: list[str],
    groups: list[str],
) -> float:
    """Compute night store fixed cost consistent with active filters."""
    selected_night_bands = [b for b in hour_bands if b in NIGHT_BANDS]
    if not selected_night_bands:
        return 0.0

    cal_sub = calendar[
        calendar["city"].isin(cities) & calendar["week_num"].isin(weeks)
    ].copy()
    if cal_sub.empty:
        return 0.0

    # If filtering to a single experiment group, allocate pro-rata by group order share per store-night
    if set(groups) != set(ALL_GROUPS):
        night_sub = filtered_orders[filtered_orders["is_night"]]
        if night_sub.empty:
            return 0.0
        grp_counts = (
            night_sub.groupby(["store_id", "order_date"], as_index=False)
            .agg(grp_orders=("order_id", "count"))
            .rename(columns={"order_date": "night_date"})
        )
        merged = cal_sub.merge(grp_counts, on=["store_id", "night_date"], how="inner")
        return float((merged["night_store_cost"] * (merged["grp_orders"] / merged["night_orders"])).sum())

    # Scale store-night cost proportionally by number of selected night hour bands (each hour = 1/4 of night)
    hour_fraction = len(selected_night_bands) / 4.0
    return float(cal_sub["night_store_cost"].sum() * hour_fraction)


def fmt_inr(val: float, decimals: int = 2) -> str:
    sign = "-" if val < 0 else ""
    return f"{sign}₹{abs(val):,.{decimals}f}"


def fmt_pval(p: float) -> str:
    if p < 1e-100:
        return "<1e-100"
    if p < 0.001:
        return f"{p:.2e}"
    return f"{p:.4f}"


def style_fig(fig: go.Figure, title: str, height: int = 380, legend_bottom: bool = False) -> go.Figure:
    legend_cfg = (
        dict(orientation="h", yanchor="top", y=-0.26, xanchor="center", x=0.5)
        if legend_bottom
        else dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1.0)
    )
    fig.update_layout(
        title=dict(text=title, font=dict(size=14, color=PALETTE["slate"]), x=0.0),
        template="plotly_white",
        height=height,
        margin=dict(l=24, r=24, t=58, b=72 if legend_bottom else 36),
        font=dict(color=PALETTE["slate"], size=12),
        legend=legend_cfg,
    )
    fig.update_xaxes(gridcolor=PALETTE["grid"], zeroline=False)
    fig.update_yaxes(gridcolor=PALETTE["grid"], zeroline=True, zerolinecolor=PALETTE["grid"])
    return fig


def build_waterfall(df: pd.DataFrame, store_cost_total: float, label: str) -> tuple[go.Figure, str]:
    n = len(df)
    gmv = df["gmv"].mean()
    refund = df["refund_gmv"].mean()
    disc = -df["discount"].mean()
    dfee = df["delivery_fee"].mean()
    net_rev = df["net_revenue"].mean()
    rider = -df["rider_cost"].mean()
    pack = -df["packaging_cost"].mean()
    var_margin = df["variable_margin"].mean()
    store_c = -store_cost_total / n if n > 0 else 0.0
    full_cm = var_margin + store_c

    x = [
        "Net Revenue",
        "Rider Cost",
        "Packaging",
        "Variable Margin",
        "Night Store Cost",
        "Contribution Margin",
    ]
    y = [net_rev, rider, pack, var_margin, store_c, full_cm]
    measures = ["absolute", "relative", "relative", "total", "relative", "total"]
    text = [fmt_inr(v) for v in y]

    fig = go.Figure(
        go.Waterfall(
            x=x,
            y=y,
            measure=measures,
            text=text,
            textposition="outside",
            connector=dict(line=dict(color="#CBD5E1", width=1)),
            increasing=dict(marker=dict(color=PALETTE["teal"])),
            decreasing=dict(marker=dict(color=PALETTE["red"])),
            totals=dict(marker=dict(color=PALETTE["slate"])),
        )
    )
    title = f"{label}: Var. Margin {fmt_inr(var_margin)} → Full CM {fmt_inr(full_cm)}/order"
    subtitle = (
        f"Per-order components ({n:,} orders): Gross AOV {fmt_inr(gmv, 2)}, "
        f"Refunds {fmt_inr(refund, 2)}, Discounts {fmt_inr(disc, 2)}, Delivery Fee {fmt_inr(dfee, 2)}."
    )
    fig = style_fig(fig, title, height=380)
    fig.update_yaxes(title_text="INR per order")
    return fig, subtitle


def route_question_to_sql(query_text: str) -> tuple[str, str, str]:
    """Translate plain-English question into a verified DuckDB query."""
    q = query_text.lower().strip()

    if "store" in q:
        sql = """
SELECT s.store_id, s.city, COUNT(*) AS store_nights,
       SUM(s.night_orders) AS night_orders,
       ROUND(AVG(s.night_orders), 2) AS avg_orders_per_night,
       ROUND(COALESCE(SUM(o.variable_margin), 0.0) - SUM(s.night_store_cost), 2) AS total_cm_inr
FROM store_nights_calendar s
LEFT JOIN (
    SELECT store_id, order_date, SUM(variable_margin) AS variable_margin
    FROM v_post_launch_orders WHERE is_night = TRUE GROUP BY store_id, order_date
) o ON s.store_id = o.store_id AND s.night_date = o.order_date
GROUP BY s.store_id, s.city
ORDER BY total_cm_inr ASC;
""".strip()
        return "Night contribution margin across all 16 night-enabled stores", sql, "All 8 Gurugram and Hyderabad stores lose between -₹55k and -₹81k."

    if "worst" in q or ("city" in q and ("margin" in q or "negative" in q or "loss" in q)):
        sql = """
WITH city_orders AS (
    SELECT city, COUNT(*) AS night_orders,
           ROUND(AVG(variable_margin), 2) AS var_margin_per_order,
           SUM(variable_margin) AS total_var_margin
    FROM v_post_launch_orders WHERE is_night = TRUE GROUP BY city
),
city_store AS (
    SELECT city, SUM(night_store_cost) AS store_cost FROM store_nights_calendar GROUP BY city
)
SELECT co.city, co.night_orders, co.var_margin_per_order,
       ROUND(cs.store_cost / co.night_orders, 2) AS store_cost_per_order,
       ROUND((co.total_var_margin - cs.store_cost) / co.night_orders, 2) AS contribution_margin_per_order
FROM city_orders co JOIN city_store cs ON co.city = cs.city
ORDER BY contribution_margin_per_order ASC;
""".strip()
        return "Night contribution margin per order by city (since launch)", sql, "Hyderabad is most negative at -₹54.67/order."

    if "hour" in q or "band" in q or "03" in q or "3 am" in q:
        sql = """
WITH tot AS (SELECT SUM(night_store_cost) / 4.0 AS hourly_cost FROM store_nights_calendar)
SELECT hour_band, COUNT(*) AS orders,
       ROUND(AVG(gmv), 2) AS aov_gmv,
       ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
       ROUND(AVG(variable_margin), 2) AS var_margin_per_order,
       ROUND(AVG(variable_margin) - MAX(tot.hourly_cost) / COUNT(*), 2) AS cm_hourly_fixed_per_order
FROM v_post_launch_orders CROSS JOIN tot
WHERE is_night = TRUE
GROUP BY hour_band
ORDER BY hour_band;
""".strip()
        return "Night unit economics by hour band (hourly fixed store cost ₹575/store-hour)", sql, "00-01 is +₹3.97/order; 03-04 loses -₹128.06/order."

    if "experiment" in q or "lift" in q or "free" in q or "control" in q:
        sql = """
WITH u AS (
    SELECT c.customer_id, c.experiment_group,
           COUNT(o.order_id) AS night_orders,
           COALESCE(SUM(o.variable_margin), 0.0) AS var_margin
    FROM customers_clean c
    LEFT JOIN v_post_launch_orders o
        ON c.customer_id = o.customer_id AND o.is_night = TRUE
    GROUP BY c.customer_id, c.experiment_group
)
SELECT experiment_group, COUNT(*) AS assigned_users,
       SUM(night_orders) AS night_orders,
       ROUND(AVG(night_orders), 4) AS orders_per_user,
       ROUND(AVG(var_margin), 2) AS var_margin_per_user
FROM u GROUP BY experiment_group ORDER BY experiment_group DESC;
""".strip()
        return "Experiment summary across all 42,000 assigned users", sql, "Free delivery lifted orders/user by +14.85% (0.7467 vs 0.6501) but cut variable margin/user by -₹12.73."

    if "week" in q or "novelty" in q or "trend" in q:
        sql = """
SELECT week_num,
       SUM(CASE WHEN experiment_group = 'free_delivery' THEN 1 ELSE 0 END) AS free_delivery_orders,
       SUM(CASE WHEN experiment_group = 'control' THEN 1 ELSE 0 END) AS control_orders,
       ROUND(100.0 * (
           (SUM(CASE WHEN experiment_group = 'free_delivery' THEN 1.0 ELSE 0.0 END) / 21098.0) /
           (SUM(CASE WHEN experiment_group = 'control' THEN 1.0 ELSE 0.0 END) / 20902.0) - 1.0
       ), 2) AS orders_per_user_lift_pct
FROM v_post_launch_orders
WHERE is_night = TRUE
GROUP BY week_num
ORDER BY week_num;
""".strip()
        return "Weekly night order volume and experiment lift (Weeks 9-16)", sql, "Experiment lift decayed from +36.57% in Week 9 to -0.03% in Week 16."

    if "repeat" in q or "customer" in q:
        sql = """
WITH cn AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM v_post_launch_orders WHERE is_night = TRUE GROUP BY customer_id
)
SELECT COUNT(*) AS night_customers,
       SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
       ROUND(100.0 * AVG(CASE WHEN night_orders >= 2 THEN 1.0 ELSE 0.0 END), 2) AS repeat_rate_pct,
       ROUND(AVG(night_orders), 2) AS avg_orders_per_buyer
FROM cn;
""".strip()
        return "Post-launch night repeat rate", sql, "85.72% of night buyers (7,687 of 8,968) placed 2 or more night orders."

    if "refund" in q or "on-time" in q or "ontime" in q or "aov" in q:
        sql = """
SELECT CASE WHEN is_night THEN 'Night (00-04)' ELSE 'Day (04-23)' END AS segment,
       COUNT(*) AS orders,
       ROUND(AVG(gmv), 2) AS aov_gmv,
       ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
       ROUND(100.0 * ABS(SUM(refund_gmv)) / SUM(gmv), 2) AS refund_rate_gmv_pct
FROM v_post_launch_orders
GROUP BY is_night
ORDER BY is_night DESC;
""".strip()
        return "Night vs Day AOV, on-time %, and refund rate (since launch)", sql, "Night delivers faster (80.31% vs 66.58% on-time) but has lower AOV (₹475 vs ₹575) and higher refunds (2.72% vs 1.81%)."

    if "promo" in q:
        sql = """
SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS segment,
       COALESCE(promo_code, 'NONE') AS promo_code,
       COUNT(*) AS orders,
       ROUND(AVG(gmv), 2) AS aov_gmv,
       ROUND(AVG(discount), 2) AS avg_discount
FROM v_post_launch_orders
GROUP BY is_night, COALESCE(promo_code, 'NONE')
ORDER BY is_night DESC, orders DESC;
""".strip()
        return "Promo code usage and discount by segment (since launch)", sql, "NIGHT15 accounts for 5,317 night orders (18.1% of night volume)."

    # Default: Net GMV & orders by city
    sql = """
SELECT city, COUNT(*) AS delivered_orders,
       ROUND(SUM(gmv), 2) AS gross_gmv,
       ROUND(SUM(refund_gmv), 2) AS refund_gmv,
       ROUND(SUM(net_gmv), 2) AS net_gmv,
       RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank
FROM v_post_launch_orders
GROUP BY city
ORDER BY net_gmv DESC;
""".strip()
    return "Post-launch Net GMV by city, ranked", sql, "Bengaluru leads (₹32.12M), followed by Mumbai, Gurugram, and Hyderabad."


def is_safe_readonly_sql(sql: str) -> bool:
    cleaned = re.sub(r"--.*?$", "", sql, flags=re.MULTILINE).strip().lower()
    if not (cleaned.startswith("select") or cleaned.startswith("with")):
        return False
    forbidden = r"\b(insert|update|delete|drop|alter|create|attach|copy|pragma|export|import)\b"
    return re.search(forbidden, cleaned) is None


def render_app() -> None:
    st.set_page_config(page_title="Zippto Night Owl Analysis", layout="wide")
    st.markdown(
        """
        <style>
        [data-testid="stMetricValue"] { font-size: 1.45rem !important; }
        [data-testid="stMetricDelta"] { font-size: 0.78rem !important; }
        </style>
        """,
        unsafe_allow_html=True,
    )
    data = load_data()
    orders = data["orders"]
    calendar = data["calendar"]

    st.title("Zippto Night Owl: Unit Economics & Experiment Readout")
    st.caption(
        "Cleaned delivered orders across 16 weeks (2026-08-03 to 2026-11-22 IST). "
        "Night = 00:00-04:00 IST; post-launch = 2026-09-28 onward (56 nights across 16 night-enabled stores)."
    )

    # Sidebar filters
    st.sidebar.header("Filters")
    period = st.sidebar.radio(
        "Period",
        ["Post-Launch (W9-W16)", "All 16 Weeks (W1-W16)", "Pre-Launch (W1-W8)"],
        index=0,
    )
    if period == "Post-Launch (W9-W16)":
        avail_weeks = list(range(9, 17))
    elif period == "Pre-Launch (W1-W8)":
        avail_weeks = list(range(1, 9))
    else:
        avail_weeks = list(range(1, 17))

    sel_cities = st.sidebar.multiselect("City", ALL_CITIES, default=ALL_CITIES)
    sel_hours = st.sidebar.multiselect("Hour Band", ALL_HOUR_BANDS, default=ALL_HOUR_BANDS)
    sel_weeks = st.sidebar.multiselect("Week", avail_weeks, default=avail_weeks)
    sel_groups = st.sidebar.multiselect("Experiment Group", ALL_GROUPS, default=ALL_GROUPS)

    if not (sel_cities and sel_hours and sel_weeks and sel_groups):
        st.warning("Select at least one option in every sidebar filter.")
        return

    filtered = orders[
        orders["city"].isin(sel_cities)
        & orders["hour_band"].isin(sel_hours)
        & orders["week_num"].isin(sel_weeks)
        & orders["experiment_group"].isin(sel_groups)
    ].copy()

    if filtered.empty:
        st.info("No delivered orders match the selected filters.")
        return

    post_weeks = [w for w in sel_weeks if w >= 9]
    store_cost_total = compute_night_store_cost(
        filtered[filtered["since_launch"]], calendar, sel_cities, post_weeks, sel_hours, sel_groups
    )

    # KPI calculations
    n_orders = len(filtered)
    gross_gmv = float(filtered["gmv"].sum())
    net_gmv = float(filtered["net_gmv"].sum())
    aov = float(filtered["gmv"].mean())
    var_margin_per_ord = float(filtered["variable_margin"].mean())
    full_cm_per_ord = float((filtered["variable_margin"].sum() - store_cost_total) / n_orders)
    on_time_pct = float(100.0 * filtered["is_on_time"].mean())
    refund_pct = float(100.0 * abs(filtered["refund_gmv"].sum()) / gross_gmv) if gross_gmv > 0 else 0.0

    night_sub = filtered[filtered["is_night"]]
    night_share = 100.0 * len(night_sub) / n_orders if n_orders > 0 else 0.0
    if len(night_sub) > 0:
        cust_n = night_sub.groupby("customer_id").size()
        repeat_str = f"{100.0 * (cust_n >= 2).mean():.2f}%"
        repeat_delta = f"{int((cust_n >= 2).sum()):,} / {len(cust_n):,}"
    else:
        repeat_str = "N/A"
        repeat_delta = "No night"

    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric("Delivered Orders", f"{n_orders:,}", f"{night_share:.1f}% night")
    k2.metric("Net GMV", f"₹{net_gmv / 1e6:,.2f}M", f"Refund {refund_pct:.2f}%")
    k3.metric("AOV (GMV)", fmt_inr(aov), f"Net {fmt_inr(float(filtered['net_gmv'].mean()))}")
    k4.metric("Full CM / Order", fmt_inr(full_cm_per_ord), f"Var. {fmt_inr(var_margin_per_ord)}")
    k5.metric("Night Repeat Rate", repeat_str, repeat_delta)
    k6.metric("On-Time %", f"{on_time_pct:.2f}%", f"Avg {filtered['delivered_minutes'].mean():.1f} min")

    tab1, tab2, tab3, tab4 = st.tabs([
        "Unit Economics & Drill-Down",
        "Experiment & Novelty",
        "Halo & 4-Week Forecast",
        "Ask the Data",
    ])

    with tab1:
        st.subheader("Contribution Margin Waterfall")
        wf_col, mode_col = st.columns([4, 1])
        with mode_col:
            wf_slice = st.radio("Waterfall view", ["Filtered Selection", "Night vs Day Split"], index=0)

        if wf_slice == "Filtered Selection":
            wf_fig, wf_sub = build_waterfall(filtered, store_cost_total, "Filtered Orders")
            wf_col.plotly_chart(wf_fig, width="stretch")
            wf_col.caption(wf_sub)
        else:
            c_n, c_d = st.columns(2)
            n_df = filtered[filtered["is_night"]]
            d_df = filtered[~filtered["is_night"]]
            if not n_df.empty:
                n_fig, n_sub = build_waterfall(n_df, store_cost_total, "Night (00-04)")
                c_n.plotly_chart(n_fig, width="stretch")
                c_n.caption(n_sub)
            else:
                c_n.info("No night orders in current filter.")
            if not d_df.empty:
                d_fig, d_sub = build_waterfall(d_df, 0.0, "Day (04-23)")
                c_d.plotly_chart(d_fig, width="stretch")
                c_d.caption(d_sub)
            else:
                c_d.info("No day orders in current filter.")

        st.subheader("City x Hour-Band Drill-Down")
        st.caption(
            "Night store cost in hour-band cells uses equal hourly allocation (₹575/store-hour across active cities and post-launch weeks) "
            "to show true hourly fixed-cost pressure."
        )
        cal_filtered = calendar[calendar["city"].isin(sel_cities) & calendar["week_num"].isin(post_weeks)]
        city_hourly_fixed = cal_filtered.groupby("city")["night_store_cost"].sum() / 4.0

        drill_rows = []
        for (city, hb), grp in filtered.groupby(["city", "hour_band"]):
            sc_cell = float(city_hourly_fixed.get(city, 0.0)) if hb in NIGHT_BANDS else 0.0
            if hb in NIGHT_BANDS and set(sel_groups) != set(ALL_GROUPS):
                # Scale store cost by group share if only one arm selected
                tot_hb_city = len(
                    orders[
                        (orders["city"] == city)
                        & (orders["hour_band"] == hb)
                        & (orders["week_num"].isin(post_weeks))
                    ]
                )
                sc_cell = sc_cell * (len(grp) / tot_hb_city) if tot_hb_city > 0 else 0.0
            cm_cell = (grp["variable_margin"].sum() - sc_cell) / len(grp)
            drill_rows.append({
                "City": city,
                "Hour Band": hb,
                "Orders": len(grp),
                "AOV (INR)": round(float(grp["gmv"].mean()), 2),
                "On-Time %": round(float(100.0 * grp["is_on_time"].mean()), 2),
                "Var. Margin / Order": round(float(grp["variable_margin"].mean()), 2),
                "Full CM / Order": round(float(cm_cell), 2),
            })
        drill_df = pd.DataFrame(drill_rows)
        piv = drill_df.pivot(index="City", columns="Hour Band", values="Full CM / Order")
        cols_present = [c for c in ALL_HOUR_BANDS if c in piv.columns]
        piv = piv.reindex(index=[c for c in ALL_CITIES if c in piv.index], columns=cols_present)

        heat_fig = px.imshow(
            piv,
            text_auto=".1f",
            color_continuous_scale=["#B91C1C", "#F8FAFC", "#0F766E"],
            color_continuous_midpoint=0,
            aspect="auto",
        )
        heat_fig = style_fig(heat_fig, "Full CM / Order (₹) by City and Hour Band", height=320)
        heat_fig.update_xaxes(
            type="category",
            categoryorder="array",
            categoryarray=ALL_HOUR_BANDS,
            title_text="Hour Band (IST)",
        )
        heat_fig.update_yaxes(type="category", title_text="City")
        st.plotly_chart(heat_fig, width="stretch")
        st.dataframe(
            drill_df.sort_values(["City", "Hour Band"]),
            width="stretch",
            hide_index=True,
        )

        if not cal_filtered.empty and len(night_sub) > 0:
            st.subheader("Night-Enabled Store Performance")
            store_agg = (
                night_sub.groupby(["store_id", "city"], as_index=False)
                .agg(
                    night_orders=("order_id", "count"),
                    var_margin=("variable_margin", "sum"),
                )
            )
            store_cal = (
                cal_filtered.groupby(["store_id", "city"], as_index=False)
                .agg(store_nights=("night_date", "count"), fixed_cost=("night_store_cost", "sum"))
            )
            store_perf = store_cal.merge(store_agg, on=["store_id", "city"], how="left").fillna(0.0)
            store_perf["orders_per_night"] = (store_perf["night_orders"] / store_perf["store_nights"]).round(1)
            store_perf["full_cm_total"] = (store_perf["var_margin"] - store_perf["fixed_cost"]).round(0)
            store_perf["full_cm_per_order"] = np.where(
                store_perf["night_orders"] > 0,
                (store_perf["full_cm_total"] / store_perf["night_orders"]).round(2),
                0.0,
            )
            s_fig = px.bar(
                store_perf.sort_values("full_cm_total"),
                x="store_id",
                y="full_cm_total",
                color="city",
                labels={"store_id": "Store ID", "full_cm_total": "Total Night CM (₹)", "city": "City"},
                color_discrete_sequence=["#0F766E", "#1D4ED8", "#B45309", "#64748B"],
            )
            s_fig = style_fig(s_fig, "All 16 Night-Enabled Stores Lose Money Post-Launch (Total Night CM)", height=360, legend_bottom=True)
            s_fig.update_yaxes(title_text="Total Night CM (₹)")
            s_fig.update_xaxes(title_text="Store ID")
            st.plotly_chart(s_fig, width="stretch")

    with tab2:
        st.subheader("Randomization, Balance, and Treatment Effects (W9-W16)")
        st.caption("Experiment metrics cover all 42,000 assigned users across the full post-launch period (sidebar filters apply to KPI cards and Tab 1).")
        st.info(
            "SRM Check: 21,098 free_delivery (50.23%) vs 20,902 control (49.77%), chi2 = 0.9147, p = 0.3389 (balanced). "
            "Free night delivery lifted night orders/user by +14.85% (p = 1.66e-10) but cut variable margin/user by -₹12.73 "
            "because breaking even on the waived ₹25 fee required a +71.75% lift."
        )

        eff = data["exp_effects"].copy()
        metric_short = {
            "Night conversion rate (share with >=1 order)": "Night conversion (>=1 order)",
            "Night orders per assigned user": "Night orders / user",
            "Night orders per ordering user (conditional)": "Night orders / buyer",
            "Night variable margin per assigned user": "Night var. margin / user",
            "Night AOV (GMV per order)": "Night AOV (GMV)",
            "Night variable margin per order": "Night var. margin / order",
            "Night contribution margin per order (incl. store cost)": "Night full CM / order",
        }
        se_short = {
            "two-proportion z": "2-prop z",
            "Welch t-test": "Welch t",
            "Customer-clustered OLS": "Clustered OLS",
        }
        eff_rows = []
        for _, r in eff.iterrows():
            is_pct = r["unit"] == "proportion"
            is_ord = "orders/" in r["unit"]
            if is_pct:
                fmt_v = lambda x: f"{x * 100.0:.2f}%"
            elif is_ord:
                fmt_v = lambda x: f"{x:.4f}"
            else:
                fmt_v = lambda x: fmt_inr(x)
            eff_rows.append({
                "Metric": metric_short.get(r["metric"], r["metric"]),
                "Free Del.": fmt_v(r["treat_mean"]),
                "Control": fmt_v(r["ctrl_mean"]),
                "Diff": fmt_v(r["diff"]),
                "Lift": "—" if r["ctrl_mean"] < 0 else f"{r['lift_pct']:+.2f}%",
                "95% CI": f"[{fmt_v(r['ci_low'])}, {fmt_v(r['ci_high'])}]",
                "p-value": fmt_pval(float(r["p_value"])),
                "SE": se_short.get(r["se_method"], r["se_method"]),
            })
        st.dataframe(pd.DataFrame(eff_rows), width="stretch", hide_index=True)

        nov = data["exp_novelty"].copy()
        c_nov1, c_nov2 = st.columns(2)

        fig_lift = go.Figure()
        fig_lift.add_trace(go.Scatter(
            x=nov["week_num"], y=nov["orders_lift_pct"],
            mode="lines+markers", name="Orders/User Lift %",
            line=dict(color=PALETTE["teal"], width=2.5),
        ))
        fig_lift.add_trace(go.Scatter(
            x=nov["week_num"], y=nov["conv_lift_pct"],
            mode="lines+markers", name="Conversion Lift %",
            line=dict(color=PALETTE["blue"], width=2, dash="dash"),
        ))
        fig_lift.add_hline(y=0, line_color=PALETTE["muted"], line_width=1)
        fig_lift = style_fig(fig_lift, "Order Lift Decayed: +36.6% (W9) → 0.0% (W16)", height=360, legend_bottom=True)
        fig_lift.update_xaxes(title_text="Week", dtick=1)
        fig_lift.update_yaxes(title_text="Lift vs Control (%)")
        c_nov1.plotly_chart(fig_lift, width="stretch")

        fig_vm = go.Figure()
        fig_vm.add_trace(go.Bar(
            x=nov["week_num"], y=nov["vm_diff_inr"],
            marker_color=PALETTE["red"], name="Var. Margin / User Diff (₹)",
        ))
        fig_vm = style_fig(fig_vm, "Weekly Var. Margin Loss (-₹2.15/user in W16)", height=360, legend_bottom=True)
        fig_vm.update_xaxes(title_text="Week", dtick=1)
        fig_vm.update_yaxes(title_text="Treatment - Control (₹/user)")
        c_nov2.plotly_chart(fig_vm, width="stretch")

        with st.expander("Pre-Launch Baseline Balance (Weeks 1-8)"):
            bal = data["exp_balance"].copy()
            bal_rows = []
            for _, r in bal.iterrows():
                is_orders = "orders" in r["metric"]
                fmt_b = (lambda x: f"{x:.4f}") if is_orders else (lambda x: f"{x:.2f}")
                bal_rows.append({
                    "Metric": r["metric"],
                    "Free Delivery": fmt_b(r["treat_mean"]),
                    "Control": fmt_b(r["ctrl_mean"]),
                    "Diff": fmt_b(r["diff"]),
                    "95% CI": f"[{fmt_b(r['ci_low'])}, {fmt_b(r['ci_high'])}]",
                    "p-value": fmt_pval(float(r["p_value"])),
                })
            st.dataframe(pd.DataFrame(bal_rows), width="stretch", hide_index=True)

    with tab3:
        st.subheader("Day-Order Halo vs. Cannibalization Check")
        st.caption("Halo checks use all 42,000 assigned users across W1–W16; the forecast below can be scoped by city.")
        st.markdown("**Randomized Experiment (Free Delivery vs. Control)**")
        st.caption(
            "Experimental DiD shows +0.039 day orders/user (p = 0.125) and +₹38.53 day GMV/user (p = 0.018): "
            "no cannibalization, yet combined day+night variable margin is still -₹7.75/user (p = 0.014)."
        )
        halo_exp_disp = []
        for _, r in data["halo_exp"].iterrows():
            is_inr = "INR" in r["metric"]
            fmt_h = (lambda x: fmt_inr(x)) if is_inr else (lambda x: f"{x:.2f}")
            halo_exp_disp.append({
                "Metric": r["metric"],
                "Free Del.": fmt_h(r["treat_mean"]),
                "Control": fmt_h(r["ctrl_mean"]),
                "Diff": fmt_h(r["diff"]),
                "Lift %": f"{r['lift_pct']:+.2f}%",
                "95% CI": f"[{fmt_h(r['ci_low'])}, {fmt_h(r['ci_high'])}]",
                "p-value": fmt_pval(float(r["p_value"])),
            })
        st.dataframe(pd.DataFrame(halo_exp_disp), width="stretch", hide_index=True)

        st.markdown("**Observational DiD (Night Buyers vs. Day-Only Users)**")
        st.caption(
            "Conditioning on post-launch night buyers introduces selection bias (-0.053 day orders/user, p = 0.089) "
            "and illustrates why the randomized DiD is the reliable causal benchmark."
        )
        obs = data["halo_obs"].copy()
        obs_disp = pd.DataFrame({
            "User Segment": obs["is_night_buyer"].map({0: "Day-Only Users", 1: "Night Buyers"}),
            "Period": obs["is_post"].map({0: "Pre-Launch (W1-W8)", 1: "Post-Launch (W9-W16)"}),
            "Assigned Users": obs["users"].map(lambda x: f"{int(x):,}"),
            "Day Orders / User": obs["day_orders_per_user"].map(lambda x: f"{x:.2f}"),
            "Day GMV / User": obs["day_gmv_per_user"].map(lambda x: fmt_inr(x)),
        })
        st.dataframe(obs_disp, width="stretch", hide_index=True)

        st.subheader("4-Week Night Demand Forecast (Weeks 17-20)")
        fc_scope = st.selectbox("Forecast Scope", ["Overall"] + ALL_CITIES, index=0)
        hist_s = data["fc_hist"][data["fc_hist"]["scope"] == fc_scope].sort_values("week_num")
        fc_sq = data["fc_pred"][
            (data["fc_pred"]["scope"] == fc_scope)
            & (data["fc_pred"]["scenario"] == "Status Quo (Damped Holt)")
        ].sort_values("week_num")
        fc_rm = data["fc_pred"][
            (data["fc_pred"]["scope"] == fc_scope)
            & (data["fc_pred"]["scenario"] != "Status Quo (Damped Holt)")
        ].sort_values("week_num")

        fc_fig = go.Figure()
        fc_fig.add_trace(go.Scatter(
            x=hist_s["week_num"], y=hist_s["orders"],
            mode="lines+markers", name="Actual (W9-W16)",
            line=dict(color=PALETTE["slate"], width=2.5),
        ))
        # 95% and 80% prediction bands anchored from W16
        last_w = int(hist_s["week_num"].iloc[-1])
        last_y = float(hist_s["orders"].iloc[-1])
        x_fc = [last_w] + fc_sq["week_num"].tolist()
        y_fc = [last_y] + fc_sq["forecast_orders"].tolist()
        hi95 = [last_y] + fc_sq["pi95_high"].tolist()
        lo95 = [last_y] + fc_sq["pi95_low"].tolist()
        hi80 = [last_y] + fc_sq["pi80_high"].tolist()
        lo80 = [last_y] + fc_sq["pi80_low"].tolist()

        fc_fig.add_trace(go.Scatter(
            x=x_fc + x_fc[::-1], y=hi95 + lo95[::-1],
            fill="toself", fillcolor=PALETTE["light_teal_wide"],
            line=dict(color="rgba(0,0,0,0)"), name="95% PI",
        ))
        fc_fig.add_trace(go.Scatter(
            x=x_fc + x_fc[::-1], y=hi80 + lo80[::-1],
            fill="toself", fillcolor=PALETTE["light_teal"],
            line=dict(color="rgba(0,0,0,0)"), name="80% PI",
        ))
        fc_fig.add_trace(go.Scatter(
            x=x_fc, y=y_fc,
            mode="lines+markers", name="Status Quo Forecast",
            line=dict(color=PALETTE["teal"], width=2.5),
        ))
        if not fc_rm.empty:
            fc_fig.add_trace(go.Scatter(
                x=[last_w] + fc_rm["week_num"].tolist(),
                y=[last_y] + fc_rm["forecast_orders"].tolist(),
                mode="lines+markers", name="Remove Free Delivery",
                line=dict(color=PALETTE["amber"], width=2, dash="dot"),
            ))
        fc_fig = style_fig(
            fc_fig,
            f"{fc_scope}: Night Volume Stabilizes Near ~{fc_sq['forecast_orders'].mean():,.0f} Orders/Week",
            height=400,
            legend_bottom=True,
        )
        fc_fig.update_xaxes(title_text="Week", dtick=1)
        fc_fig.update_yaxes(title_text="Weekly Night Orders")
        st.plotly_chart(fc_fig, width="stretch")

        fc_tbl = data["fc_pred"][data["fc_pred"]["scope"] == fc_scope].sort_values(["scenario", "week_num"]).copy()
        scen_short = {
            "Status Quo (Damped Holt)": "Status Quo (Holt)",
            "Remove Free Delivery (Control Steady-State Scaled)": "Remove Free Delivery",
        }
        fc_disp = pd.DataFrame({
            "Scenario": fc_tbl["scenario"].map(lambda s: scen_short.get(s, s)),
            "Week": fc_tbl["week_num"].map(lambda w: f"W{int(w)}"),
            "Dates": [f"{s} to {e}" for s, e in zip(fc_tbl["week_start"], fc_tbl["week_end"])],
            "Forecast": fc_tbl["forecast_orders"].map(lambda x: f"{x:,.0f}"),
            "80% PI": [f"[{lo:,.0f}, {hi:,.0f}]" for lo, hi in zip(fc_tbl["pi80_low"], fc_tbl["pi80_high"])],
            "95% PI": [f"[{lo:,.0f}, {hi:,.0f}]" for lo, hi in zip(fc_tbl["pi95_low"], fc_tbl["pi95_high"])],
        })
        st.dataframe(fc_disp, width="stretch", hide_index=True)

    with tab4:
        st.subheader("Ask the Data (Zero-API-Key DuckDB Query Engine)")
        st.caption("Select a preset question, type a plain-English question, or run a read-only SQL query directly against the cleaned parquet tables.")

        presets = [
            "Which city has the worst night contribution margin?",
            "Show night unit economics by hour band (00-01 to 03-04)",
            "Compare free delivery vs control experiment lift",
            "Show weekly novelty decay from Week 9 to Week 16",
            "Show night contribution margin across all 16 stores",
            "Compare night vs day AOV, on-time %, and refund rate",
            "What is the night repeat rate?",
            "Rank cities by post-launch Net GMV",
        ]
        chosen_preset = st.selectbox("Preset questions", presets, index=0)
        custom_q = st.text_input("Or ask in plain English", value=chosen_preset)

        label, gen_sql, summary_note = route_question_to_sql(custom_q)
        use_custom_sql = st.checkbox("Edit or write custom read-only SQL", value=False)
        sql_to_run = st.text_area("SQL Query (SELECT / WITH only)", value=gen_sql, height=160) if use_custom_sql else gen_sql

        con = get_duckdb_conn(data)
        if not is_safe_readonly_sql(sql_to_run):
            st.error("Only read-only SELECT or WITH queries are permitted.")
        else:
            try:
                res_df = con.execute(sql_to_run).fetchdf()
                if not use_custom_sql:
                    st.markdown(f"**{label}** — {summary_note}")
                st.dataframe(res_df, width="stretch", hide_index=True)
                with st.expander("Exact SQL Executed", expanded=not use_custom_sql):
                    st.code(sql_to_run, language="sql")
            except Exception as exc:
                st.error(f"SQL execution error: {exc}")
        con.close()


if __name__ == "__main__":
    render_app()
