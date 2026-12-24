from pathlib import Path
import json
import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.formula.api as smf
from statsmodels.stats.proportion import proportions_ztest, confint_proportions_2indep
from statsmodels.stats.weightstats import CompareMeans, DescrStatsW


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data_cleaned"
LAUNCH_DATE = pd.Timestamp("2026-09-28")


def welch_diff_ci(treat: pd.Series, ctrl: pd.Series) -> dict:
    """Two-sample Welch t-test and 95% CI for treat - ctrl."""
    t_vals = treat.to_numpy(dtype=float)
    c_vals = ctrl.to_numpy(dtype=float)
    cm = CompareMeans(DescrStatsW(t_vals), DescrStatsW(c_vals))
    diff = float(t_vals.mean() - c_vals.mean())
    _, p_val, _ = cm.ttest_ind(usevar="unequal")
    ci_low, ci_high = cm.tconfint_diff(alpha=0.05, usevar="unequal")
    c_mean = float(c_vals.mean())
    t_mean = float(t_vals.mean())
    lift_pct = 100.0 * diff / c_mean if c_mean != 0 else np.nan
    return {
        "treat_mean": t_mean,
        "ctrl_mean": c_mean,
        "diff": diff,
        "lift_pct": lift_pct,
        "ci_low": float(ci_low),
        "ci_high": float(ci_high),
        "p_value": float(p_val),
    }


def prop_diff_ci(t_succ: int, t_n: int, c_succ: int, c_n: int) -> dict:
    """Two-proportion z-test and Wald 95% CI for treat - ctrl."""
    t_rate = t_succ / t_n
    c_rate = c_succ / c_n
    diff = t_rate - c_rate
    _, p_val = proportions_ztest([t_succ, c_succ], [t_n, c_n])
    ci_low, ci_high = confint_proportions_2indep(t_succ, t_n, c_succ, c_n, method="wald")
    return {
        "treat_mean": float(t_rate),
        "ctrl_mean": float(c_rate),
        "diff": float(diff),
        "lift_pct": float(100.0 * diff / c_rate) if c_rate != 0 else np.nan,
        "ci_low": float(ci_low),
        "ci_high": float(ci_high),
        "p_value": float(p_val),
    }


def clustered_ols_diff(df: pd.DataFrame, col: str) -> dict:
    """Order-level mean difference with customer-clustered standard errors."""
    sub = df[["customer_id", "is_treat", col]].copy()
    sub = sub.rename(columns={col: "y"})
    model = smf.ols("y ~ is_treat", data=sub).fit(
        cov_type="cluster", cov_kwds={"groups": sub["customer_id"]}
    )
    diff = float(model.params["is_treat"])
    c_mean = float(model.params["Intercept"])
    t_mean = c_mean + diff
    ci = model.conf_int().loc["is_treat"]
    p_val = float(model.pvalues["is_treat"])

    # Also compute naive unclustered Welch CI for verification
    naive = welch_diff_ci(sub.loc[sub["is_treat"] == 1, "y"], sub.loc[sub["is_treat"] == 0, "y"])
    return {
        "treat_mean": t_mean,
        "ctrl_mean": c_mean,
        "diff": diff,
        "lift_pct": float(100.0 * diff / c_mean) if c_mean != 0 else np.nan,
        "ci_low": float(ci[0]),
        "ci_high": float(ci[1]),
        "p_value": p_val,
        "naive_p_value": naive["p_value"],
    }


