# M1: Data Quality Audit

Audit of `dataset/orders.csv` and dimension tables processed by [01_cleaning.py](file:///D:/Zippto%20Night%20Owl/scripts/01_cleaning.py).

## 1. Row Reconciliation Summary

| Step | Rows Removed | Rows Remaining | Notes |
|---|---:|---:|---|
| Raw `dataset/orders.csv` | — | 340,249 | All 16 weeks (2026-08-03 to 2026-11-23 IST) |
| Remove exact duplicate rows | 1,133 | 339,116 | Identical across all 15 raw columns |
| Remove non-exact duplicate `order_id` rows | 2,569 | 336,547 | Same `order_id`, identical business fields after IST & city fix |
| Remove test orders (`is_test = True`) | 900 | 335,647 | 870 `DELIVERED`, 30 `CANCELLED` (0 `REFUNDED`) |
| Separate `REFUNDED` rows (`-R` suffix) | 10,005 | 325,642 | Stored in `refunds_clean` and linked 1-to-1 onto `orders_clean` |
| Remove `CANCELLED` orders | 8,661 | 316,981 | 3,724 pre-launch; 4,937 post-launch (3,684 day, 1,253 night) |
| **Final `orders_clean` (`DELIVERED`)** | — | **316,981** | **143,255 pre-launch (W1-W8); 173,726 post-launch (W9-W16)** |

Check sum: `316,981 + 10,005 + 8,661 + 900 + 3,702 = 340,249`.

---

## 2. Detailed Issues Found and Fixes Applied

### Issue 1: Mixed UTC and IST Timestamps (Q11)
- **Finding**: `orders.csv` mixes local IST timestamps (`source_system = 'app'`, format `YYYY-MM-DD HH:MM:SS`) with UTC timestamps (`source_system = 'legacy_pos'`, ISO-8601 ending in `Z`).
- **Count**: **102,224** raw rows stamped in UTC (`legacy_pos`); **238,025** raw rows in IST (`app`). Zero `app` rows ended in `Z`, and zero `legacy_pos` rows lacked `Z`.
- **Fix**: Converted `legacy_pos` timestamps from UTC to naive `Asia/Kolkata` (+05:30) *before* deduplication and *before* tagging `is_night` (`order_hour IN (0, 1, 2, 3)`) or `since_launch` (`>= 2026-09-28 00:00:00 IST`).
- **Boundary check**: After conversion, cleaned delivered orders span `2026-08-03 06:00:31` to `2026-11-22 23:59:33` IST. Exactly 1 order occurred at `00:00:00` (night) and 0 occurred at `04:00:00`. Zero night orders occurred before `2026-09-28`, and zero post-launch night orders came from non-night-enabled stores.

### Issue 2: Duplicate Order Rows (Q10)
- **Finding**:
  - **1,133** exact duplicate rows across all 15 raw columns (`1,048` non-test `DELIVERED`, `5` test `DELIVERED`, `37` non-test `CANCELLED`, `1` test `CANCELLED`, `42` `REFUNDED`).
  - **2,569** non-exact duplicate `order_id` rows (`2,413` non-test `DELIVERED`, `11` test `DELIVERED`, `64` non-test `CANCELLED`, `81` `REFUNDED`). Pair breakdown: `1,547` `app + legacy_pos`, `892` `app + app`, and `130` `legacy_pos + legacy_pos`.
  - **Total duplicate `order_id` rows removed**: **3,702** (including **123** `-R` refund duplicates: `42` exact + `81` non-exact).
- **Verification**: After normalizing `city` and converting `created_at` to IST, `0` duplicate `order_id` pairs differed on any business column (`customer_id`, `store_id`, `rider_id`, `city`, `created_at_ist`, `status`, `gmv`, `discount`, `delivery_fee`, `promo_code`, `promised_minutes`, `delivered_minutes`, `is_test`).
- **Tie-breaker rule**: Sort by `order_id`, prefer `source_system = 'app'` over `'legacy_pos'`, prefer canonical raw `city` spelling, then keep the first row per `order_id`.

### Issue 3: City Spelling and Whitespace Variants
- **Finding**: **102,359** raw rows used non-canonical city strings, including trailing whitespace:
  - Bengaluru (`80,300` clean): `bengaluru ` (`11,624`), `Bangalore` (`11,578`), `BLR` (`11,501`)
  - Mumbai (`72,839` clean): `Bombay` (`15,687`), `mumbai` (`15,577`)
  - Gurugram (`42,640` clean): `Gurgaon` (`9,228`), `gurugram` (`9,088`)
  - Hyderabad (`42,111` clean): `hyderabad ` (`9,041`), `Hyd` (`9,035`)
- **Fix**: Stripped whitespace, lowercased, and mapped to `Bengaluru`, `Mumbai`, `Gurugram`, `Hyderabad`. Verified `0` unmapped cities and `0` mismatches against `stores.csv`, `riders.csv`, and `customers.csv`.

### Issue 4: Test Orders (`is_test = True`)
- **Finding**: `917` raw rows (`900` after deduplication: `870` `DELIVERED`, `30` `CANCELLED`). These were also the exact `917` raw rows whose `customer_id` did not exist in `customers.csv`.
- **Fix**: Excluded all `is_test = True` rows before business analysis.

### Issue 5: Separate Negative Refund Rows (`status = 'REFUNDED'`)
- **Finding**: `10,005` unique non-test `REFUNDED` rows (after removing `123` duplicates) have `order_id` ending in `-R`, negative `gmv` (`-3166.67` to `-24.55`), `discount = 0`, `delivery_fee = 0`, and `delivered_minutes = NULL`. Every row maps 1-to-1 to a cleaned `DELIVERED` order (`0` unmatched, `0` multiple refunds per order, `0` refunds exceeding parent `gmv`; `66` full refunds and `9,939` partial refunds).
- **Timestamp trap**: Every refund row's own `created_at_ist` is stamped hours after its parent order (10,005 of 10,005 differ):
  - **4,303** refund rows fall into a different `day`/`night` bucket than their parent order (for example, a day order placed at 19:50 refunded at 01:50).
  - **33** pre-launch orders have refund timestamps on or after `2026-09-28 00:00:00`.
  - All **36** rows on `2026-11-23` (`00:00–05:03` IST) are `REFUNDED` rows whose parent orders were delivered on `2026-11-22`.
- **Fix**: Linked each refund row to its parent `DELIVERED` order via `base_order_id` so net GMV and refund rate inherit the parent order's `created_at_ist`, `is_night`, `since_launch`, and `week_num`.

### Issue 6: Cancelled Orders & Post-Launch Store-Nights
- **Cancelled orders**: `8,661` unique non-test `CANCELLED` rows (`delivered_minutes = NULL`), excluded from delivered-order metrics.
- **Store-nights calendar**: Post-launch delivered orders run from `2026-09-28` through `2026-11-22` (**56 nights** across **16** `night_enabled` stores = **896** store-nights). All 896 store-nights recorded at least 10 orders (min `10`, max `66`, mean `32.75`), while at the granular `(store_id, night_date, hour_band)` level, `55` of `3,584` slots had 0 orders. A full `store_nights_calendar` table is persisted so fixed store costs (`₹2,300/store/night`) are never undercounted.

---

## 3. Cleaned Output Tables (`data_cleaned/`)

| Table / File | Rows | Size | Purpose |
|---|---:|---:|---|
| `orders_clean.parquet` | 316,981 | 7.20 MB | Delivered non-test orders with IST fields, refunds, and costs |
| `refunds_clean.parquet` | 10,005 | 0.38 MB | Deduplicated refund rows linked to parent order timing |
| `customers_clean.parquet` | 42,000 | 0.16 MB | Customers joined with `experiment_assignment.csv` |
| `stores_clean.parquet` | 28 | <0.01 MB | Store dimension with `night_enabled` flag |
| `riders_clean.parquet` | 240 | <0.01 MB | Rider dimension |
| `cost_rider_by_hour.parquet` | 24 | <0.01 MB | Hourly rider payout schedule |
| `store_nights_calendar.parquet` | 896 | <0.01 MB | Full 16-store x 56-night grid for fixed store cost |
| `zippto.duckdb` | — | 11.81 MB | Local DuckDB analytical database (gitignored) |
