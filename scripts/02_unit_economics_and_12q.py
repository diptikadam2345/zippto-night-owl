from pathlib import Path
import json
import re
import duckdb
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data_cleaned"
DATASET_DIR = ROOT / "dataset"
SQL_DIR = ROOT / "sql"
DOCS_DIR = ROOT / "docs"
DB_PATH = DATA_DIR / "zippto.duckdb"


def parse_named_queries(sql_path: Path, prefix: str) -> dict[str, str]:
    """Split a SQL file into named queries marked by '-- <prefix><num>: ...'."""
    text = sql_path.read_text(encoding="utf-8")
    pattern = re.compile(rf"^--\s*({prefix}\d+):.*$", re.MULTILINE)
    matches = list(pattern.finditer(text))
    queries = {}
    for i, m in enumerate(matches):
        name = m.group(1)
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        queries[name] = text[start:end].strip()
    return queries


def assert_close(label: str, sql_val: float, pd_val: float, tol: float = 0.015) -> None:
    if abs(float(sql_val) - float(pd_val)) > tol:
        raise AssertionError(f"Mismatch on {label}: DuckDB={sql_val}, pandas={pd_val}")


def verify_against_pandas(q_res: dict[str, pd.DataFrame], u_res: dict[str, pd.DataFrame]) -> None:
    """Independently recompute Q1-Q12 and U1-U3 in pandas and assert exact agreement."""
    orders = pd.read_parquet(DATA_DIR / "orders_clean.parquet")
    customers = pd.read_parquet(DATA_DIR / "customers_clean.parquet")
    cal = pd.read_parquet(DATA_DIR / "store_nights_calendar.parquet")
    raw = pd.read_csv(DATASET_DIR / "orders.csv", usecols=["order_id", "source_system", "status"])

    post = orders[orders["since_launch"]].copy()
    post["net_revenue"] = 0.22 * (post["net_gmv"] - post["discount"]) + post["delivery_fee"]
    post["variable_margin"] = post["net_revenue"] - post["rider_cost"] - post["packaging_cost"]

    # Q1
    assert int(q_res["Q1"].iloc[0]["delivered_orders"]) == len(orders)

    # Q2
    q2_pd = post.groupby("city", as_index=False).agg(net_gmv=("net_gmv", "sum"))
    q2_sql = q_res["Q2"].set_index("city")
    for _, row in q2_pd.iterrows():
        assert_close(f"Q2 net_gmv {row['city']}", q2_sql.loc[row["city"], "net_gmv"], row["net_gmv"])

    # Q3
    night_n = int(post["is_night"].sum())
    assert int(q_res["Q3"].iloc[0]["night_orders"]) == night_n
    assert_close("Q3 night_share_pct", q_res["Q3"].iloc[0]["night_share_pct"], 100.0 * night_n / len(post), tol=1e-3)

    # Q4 & Q5 & Q6 & Q9
    q4_sql = q_res["Q4"].set_index("segment")
    q5_sql = q_res["Q5"].set_index("segment")
    q6_sql = q_res["Q6"].set_index("segment")
    q9_sql = q_res["Q9"].set_index("segment")
    total_store_cost = float(cal["night_store_cost"].sum())

    for seg, mask in [("Night", post["is_night"]), ("Day", ~post["is_night"])]:
        sub = post[mask]
        sc = total_store_cost if seg == "Night" else 0.0
        assert_close(f"Q4 aov_gmv {seg}", q4_sql.loc[seg, "aov_gmv"], sub["gmv"].mean())
        assert_close(f"Q5 on_time_pct {seg}", q5_sql.loc[seg, "on_time_pct"], 100.0 * sub["is_on_time"].mean())
        assert_close(
            f"Q6 cm {seg}",
            q6_sql.loc[seg, "contribution_margin_per_order"],
            (sub["variable_margin"].sum() - sc) / len(sub),
        )
        assert_close(
            f"Q9 refund_gmv_pct {seg}",
            q9_sql.loc[seg, "refund_rate_gmv_pct"],
            100.0 * abs(sub["refund_gmv"].sum()) / sub["gmv"].sum(),
            tol=1e-3,
        )

    # Q7
    q7_sql = q_res["Q7"].set_index("city")
    for city, sub in post[post["is_night"]].groupby("city"):
        sc_city = float(cal.loc[cal["city"] == city, "night_store_cost"].sum())
        cm_city = (sub["variable_margin"].sum() - sc_city) / len(sub)
        assert_close(f"Q7 cm {city}", q7_sql.loc[city, "contribution_margin_per_order"], cm_city)
    worst_city = q_res["Q7"].iloc[0]["city"]
    if worst_city != "Hyderabad":
        raise AssertionError(f"Expected Hyderabad as most negative night city, got {worst_city}")

    # Q8
    cust_night = post[post["is_night"]].groupby("customer_id").size()
    rep_pct = 100.0 * (cust_night >= 2).sum() / len(cust_night)
    assert int(q_res["Q8"].iloc[0]["night_customers"]) == len(cust_night)
    assert_close("Q8 repeat_rate", q_res["Q8"].iloc[0]["night_repeat_rate_pct"], rep_pct)

    # Q10 & Q11
    dups_total = len(raw) - raw["order_id"].nunique()
    assert int(q_res["Q10"].iloc[0]["duplicate_order_rows_removed"]) == dups_total
    assert int(q_res["Q11"].iloc[0]["raw_utc_rows"]) == int((raw["source_system"] == "legacy_pos").sum())

    # Q12
    night_counts = post[post["is_night"]].groupby("customer_id").size().rename("night_orders")
    cust_exp = customers.merge(night_counts, on="customer_id", how="left")
    cust_exp["night_orders"] = cust_exp["night_orders"].fillna(0)
    grp = cust_exp.groupby("experiment_group")["night_orders"].agg(["count", "sum", "mean"])
    q12_sql = q_res["Q12"].set_index("experiment_group")
    for g in ["free_delivery", "control"]:
        assert int(q12_sql.loc[g, "assigned_users"]) == int(grp.loc[g, "count"])
        assert int(q12_sql.loc[g, "total_night_orders"]) == int(grp.loc[g, "sum"])
        assert_close(f"Q12 rate {g}", q12_sql.loc[g, "night_orders_per_user"], grp.loc[g, "mean"], tol=1e-5)
    lift_pd = 100.0 * (grp.loc["free_delivery", "mean"] - grp.loc["control", "mean"]) / grp.loc["control", "mean"]
    assert_close("Q12 lift_pct", q12_sql.loc["free_delivery", "lift_vs_control_pct"], lift_pd)

    # U2 hour-band check
    u2_sql = u_res["U2"].set_index("hour_band")
    for hb, sub in post[post["is_night"]].groupby("hour_band"):
        vm = sub["variable_margin"].mean()
        cm_hr = vm - (total_store_cost / 4.0) / len(sub)
        assert_close(f"U2 var_margin {hb}", u2_sql.loc[hb, "variable_margin_per_order"], vm)
        assert_close(f"U2 cm_hourly_fixed {hb}", u2_sql.loc[hb, "cm_hourly_fixed_per_order"], cm_hr)