def main() -> None:
    orders = pd.read_parquet(DATA_DIR / "orders_clean.parquet")
    customers = pd.read_parquet(DATA_DIR / "customers_clean.parquet")
    cal = pd.read_parquet(DATA_DIR / "store_nights_calendar.parquet")

    customers["is_treat"] = (customers["experiment_group"] == "free_delivery").astype(int)
    customers["tenure_days"] = (LAUNCH_DATE - pd.to_datetime(customers["signup_date"])).dt.days

    # 1. SRM check
    n_treat = int((customers["experiment_group"] == "free_delivery").sum())
    n_ctrl = int((customers["experiment_group"] == "control").sum())
    n_total = n_treat + n_ctrl
    srm_stat, srm_p = stats.chisquare([n_treat, n_ctrl], f_exp=[n_total / 2, n_total / 2])
    srm = {
        "free_delivery_users": n_treat,
        "control_users": n_ctrl,
        "total_users": n_total,
        "free_delivery_share_pct": 100.0 * n_treat / n_total,
        "chi2_stat": float(srm_stat),
        "p_value": float(srm_p),
        "srm_detected": bool(srm_p < 0.01),
    }

    # 2. Pre-launch baseline balance (Weeks 1-8)
    pre = orders[~orders["since_launch"]].copy()
    pre["is_treat"] = (pre["experiment_group"] == "free_delivery").astype(int)
    pre_user = (
        pre.groupby("customer_id", as_index=False)
        .agg(pre_orders=("order_id", "count"), pre_gmv=("gmv", "sum"))
    )
    cust_pre = customers.merge(pre_user, on="customer_id", how="left")
    cust_pre["pre_orders"] = cust_pre["pre_orders"].fillna(0.0)
    cust_pre["pre_gmv"] = cust_pre["pre_gmv"].fillna(0.0)

    city_ct = pd.crosstab(cust_pre["experiment_group"], cust_pre["city"])
    city_chi2, city_p, _, _ = stats.chi2_contingency(city_ct)

    balance_rows = []
    for metric, label in [
        ("tenure_days", "Signup tenure (days at launch)"),
        ("pre_orders", "Pre-launch W1-W8 orders per user"),
        ("pre_gmv", "Pre-launch W1-W8 GMV per user (INR)"),
    ]:
        res = welch_diff_ci(
            cust_pre.loc[cust_pre["is_treat"] == 1, metric],
            cust_pre.loc[cust_pre["is_treat"] == 0, metric],
        )
        balance_rows.append({"metric": label, **res})
    pre_aov = clustered_ols_diff(pre, "gmv")
    balance_rows.append({"metric": "Pre-launch W1-W8 AOV (INR, clustered)", **pre_aov})
    balance_df = pd.DataFrame(balance_rows)

    city_balance = (
        cust_pre.groupby(["city", "experiment_group"])["customer_id"]
        .count()
        .unstack("experiment_group")
        .assign(
            free_delivery_pct=lambda d: 100.0 * d["free_delivery"] / d["free_delivery"].sum(),
            control_pct=lambda d: 100.0 * d["control"] / d["control"].sum(),
        )
        .reset_index()
    )

    # 3. Core treatment effects (Weeks 9-16, Night orders)
    post = orders[orders["since_launch"]].copy()
    post["net_revenue"] = 0.22 * (post["net_gmv"] - post["discount"]) + post["delivery_fee"]
    post["variable_margin"] = post["net_revenue"] - post["rider_cost"] - post["packaging_cost"]

    night = post[post["is_night"]].merge(
        cal[["store_id", "night_date", "night_orders", "night_store_cost"]],
        left_on=["store_id", "order_date"],
        right_on=["store_id", "night_date"],
        how="left",
    )
    night["alloc_store_cost"] = night["night_store_cost"] / night["night_orders"]
    night["full_cm"] = night["variable_margin"] - night["alloc_store_cost"]
    night["is_treat"] = (night["experiment_group"] == "free_delivery").astype(int)

    night_user_agg = (
        night.groupby("customer_id", as_index=False)
        .agg(
            night_orders=("order_id", "count"),
            night_gmv=("gmv", "sum"),
            night_var_margin=("variable_margin", "sum"),
            night_full_cm=("full_cm", "sum"),
        )
    )
    cust_post = customers.merge(night_user_agg, on="customer_id", how="left")
    for col in ["night_orders", "night_gmv", "night_var_margin", "night_full_cm"]:
        cust_post[col] = cust_post[col].fillna(0.0)
    cust_post["converted"] = (cust_post["night_orders"] >= 1).astype(int)

    t_users = cust_post[cust_post["is_treat"] == 1]
    c_users = cust_post[cust_post["is_treat"] == 0]

    effects = []
    conv_res = prop_diff_ci(
        int(t_users["converted"].sum()), len(t_users),
        int(c_users["converted"].sum()), len(c_users),
    )
    effects.append({"metric": "Night conversion rate (share with >=1 order)", "unit": "proportion", "se_method": "two-proportion z", **conv_res})

    freq_all = welch_diff_ci(t_users["night_orders"], c_users["night_orders"])
    effects.append({"metric": "Night orders per assigned user", "unit": "orders/user", "se_method": "Welch t-test", **freq_all})

    freq_ord = welch_diff_ci(
        t_users.loc[t_users["converted"] == 1, "night_orders"],
        c_users.loc[c_users["converted"] == 1, "night_orders"],
    )
    effects.append({"metric": "Night orders per ordering user (conditional)", "unit": "orders/buyer", "se_method": "Welch t-test", **freq_ord})

    vm_user = welch_diff_ci(t_users["night_var_margin"], c_users["night_var_margin"])
    effects.append({"metric": "Night variable margin per assigned user", "unit": "INR/user", "se_method": "Welch t-test", **vm_user})

    aov_res = clustered_ols_diff(night, "gmv")
    effects.append({"metric": "Night AOV (GMV per order)", "unit": "INR/order", "se_method": "Customer-clustered OLS", **aov_res})

    vm_order = clustered_ols_diff(night, "variable_margin")
    effects.append({"metric": "Night variable margin per order", "unit": "INR/order", "se_method": "Customer-clustered OLS", **vm_order})

    cm_order = clustered_ols_diff(night, "full_cm")
    effects.append({"metric": "Night contribution margin per order (incl. store cost)", "unit": "INR/order", "se_method": "Customer-clustered OLS", **cm_order})

    effects_df = pd.DataFrame(effects)

    # Break-even lift calculation for narrative clarity
    c_vm_ord = vm_order["ctrl_mean"]
    t_vm_ord = vm_order["treat_mean"]
    breakeven_lift_pct = 100.0 * (c_vm_ord / t_vm_ord - 1.0)
    total_vm_diff_inr = float(t_users["night_var_margin"].sum() - c_users["night_var_margin"].sum())

    # 4. Weekly novelty effect check (Weeks 9-16)
    wk_user = (
        night.groupby(["week_num", "customer_id"], as_index=False)
        .agg(
            night_orders=("order_id", "count"),
            night_var_margin=("variable_margin", "sum"),
        )
    )
    weeks = list(range(9, 17))
    panel = (
        customers[["customer_id", "is_treat"]]
        .assign(_k=1)
        .merge(pd.DataFrame({"week_num": weeks, "_k": 1}), on="_k")
        .drop(columns=["_k"])
        .merge(wk_user, on=["customer_id", "week_num"], how="left")
    )
    panel["night_orders"] = panel["night_orders"].fillna(0.0)
    panel["night_var_margin"] = panel["night_var_margin"].fillna(0.0)
    panel["converted"] = (panel["night_orders"] >= 1).astype(int)
    panel["week_idx"] = panel["week_num"] - 9  # 0 to 7

    weekly_rows = []
    for w in weeks:
        sub = panel[panel["week_num"] == w]
        tw = sub[sub["is_treat"] == 1]
        cw = sub[sub["is_treat"] == 0]

        w_conv = prop_diff_ci(int(tw["converted"].sum()), len(tw), int(cw["converted"].sum()), len(cw))
        w_ord = welch_diff_ci(tw["night_orders"], cw["night_orders"])
        w_vm = welch_diff_ci(tw["night_var_margin"], cw["night_var_margin"])

        weekly_rows.append({
            "week_num": w,
            "conv_treat_pct": 100.0 * w_conv["treat_mean"],
            "conv_ctrl_pct": 100.0 * w_conv["ctrl_mean"],
            "conv_diff_pp": 100.0 * w_conv["diff"],
            "conv_lift_pct": w_conv["lift_pct"],
            "conv_ci_low_pp": 100.0 * w_conv["ci_low"],
            "conv_ci_high_pp": 100.0 * w_conv["ci_high"],
            "conv_p_value": w_conv["p_value"],
            "orders_treat": w_ord["treat_mean"],
            "orders_ctrl": w_ord["ctrl_mean"],
            "orders_diff": w_ord["diff"],
            "orders_lift_pct": w_ord["lift_pct"],
            "orders_ci_low": w_ord["ci_low"],
            "orders_ci_high": w_ord["ci_high"],
            "orders_p_value": w_ord["p_value"],
            "vm_treat_inr": w_vm["treat_mean"],
            "vm_ctrl_inr": w_vm["ctrl_mean"],
            "vm_diff_inr": w_vm["diff"],
            "vm_ci_low_inr": w_vm["ci_low"],
            "vm_ci_high_inr": w_vm["ci_high"],
            "vm_p_value": w_vm["p_value"],
        })
    weekly_df = pd.DataFrame(weekly_rows)

    # Customer-clustered interaction tests for novelty decay over Weeks 9-16
    trend_tests = {}
    for col in ["converted", "night_orders", "night_var_margin"]:
        mod = smf.ols(f"{col} ~ is_treat * week_idx", data=panel).fit(
            cov_type="cluster", cov_kwds={"groups": panel["customer_id"]}
        )
        ci = mod.conf_int().loc["is_treat:week_idx"]
        trend_tests[col] = {
            "interaction_slope_per_week": float(mod.params["is_treat:week_idx"]),
            "se": float(mod.bse["is_treat:week_idx"]),
            "ci_low": float(ci[0]),
            "ci_high": float(ci[1]),
            "p_value": float(mod.pvalues["is_treat:week_idx"]),
        }

    # Export parquet and summary JSON
    balance_df.to_parquet(DATA_DIR / "exp_balance.parquet", index=False, compression="zstd")
    city_balance.to_parquet(DATA_DIR / "exp_city_balance.parquet", index=False, compression="zstd")
    effects_df.to_parquet(DATA_DIR / "exp_effects.parquet", index=False, compression="zstd")
    weekly_df.to_parquet(DATA_DIR / "exp_weekly_novelty.parquet", index=False, compression="zstd")

    summary = {
        "srm": srm,
        "city_balance_chi2": float(city_chi2),
        "city_balance_p_value": float(city_p),
        "balance": balance_df.to_dict(orient="records"),
        "city_balance": city_balance.to_dict(orient="records"),
        "effects": effects_df.to_dict(orient="records"),
        "breakeven_order_lift_pct": float(breakeven_lift_pct),
        "total_incremental_var_margin_inr": total_vm_diff_inr,
        "weekly_novelty": weekly_df.to_dict(orient="records"),
        "novelty_trend_tests": trend_tests,
    }
    (DATA_DIR / "stage3_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
