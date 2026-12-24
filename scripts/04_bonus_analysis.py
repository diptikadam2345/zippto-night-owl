from pathlib import Path
import json
import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.formula.api as smf
from statsmodels.stats.weightstats import CompareMeans, DescrStatsW
from statsmodels.tsa.holtwinters import Holt


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data_cleaned"


def welch_diff_ci(treat: pd.Series, ctrl: pd.Series) -> dict:
    t_vals = treat.to_numpy(dtype=float)
    c_vals = ctrl.to_numpy(dtype=float)
    cm = CompareMeans(DescrStatsW(t_vals), DescrStatsW(c_vals))
    diff = float(t_vals.mean() - c_vals.mean())
    _, p_val, _ = cm.ttest_ind(usevar="unequal")
    ci_low, ci_high = cm.tconfint_diff(alpha=0.05, usevar="unequal")
    c_mean = float(c_vals.mean())
    return {
        "treat_mean": float(t_vals.mean()),
        "ctrl_mean": c_mean,
        "diff": diff,
        "lift_pct": float(100.0 * diff / c_mean) if c_mean != 0 else np.nan,
        "ci_low": float(ci_low),
        "ci_high": float(ci_high),
        "p_value": float(p_val),
    }


def run_did(panel: pd.DataFrame, group_col: str, outcome_col: str) -> dict:
    """Two-period Difference-in-Differences with customer-clustered SEs."""
    formula = f"{outcome_col} ~ {group_col} * is_post"
    model = smf.ols(formula, data=panel).fit(
        cov_type="cluster", cov_kwds={"groups": panel["customer_id"]}
    )
    term = f"{group_col}:is_post"
    ci = model.conf_int().loc[term]
    return {
        "did_estimate": float(model.params[term]),
        "se": float(model.bse[term]),
        "ci_low": float(ci[0]),
        "ci_high": float(ci[1]),
        "p_value": float(model.pvalues[term]),
    }


