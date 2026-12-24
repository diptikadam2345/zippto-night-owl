from pathlib import Path
import json
import duckdb
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
DATASET_DIR = ROOT / "dataset"
OUT_DIR = ROOT / "data_cleaned"

CITY_MAP = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

LAUNCH_TS_IST = pd.Timestamp("2026-09-28 00:00:00")
WEEK1_START_IST = pd.Timestamp("2026-08-03 00:00:00")


def parse_ist_timestamps(df: pd.DataFrame) -> tuple[pd.Series, int]:
    """Convert mixed IST (app) and UTC (legacy_pos) timestamps to naive IST."""
    is_utc = df["source_system"] == "legacy_pos"
    raw_utc_count = int(is_utc.sum())

    # Guard against unexpected Z suffixes outside legacy_pos
    non_legacy_z = int(df.loc[~is_utc, "created_at"].str.endswith("Z").sum())
    legacy_non_z = int((~df.loc[is_utc, "created_at"].str.endswith("Z")).sum())
    if non_legacy_z != 0 or legacy_non_z != 0:
        raise ValueError(f"Unexpected UTC markers: non_legacy_z={non_legacy_z}, legacy_non_z={legacy_non_z}")

    ts_ist = pd.Series(pd.NaT, index=df.index, dtype="datetime64[us]")
    ts_ist.loc[~is_utc] = pd.to_datetime(df.loc[~is_utc, "created_at"], format="%Y-%m-%d %H:%M:%S")
    ts_ist.loc[is_utc] = (
        pd.to_datetime(df.loc[is_utc, "created_at"], utc=True)
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
        .astype("datetime64[us]")
    )
    if ts_ist.isna().any():
        raise ValueError("Unparsed timestamps remain after IST conversion.")
    return ts_ist, raw_utc_count


def normalize_cities(series: pd.Series) -> tuple[pd.Series, dict[str, int]]:
    """Map raw city spelling/whitespace variants to canonical names."""
    raw_counts = series.value_counts().to_dict()
    cleaned = series.str.strip().str.lower().map(CITY_MAP)
    if cleaned.isna().any():
        bad = series[cleaned.isna()].unique().tolist()
        raise ValueError(f"Unmapped city values: {bad}")
    return cleaned, {str(k): int(v) for k, v in raw_counts.items()}