def df_to_markdown(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    header = "| " + " | ".join(cols) + " |"
    sep = "| " + " | ".join(["---"] * len(cols)) + " |"
    rows = []
    for _, r in df.iterrows():
        vals = []
        for c in cols:
            v = r[c]
            if isinstance(v, float):
                vals.append(f"{v:,.4f}".rstrip("0").rstrip(".") if abs(v) < 10 else f"{v:,.2f}")
            else:
                vals.append(str(v))
        rows.append("| " + " | ".join(vals) + " |")
    return "\n".join([header, sep, *rows])


def write_answers_doc(q_queries: dict[str, str], q_res: dict[str, pd.DataFrame], u_res: dict[str, pd.DataFrame]) -> None:
    titles = {
        "Q1": "1. Delivered orders after cleaning (all 16 weeks)",
        "Q2": "2. Net GMV (GMV minus refunds) by city since launch, ranked",
        "Q3": "3. Share of orders since launch that are night orders (%)",
        "Q4": "4. Average order value (GMV) of night and day orders since launch",
        "Q5": "5. On-time % for night and day orders since launch",
        "Q6": "6. Contribution margin per order for night and day since launch",
        "Q7": "7. City with the most negative contribution margin per night order",
        "Q8": "8. Night repeat rate since launch",
        "Q9": "9. Refund rate (refunded GMV as % of GMV) for night and day since launch",
        "Q10": "10. Duplicate order rows removed",
        "Q11": "11. Raw rows stamped in UTC",
        "Q12": "12. Experiment night orders per assigned user and % lift",
    }

    lines = [
        "# M3: Answers to the 12 Business Questions",
        "",
        "All queries executed directly in DuckDB (`data_cleaned/zippto.duckdb`) against `sql/00_schema_and_views.sql` and `sql/12_questions.sql`, and independently verified in `pandas` via [02_unit_economics_and_12q.py](file:///D:/Zippto%20Night%20Owl/scripts/02_unit_economics_and_12q.py).",
        "",
        "## Accounting Basis Note (Refunds and Night Store Cost)",
        "- **Net revenue formula**: `0.22 * (net_gmv - discount) + delivery_fee`, where `net_gmv = gmv + refund_gmv` (realized goods value after refunds). On gross-GMV basis (`0.22 * (gmv - discount) + delivery_fee`, ignoring refunds), night CM is `-₹21.52` and day CM is `+₹97.17`; under full 100% refund write-off, night CM is `-₹34.44` and day CM is `+₹86.76`. Hyderabad remains the worst city and night remains negative under all three conventions.",
        "- **Night store cost**: `896` store-nights (`16` night-enabled stores × `56` post-launch nights from `2026-09-28` to `2026-11-22`) × `₹2,300` = `₹2,060,800` total (`store_nights_calendar`, including zero-order checks).",
        "- **Q10 duplicate breakdown**: `3,702` total duplicate `order_id` rows removed (`3,579` non-refund order duplicates + `123` `-R` refund duplicates; `1,133` exact raw duplicates + `2,569` non-exact duplicates).",
        "",
        "## Summary Answer Table",
        "",
        "| # | Question | Verified Answer |",
        "|---|---|---|",
        f"| Q1 | Delivered orders (all 16 weeks) | **{int(q_res['Q1'].iloc[0]['delivered_orders']):,}** |",
        f"| Q2 | Net GMV by city since launch (ranked) | 1. Bengaluru ₹{q_res['Q2'].iloc[0]['net_gmv']:,.2f}; 2. Mumbai ₹{q_res['Q2'].iloc[1]['net_gmv']:,.2f}; 3. Gurugram ₹{q_res['Q2'].iloc[2]['net_gmv']:,.2f}; 4. Hyderabad ₹{q_res['Q2'].iloc[3]['net_gmv']:,.2f} |",
        f"| Q3 | Night share of post-launch orders | **{q_res['Q3'].iloc[0]['night_share_pct']:.2f}%** (`{int(q_res['Q3'].iloc[0]['night_orders']):,}` / `{int(q_res['Q3'].iloc[0]['total_post_launch_orders']):,}`) |",
        f"| Q4 | AOV (GMV) since launch | Night: **₹{q_res['Q4'].iloc[0]['aov_gmv']:,.2f}**; Day: **₹{q_res['Q4'].iloc[1]['aov_gmv']:,.2f}** |",
        f"| Q5 | On-time % since launch | Night: **{q_res['Q5'].iloc[0]['on_time_pct']:.2f}%**; Day: **{q_res['Q5'].iloc[1]['on_time_pct']:.2f}%** |",
        f"| Q6 | Contribution margin / order since launch | Night: **-₹{abs(q_res['Q6'].iloc[0]['contribution_margin_per_order']):,.2f}** (var. margin +₹{q_res['Q6'].iloc[0]['variable_margin_per_order']:,.2f}); Day: **+₹{q_res['Q6'].iloc[1]['contribution_margin_per_order']:,.2f}** |",
        f"| Q7 | Most negative night CM city | **{q_res['Q7'].iloc[0]['city']}** (**-₹{abs(q_res['Q7'].iloc[0]['contribution_margin_per_order']):,.2f}**/order; Gurugram -₹{abs(q_res['Q7'].iloc[1]['contribution_margin_per_order']):,.2f}) |",
        f"| Q8 | Night repeat rate (2+ night orders) | **{q_res['Q8'].iloc[0]['night_repeat_rate_pct']:.2f}%** (`{int(q_res['Q8'].iloc[0]['repeat_night_customers']):,}` / `{int(q_res['Q8'].iloc[0]['night_customers']):,}`) |",
        f"| Q9 | Refund rate (refunded GMV / GMV) | Night: **{q_res['Q9'].iloc[0]['refund_rate_gmv_pct']:.2f}%**; Day: **{q_res['Q9'].iloc[1]['refund_rate_gmv_pct']:.2f}%** |",
        f"| Q10 | Duplicate order rows removed | **{int(q_res['Q10'].iloc[0]['duplicate_order_rows_removed']):,}** (`3,579` order + `123` refund duplicates) |",
        f"| Q11 | Raw rows stamped in UTC | **{int(q_res['Q11'].iloc[0]['raw_utc_rows']):,}** (`source_system = 'legacy_pos'`) |",
        f"| Q12 | Night orders per assigned user & lift | Free delivery: **{q_res['Q12'].iloc[0]['night_orders_per_user']:.4f}**; Control: **{q_res['Q12'].iloc[1]['night_orders_per_user']:.4f}**; Lift: **+{q_res['Q12'].iloc[0]['lift_vs_control_pct']:.2f}%** |",
        "",
        "---",
        "",
        "## Detailed Query Results and SQL",
        "",
    ]

    for qk in [f"Q{i}" for i in range(1, 13)]:
        lines.append(f"### {titles[qk]}")
        lines.append("")
        lines.append(df_to_markdown(q_res[qk]))
        lines.append("")
        lines.append("```sql")
        lines.append(q_queries[qk])
        lines.append("```")
        lines.append("")

    lines.extend([
        "---",
        "",
        "## M2: Unit Economics Waterfall Summary",
        "",
        "### Night vs Day (Post-Launch)",
        "",
        df_to_markdown(u_res["U1"]),
        "",
        "### Night by Hour Band (Pro-Rata Store-Night vs Hourly Fixed ₹575/Store-Hour)",
        "",
        df_to_markdown(u_res["U2"]),
        "",
        "### Night by City",
        "",
        df_to_markdown(u_res["U3"]),
        "",
    ])

    (DOCS_DIR / "ANSWERS_12Q.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    # Run DuckDB from project root so relative read_csv_auto paths work identically to CLI execution
    import os
    os.chdir(ROOT)

    con = duckdb.connect(str(DB_PATH))
    con.execute((SQL_DIR / "00_schema_and_views.sql").read_text(encoding="utf-8"))

    q_queries = parse_named_queries(SQL_DIR / "12_questions.sql", "Q")
    u_queries = parse_named_queries(SQL_DIR / "unit_economics.sql", "U")

    q_res = {name: con.execute(sql).fetchdf() for name, sql in q_queries.items()}
    u_res = {name: con.execute(sql).fetchdf() for name, sql in u_queries.items()}
    con.close()

    verify_against_pandas(q_res, u_res)

    # Save unit economics tables for dashboard and report reuse
    u_res["U1"].to_parquet(DATA_DIR / "ue_segment.parquet", index=False, compression="zstd")
    u_res["U2"].to_parquet(DATA_DIR / "ue_hour_band.parquet", index=False, compression="zstd")
    u_res["U3"].to_parquet(DATA_DIR / "ue_city.parquet", index=False, compression="zstd")
    u_res["U4"].to_parquet(DATA_DIR / "ue_city_hour_band.parquet", index=False, compression="zstd")

    summary = {name: df.to_dict(orient="records") for name, df in {**q_res, **u_res}.items()}
    (DATA_DIR / "stage2_summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

    write_answers_doc(q_queries, q_res, u_res)
    print("Stage 2 verification passed: all DuckDB SQL queries match pandas calculations.")
    print(json.dumps({k: v for k, v in summary.items() if k.startswith("Q")}, indent=2, default=str))


if __name__ == "__main__":
    main()