def analyze_halo_cannibalization(orders: pd.DataFrame, customers: pd.DataFrame) -> dict:
    """Test whether night launch or free night delivery cannibalized or lifted day orders."""
    orders = orders.copy()
    orders["net_revenue"] = 0.22 * (orders["net_gmv"] - orders["discount"]) + orders["delivery_fee"]
    orders["variable_margin"] = orders["net_revenue"] - orders["rider_cost"] - orders["packaging_cost"]

    customers = customers.copy()
    customers["is_treat"] = (customers["experiment_group"] == "free_delivery").astype(int)

    # Identify post-launch night buyers (used only for the observational DiD check)
    night_buyers = set(orders.loc[orders["since_launch"] & orders["is_night"], "customer_id"].unique())
    customers["is_night_buyer"] = customers["customer_id"].isin(night_buyers).astype(int)

    # Aggregate pre (W1-W8) and post (W9-W16) day activity per customer
    day_orders = orders[~orders["is_night"]]
    pre_day = (
        day_orders[~day_orders["since_launch"]]
        .groupby("customer_id", as_index=False)
        .agg(day_orders=("order_id", "count"), day_gmv=("gmv", "sum"), day_vm=("variable_margin", "sum"))
    )
    post_day = (
        day_orders[day_orders["since_launch"]]
        .groupby("customer_id", as_index=False)
        .agg(day_orders=("order_id", "count"), day_gmv=("gmv", "sum"), day_vm=("variable_margin", "sum"))
    )
    post_all = (
        orders[orders["since_launch"]]
        .groupby("customer_id", as_index=False)
        .agg(total_orders=("order_id", "count"), total_gmv=("gmv", "sum"), total_vm=("variable_margin", "sum"))
    )

    # 1. Clean randomized test: Post-launch day & total metrics (free_delivery vs control)
    exp_df = (
        customers[["customer_id", "experiment_group", "is_treat", "is_night_buyer"]]
        .merge(post_day, on="customer_id", how="left")
        .merge(post_all, on="customer_id", how="left")
        .fillna(0.0)
    )
    t_exp = exp_df[exp_df["is_treat"] == 1]
    c_exp = exp_df[exp_df["is_treat"] == 0]

    exp_checks = []
    for col, label in [
        ("day_orders", "Post-launch day orders per assigned user"),
        ("day_gmv", "Post-launch day GMV per assigned user (INR)"),
        ("day_vm", "Post-launch day variable margin per user (INR)"),
        ("total_orders", "Post-launch total (day+night) orders per user"),
        ("total_vm", "Post-launch total variable margin per user (INR)"),
    ]:
        res = welch_diff_ci(t_exp[col], c_exp[col])
        exp_checks.append({"metric": label, **res})

    # 2. Build 2-period panel (Pre W1-W8 vs Post W9-W16) for both Experimental and Observational DiD
    pre_panel = customers[["customer_id", "is_treat", "is_night_buyer"]].merge(pre_day, on="customer_id", how="left").fillna(0.0)
    pre_panel["is_post"] = 0
    post_panel = customers[["customer_id", "is_treat", "is_night_buyer"]].merge(post_day, on="customer_id", how="left").fillna(0.0)
    post_panel["is_post"] = 1
    panel = pd.concat([pre_panel, post_panel], ignore_index=True)

    exp_did = {
        "day_orders_per_user": run_did(panel, "is_treat", "day_orders"),
        "day_gmv_per_user": run_did(panel, "is_treat", "day_gmv"),
        "day_vm_per_user": run_did(panel, "is_treat", "day_vm"),
    }

    obs_summary = (
        panel.groupby(["is_night_buyer", "is_post"], as_index=False)
        .agg(
            users=("customer_id", "count"),
            day_orders_per_user=("day_orders", "mean"),
            day_gmv_per_user=("day_gmv", "mean"),
        )
    )
    obs_did = {
        "day_orders_per_user": run_did(panel, "is_night_buyer", "day_orders"),
        "day_gmv_per_user": run_did(panel, "is_night_buyer", "day_gmv"),
    }

    return {
        "experimental_post_day": exp_checks,
        "experimental_did": exp_did,
        "observational_summary": obs_summary.to_dict(orient="records"),
        "observational_did": obs_did,
    }


def forecast_holt_damped(daily_series: pd.Series, horizon_days: int = 28, seed: int = 42) -> pd.DataFrame:
    """Fit damped-trend Holt model on daily series and aggregate simulated paths to 4 forecast weeks."""
    s = daily_series.asfreq("D").astype(float)
    fit = Holt(s, damped_trend=True, initialization_method="estimated").fit(optimized=True)
    rng = np.random.default_rng(seed)
    sims = fit.simulate(horizon_days, repetitions=3000, error="add", rng=rng)
    sims = sims.clip(lower=0.0)

    # Group simulated 28 daily steps into 4 consecutive 7-day weeks (W17-W20)
    rows = []
    for w_idx in range(4):
        chunk = sims.iloc[w_idx * 7 : (w_idx + 1) * 7]
        wk_totals = chunk.sum(axis=0)
        rows.append({
            "week_num": 17 + w_idx,
            "week_start": str(chunk.index.min().date()),
            "week_end": str(chunk.index.max().date()),
            "forecast_orders": float(wk_totals.mean()),
            "pi80_low": float(np.quantile(wk_totals, 0.10)),
            "pi80_high": float(np.quantile(wk_totals, 0.90)),
            "pi95_low": float(np.quantile(wk_totals, 0.025)),
            "pi95_high": float(np.quantile(wk_totals, 0.975)),
            "damping_phi": float(fit.params["damping_trend"]),
        })
    return pd.DataFrame(rows)