def deduplicate_orders(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Verify normalized business equality on duplicate order_ids and deduplicate deterministically."""
    exact_dup_count = int(df.duplicated().sum())
    total_order_id_dups = int(df["order_id"].duplicated().sum())

    # Breakdown of exact duplicates vs remaining cross-system/spelling duplicates
    exact_mask = df.duplicated(keep="first")
    no_exact = df[~exact_mask]
    cross_mask = no_exact.duplicated(subset=["order_id"], keep="first")

    exact_breakdown = {
        f"{k[0]}|test={k[1]}": int(v)
        for k, v in df[exact_mask].groupby(["status", "is_test"]).size().items()
    }
    cross_breakdown = {
        f"{k[0]}|test={k[1]}": int(v)
        for k, v in no_exact[cross_mask].groupby(["status", "is_test"]).size().items()
    }

    # Verify duplicate order_ids match across all normalized business columns before dropping
    biz_cols = [
        "customer_id", "store_id", "rider_id", "city", "created_at_ist",
        "status", "gmv", "discount", "delivery_fee", "promo_code",
        "promised_minutes", "delivered_minutes", "is_test",
    ]
    dup_subset = df[df["order_id"].duplicated(keep=False)]
    nunq = dup_subset.groupby("order_id")[biz_cols].nunique(dropna=False)
    mismatches = int((nunq > 1).any(axis=1).sum())
    if mismatches != 0:
        raise ValueError(f"Found {mismatches} duplicate order_ids differing on business fields.")

    # Prefer 'app' over 'legacy_pos' and canonical raw city casing as deterministic tie-breaker
    ranked = df.assign(
        _src_rank=(df["source_system"] != "app").astype(int),
        _city_rank=(df["raw_city"] != df["city"]).astype(int),
    ).sort_values(["order_id", "_src_rank", "_city_rank", "created_at"])

    dedup = ranked.drop_duplicates(subset=["order_id"], keep="first").drop(
        columns=["_src_rank", "_city_rank"]
    )

    stats = {
        "raw_rows": int(len(df)),
        "exact_duplicate_rows": exact_dup_count,
        "non_exact_duplicate_order_id_rows": int(cross_mask.sum()),
        "total_duplicate_order_id_rows_removed": total_order_id_dups,
        "rows_after_dedup": int(len(dedup)),
        "exact_dup_breakdown": exact_breakdown,
        "non_exact_dup_breakdown": cross_breakdown,
        "dup_business_field_mismatches": mismatches,
    }
    return dedup.reset_index(drop=True), stats


def assign_hour_band(hour: int) -> str:
    if hour in (0, 1, 2, 3):
        return f"0{hour}-0{hour + 1}"
    return "Day (04-23)"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    orders_raw = pd.read_csv(DATASET_DIR / "orders.csv")
    customers = pd.read_csv(DATASET_DIR / "customers.csv")
    stores = pd.read_csv(DATASET_DIR / "stores.csv")
    riders = pd.read_csv(DATASET_DIR / "riders.csv")
    exp = pd.read_csv(DATASET_DIR / "experiment_assignment.csv")
    rider_cost = pd.read_csv(DATASET_DIR / "cost_rider_by_hour.csv")
    with open(DATASET_DIR / "cost_sheet.json", "r", encoding="utf-8") as f:
        cost_sheet = json.load(f)

    df = orders_raw.copy()
    df["raw_city"] = df["city"]
    df["city"], raw_city_counts = normalize_cities(df["city"])
    df["created_at_ist"], raw_utc_count = parse_ist_timestamps(df)
    city_variant_rows = int((df["raw_city"] != df["city"]).sum())

    dedup, dup_stats = deduplicate_orders(df)

    # Track counts across test and status filters
    test_rows_after_dedup = int(dedup["is_test"].sum())
    test_by_status = {
        str(k): int(v) for k, v in dedup[dedup["is_test"]].groupby("status").size().items()
    }
    non_test = dedup[~dedup["is_test"]].copy()

    status_counts_non_test = {
        str(k): int(v) for k, v in non_test["status"].value_counts().items()
    }

    delivered = non_test[non_test["status"] == "DELIVERED"].copy()
    refunds = non_test[non_test["status"] == "REFUNDED"].copy()
    refunds["base_order_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)

    # Verify every refund maps 1-to-1 to a cleaned delivered order
    if refunds["base_order_id"].duplicated().any():
        raise ValueError("Multiple refund rows found for a single base_order_id.")
    unmatched_refunds = int((~refunds["base_order_id"].isin(delivered["order_id"])).sum())
    if unmatched_refunds != 0:
        raise ValueError(f"Unmatched refund rows: {unmatched_refunds}")

    # Enrich delivered orders with time, cost, store, experiment, and refund columns
    delivered["order_date"] = delivered["created_at_ist"].dt.strftime("%Y-%m-%d")
    delivered["order_hour"] = delivered["created_at_ist"].dt.hour.astype("int32")
    delivered["hour_band"] = delivered["order_hour"].map(assign_hour_band)
    delivered["is_night"] = delivered["order_hour"].isin([0, 1, 2, 3])
    delivered["since_launch"] = delivered["created_at_ist"] >= LAUNCH_TS_IST
    delivered["week_num"] = (((delivered["created_at_ist"] - WEEK1_START_IST).dt.days // 7) + 1).astype("int32")
    delivered["is_on_time"] = delivered["delivered_minutes"] <= delivered["promised_minutes"]

    # Join refunds onto parent delivered orders so refund metrics inherit parent order timing
    refund_lookup = refunds[["base_order_id", "order_id", "created_at_ist", "gmv"]].rename(
        columns={
            "base_order_id": "order_id",
            "order_id": "refund_order_id",
            "created_at_ist": "refund_created_at_ist",
            "gmv": "refund_gmv",
        }
    )
    delivered = delivered.merge(refund_lookup, on="order_id", how="left")
    delivered["is_refunded"] = delivered["refund_gmv"].notna()
    delivered["refund_gmv"] = delivered["refund_gmv"].fillna(0.0)
    delivered["net_gmv"] = delivered["gmv"] + delivered["refund_gmv"]

    # Join dimensions and cost lookup
    delivered = delivered.merge(stores[["store_id", "night_enabled"]], on="store_id", how="left")
    delivered = delivered.merge(exp[["customer_id", "experiment_group"]], on="customer_id", how="left")
    delivered = delivered.merge(
        rider_cost.rename(columns={"hour": "order_hour", "rider_cost_per_order": "rider_cost"}),
        on="order_hour",
        how="left",
    )
    delivered["packaging_cost"] = float(cost_sheet["packaging_cost_per_order"])

    # Verify referential integrity and business invariants
    if delivered[["night_enabled", "experiment_group", "rider_cost"]].isna().any().any():
        raise ValueError("Missing dimension or cost match in cleaned delivered orders.")
    if (delivered["delivered_minutes"].isna()).any() or (delivered["gmv"] <= 0).any():
        raise ValueError("Invalid delivered_minutes or non-positive GMV in delivered orders.")

    # Refund timestamp discrepancy audit vs parent delivered orders
    refunds_linked = refunds.merge(
        delivered[["order_id", "created_at_ist", "is_night", "since_launch", "week_num", "order_date", "order_hour", "hour_band"]],
        left_on="base_order_id",
        right_on="order_id",
        suffixes=("", "_parent"),
    )
    refund_ts_audit = {
        "refund_rows_total": int(len(refunds_linked)),
        "refund_ts_differs_from_parent": int((refunds_linked["created_at_ist"] != refunds_linked["created_at_ist_parent"]).sum()),
        "refund_night_flag_differs_from_parent": int(
            (refunds_linked["created_at_ist"].dt.hour.isin([0, 1, 2, 3]) != refunds_linked["is_night"]).sum()
        ),
        "refund_launch_flag_differs_from_parent": int(
            ((refunds_linked["created_at_ist"] >= LAUNCH_TS_IST) != refunds_linked["since_launch"]).sum()
        ),
        "refund_rows_on_2026_11_23": int((refunds_linked["created_at_ist"] >= pd.Timestamp("2026-11-23 00:00:00")).sum()),
    }

    # Verify post-launch date span for store-nights calendar (including zero-order store-nights)
    post_launch_dates = pd.date_range(
        start=LAUNCH_TS_IST.normalize(),
        end=delivered["created_at_ist"].max().normalize(),
        freq="D",
    )
    night_stores = stores[stores["night_enabled"]].copy()
    calendar = (
        night_stores[["store_id", "city"]]
        .assign(_key=1)
        .merge(pd.DataFrame({"night_date": post_launch_dates.strftime("%Y-%m-%d"), "_key": 1}), on="_key")
        .drop(columns=["_key"])
    )
    night_order_counts = (
        delivered[delivered["since_launch"] & delivered["is_night"]]
        .groupby(["store_id", "order_date"], as_index=False)
        .agg(night_orders=("order_id", "count"))
        .rename(columns={"order_date": "night_date"})
    )
    calendar = calendar.merge(night_order_counts, on=["store_id", "night_date"], how="left")
    calendar["night_orders"] = calendar["night_orders"].fillna(0).astype("int32")
    calendar["night_store_cost"] = float(cost_sheet["night_store_cost_per_store_per_night_inr"])
    calendar["week_num"] = (
        ((pd.to_datetime(calendar["night_date"]) - WEEK1_START_IST).dt.days // 7) + 1
    ).astype("int32")

    customers_clean = customers.merge(exp, on="customer_id", how="left")

    # Select clean final column order for orders_clean
    order_cols = [
        "order_id", "customer_id", "store_id", "rider_id", "city",
        "created_at_ist", "order_date", "order_hour", "hour_band", "is_night",
        "since_launch", "week_num", "source_system", "status",
        "gmv", "discount", "delivery_fee", "promo_code",
        "promised_minutes", "delivered_minutes", "is_on_time",
        "is_refunded", "refund_order_id", "refund_created_at_ist", "refund_gmv", "net_gmv",
        "night_enabled", "experiment_group", "rider_cost", "packaging_cost",
    ]
    orders_clean = delivered[order_cols].sort_values(["created_at_ist", "order_id"]).reset_index(drop=True)

    refund_cols = [
        "order_id", "base_order_id", "customer_id", "store_id", "rider_id", "city",
        "created_at_ist", "gmv", "created_at_ist_parent", "order_date", "order_hour",
        "hour_band", "is_night", "since_launch", "week_num",
    ]
    refunds_clean = refunds_linked[refund_cols].rename(
        columns={"created_at_ist_parent": "parent_created_at_ist"}
    ).sort_values(["parent_created_at_ist", "order_id"]).reset_index(drop=True)

    # Export compressed parquet files (for DuckDB, scripts, and Streamlit Cloud)
    orders_clean.to_parquet(OUT_DIR / "orders_clean.parquet", index=False, compression="zstd")
    refunds_clean.to_parquet(OUT_DIR / "refunds_clean.parquet", index=False, compression="zstd")
    customers_clean.to_parquet(OUT_DIR / "customers_clean.parquet", index=False, compression="zstd")
    stores.to_parquet(OUT_DIR / "stores_clean.parquet", index=False, compression="zstd")
    riders.to_parquet(OUT_DIR / "riders_clean.parquet", index=False, compression="zstd")
    rider_cost.to_parquet(OUT_DIR / "cost_rider_by_hour.parquet", index=False, compression="zstd")
    calendar.to_parquet(OUT_DIR / "store_nights_calendar.parquet", index=False, compression="zstd")

    # Build local DuckDB database from cleaned tables
    db_path = OUT_DIR / "zippto.duckdb"
    if db_path.exists():
        db_path.unlink()
    con = duckdb.connect(str(db_path))
    for tbl in [
        "orders_clean", "refunds_clean", "customers_clean",
        "stores_clean", "riders_clean", "cost_rider_by_hour", "store_nights_calendar",
    ]:
        pq = (OUT_DIR / f"{tbl}.parquet").as_posix()
        con.execute(f"CREATE TABLE {tbl} AS SELECT * FROM read_parquet('{pq}');")
    con.execute(
        "CREATE TABLE cost_sheet AS SELECT "
        f"{float(cost_sheet['gross_margin_on_goods'])} AS gross_margin_on_goods, "
        f"{float(cost_sheet['packaging_cost_per_order'])} AS packaging_cost_per_order, "
        f"{float(cost_sheet['night_store_cost_per_store_per_night_inr'])} AS night_store_cost_per_store_per_night_inr;"
    )
    con.close()

    # Summarize audit metrics
    audit = {
        "raw_orders_rows": int(len(orders_raw)),
        "raw_utc_rows_legacy_pos": raw_utc_count,
        "raw_ist_rows_app": int(len(orders_raw) - raw_utc_count),
        "city_variant_rows_fixed": city_variant_rows,
        "raw_city_counts": raw_city_counts,
        "deduplication": dup_stats,
        "test_rows_removed_after_dedup": test_rows_after_dedup,
        "test_rows_removed_by_status": test_by_status,
        "non_test_dedup_rows": int(len(non_test)),
        "non_test_status_counts": status_counts_non_test,
        "orders_clean_rows": int(len(orders_clean)),
        "refunds_clean_rows": int(len(refunds_clean)),
        "ist_min_delivered": str(orders_clean["created_at_ist"].min()),
        "ist_max_delivered": str(orders_clean["created_at_ist"].max()),
        "post_launch_nights": int(len(post_launch_dates)),
        "night_enabled_stores": int(len(night_stores)),
        "total_store_nights": int(len(calendar)),
        "zero_order_store_nights": int((calendar["night_orders"] == 0).sum()),
        "post_launch_delivered_orders": int(orders_clean["since_launch"].sum()),
        "post_launch_night_orders": int((orders_clean["since_launch"] & orders_clean["is_night"]).sum()),
        "post_launch_day_orders": int((orders_clean["since_launch"] & (~orders_clean["is_night"])).sum()),
        "refund_timestamp_audit": refund_ts_audit,
        "customers_rows": int(len(customers_clean)),
        "stores_rows": int(len(stores)),
        "riders_rows": int(len(riders)),
    }
    with open(OUT_DIR / "audit_summary.json", "w", encoding="utf-8") as f:
        json.dump(audit, f, indent=2)

    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