def build_forecasts(orders: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Generate 4-week (W17-W20) night order forecasts overall, by city, and under paid-delivery removal."""
    night = orders[orders["since_launch"] & orders["is_night"]].copy()
    night["order_dt"] = pd.to_datetime(night["order_date"])

    # Overall status-quo forecast
    daily_all = night.groupby("order_dt").size().sort_index()
    fc_overall = forecast_holt_damped(daily_all, horizon_days=28, seed=42)
    fc_overall["scope"] = "Overall"
    fc_overall["scenario"] = "Status Quo (Damped Holt)"

    # City-level forecasts
    city_frames = []
    for i, city in enumerate(sorted(night["city"].unique())):
        d_city = night[night["city"] == city].groupby("order_dt").size().sort_index()
        fc_c = forecast_holt_damped(d_city, horizon_days=28, seed=100 + i)
        fc_c["scope"] = city
        fc_c["scenario"] = "Status Quo (Damped Holt)"
        city_frames.append(fc_c)

    # Scenario B: Free delivery removed (all 42,000 users charged Rs 25 night delivery fee)
    # Grounded on control arm's steady-state W12-W16 rate scaled to all 42,000 assigned users
    daily_ctrl = night[night["experiment_group"] == "control"].groupby("order_dt").size().sort_index()
    ctrl_share_users = 20902 / 42000.0
    daily_ctrl_scaled = daily_ctrl / ctrl_share_users
    fc_paid = forecast_holt_damped(daily_ctrl_scaled, horizon_days=28, seed=99)
    fc_paid["scope"] = "Overall"
    fc_paid["scenario"] = "Remove Free Delivery (Control Steady-State Scaled)"

    # Also compute W9-W16 actual weekly series for plotting/dashboard continuity
    hist_overall = (
        night.groupby("week_num", as_index=False)
        .agg(orders=("order_id", "count"))
        .assign(scope="Overall")
    )
    hist_city = (
        night.groupby(["week_num", "city"], as_index=False)
        .agg(orders=("order_id", "count"))
        .rename(columns={"city": "scope"})
    )
    hist_df = pd.concat([hist_overall, hist_city], ignore_index=True)

    fc_all = pd.concat([fc_overall, *city_frames, fc_paid], ignore_index=True)

    # Estimate weekly financial savings from removing free night delivery on forecast volume
    ctrl_w12_16_avg = float(
        night[(night["experiment_group"] == "control") & (night["week_num"] >= 12)]
        .groupby("week_num")
        .size()
        .mean()
    )
    treat_w16 = float(
        len(night[(night["experiment_group"] == "free_delivery") & (night["week_num"] == 16)])
    )
    notes = {
        "control_w12_16_weekly_avg": ctrl_w12_16_avg,
        "control_scaled_42k_weekly_avg": float(ctrl_w12_16_avg / ctrl_share_users),
        "free_delivery_w16_orders": treat_w16,
        "est_weekly_fee_savings_inr": float(treat_w16 * 25.0),
        "est_4wk_fee_savings_inr": float(treat_w16 * 25.0 * 4.0),
    }
    return hist_df, fc_all, notes


def main() -> None:
    orders = pd.read_parquet(DATA_DIR / "orders_clean.parquet")
    customers = pd.read_parquet(DATA_DIR / "customers_clean.parquet")

    halo = analyze_halo_cannibalization(orders, customers)
    hist_df, fc_df, fc_notes = build_forecasts(orders)

    pd.DataFrame(halo["experimental_post_day"]).to_parquet(
        DATA_DIR / "bonus_halo_experimental.parquet", index=False, compression="zstd"
    )
    pd.DataFrame(halo["observational_summary"]).to_parquet(
        DATA_DIR / "bonus_halo_observational.parquet", index=False, compression="zstd"
    )
    hist_df.to_parquet(DATA_DIR / "bonus_night_history.parquet", index=False, compression="zstd")
    fc_df.to_parquet(DATA_DIR / "bonus_night_forecast.parquet", index=False, compression="zstd")

    summary = {
        "halo_cannibalization": halo,
        "forecast_notes": fc_notes,
        "forecast_overall": fc_df[fc_df["scope"] == "Overall"].to_dict(orient="records"),
        "forecast_by_city_w17_w20_totals": (
            fc_df[fc_df["scope"].isin(["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"])]
            .groupby("scope", as_index=False)["forecast_orders"]
            .sum()
            .to_dict(orient="records")
        ),
    }
    (DATA_DIR / "stage4_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
