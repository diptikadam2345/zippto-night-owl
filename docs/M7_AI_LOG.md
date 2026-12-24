# M7: AI Usage and Verification Log

Running log of where AI assistance was used, how outputs were independently verified, and specific errors or omissions caught during analysis.

## Format
Each entry records:
- **Stage**: Which stage of the pipeline was affected.
- **Task**: What was generated or checked.
- **Verification method**: How numbers or logic were cross-checked independently.
- **Issue caught (if any)**: Exact mistake, mismatch, or false assumption caught and fixed.

---

## Entries

### 1. Stage 0 - Raw Data Inspection (Duplicate Detection Trap)
- **Task**: Initial schema and duplicate inspection on `dataset/orders.csv`.
- **Verification method**: Checked both exact row duplicates (`df.duplicated()`) and key-level duplicates (`df['order_id'].duplicated()`), then printed non-exact duplicate rows side-by-side.
- **Issue caught**: Exact-row deduplication only catches `1,133` rows, whereas `order_id`-level inspection revealed `2,569` additional cross-system duplicates (`3,702` total duplicate `order_id` rows) where the same order exists in both `legacy_pos` (UTC timestamp, e.g. `Mumbai`) and `app` (IST timestamp `+05:30`, e.g. `mumbai`). Deduplicating solely on full rows would double-count 2,569 orders.

### 2. Stage 1 - Refund Timestamp Attribution and 56-vs-57 Night Trap
- **Task**: Checking post-launch date range (`2026-11-23` rows) and refund attribution (`REFUNDED` rows with `-R` suffix).
- **Verification method**: Linked all `10,005` deduplicated non-test `REFUNDED` rows to their parent `DELIVERED` orders via `base_order_id` and compared `created_at_ist`, `is_night`, and `since_launch` flags.
- **Issue caught**: Every refund row carries a refund-event timestamp hours after the parent order (all `10,005` differ). Filtering refunds by their own `created_at` would misclassify **4,303** refunds between day and night (shifting day-order refunds into 00:00-04:00 IST), misclassify **33** pre-launch orders as post-launch, and falsely imply a 57th night on `2026-11-23` (where all `36` rows are refunds from `2026-11-22` orders). Attaching refunds to parent delivered orders by `base_order_id` fixed all three errors.

### 3. Stage 2 - Hourly Fixed-Cost Allocation and Refund Basis Verification
- **Task**: Computing night unit economics by hour band (`00-01` to `03-04`) and verifying refund impact on `cost_sheet.json` net revenue.
- **Verification method**: Cross-checked DuckDB SQL outputs against independent `pandas` calculations across three refund conventions (gross GMV basis, `net_gmv` 22% basis, and 100% refund write-off) and compared store-night pro-rata allocation (`₹2,300 / store-night orders`) against hourly fixed-cost allocation (`₹575 / store-hour` across all 896 store-nights).
- **Issue caught**: Spreading `₹2,300` pro-rata per order across the night makes every hour band look almost identical (`-₹24.17` to `-₹25.10`), hiding the volume drop-off. Allocating the fixed store cost evenly by operating hour (`₹575/store-hour`, including the 55 empty store-hour slots) reveals that `00-01` (41.85% of night volume) is `+₹3.97/order` positive, whereas `03-04` (10.10% of volume) loses `-₹128.06/order`. Also verified Q1-Q12 and U1-U4 match between DuckDB and `pandas` with zero discrepancies.

### 4. Stage 3 - Order-Level Clustering and Tenure Balance Check
- **Task**: Computing statistical significance and 95% CIs for order-level experiment metrics (AOV, variable margin/order, full CM/order) and verifying baseline randomization balance.
- **Verification method**: Compared naive unclustered order-level Welch t-tests against customer-clustered OLS standard errors (`cov_type='cluster'`), and tested covariate-adjusted OLS (`+ tenure_days + C(city)`) after observing a 2.95-day baseline signup tenure difference (`p = 0.0088`).
- **Issue caught**: Unclustered order-level tests treat repeat orders from the same customer as independent, overstating precision (for full CM/order, naive `p = 6.7e-290` vs customer-clustered `p = 1.2e-203`, widening the 95% CI from `[-25.9, -23.3]` to `[-26.2, -23.0]`). Used customer-clustered SEs for all order-level metrics and verified that adjusting for baseline signup tenure changes the orders/user lift by only `0.0002` (`0.0966` -> `0.0968`).

### 5. Stage 4 - Observational Selection Bias vs. Randomized DiD & Forecast Index Check
- **Task**: Testing whether night orders cannibalized day orders, and generating 4-week Holt damped-trend prediction intervals.
- **Verification method**: Compared the observational DiD (post-launch night buyers vs. day-only buyers) against the randomized experiment DiD (`free_delivery` vs. `control`), and tested `statsmodels` Holt `simulate()` on integer vs. `DatetimeIndex` series.
- **Issue caught**: First, conditioning on post-launch night buyers produces a slightly negative observational DiD (`-0.053` day orders/user, `p = 0.089`) due to post-treatment selection/regression-to-the-mean, whereas the clean randomized DiD shows zero cannibalization (`+0.039` day orders/user, `p = 0.125`; `+₹38.53` day GMV/user, `p = 0.018`)—and even after adding that daytime difference, total post-launch variable margin per user remains negative (`-₹7.75/user`, `p = 0.014`). Second, `statsmodels` `Holt.simulate()` fails with `ValueError` on raw integer week indexes; indexing daily series by `DatetimeIndex(freq='D')` before aggregating simulated paths into 7-day weeks resolved the error cleanly.

### 6. Stage 5–6 - Dashboard Layout QA, Chart Polishing, and PDF Verification
- **Task**: Building `docs/charts/*.png`, compiling `report/Zippto_Night_Owl_Report.pdf` via `scripts/build_report.py`, and verifying `dashboard/app.py` across `AppTest` and a live 1280×800 browser session.
- **Verification method**: Visually inspected all 4 PNG charts, all 7 rendered PDF pages, and all 4 live Streamlit tabs (`https://zippto-night-owl-2345.streamlit.app/`).
- **Issue caught**: First PDF render had clipped table cells, subplot title clipping, a `-0.0%` label in Week 16, and a `+219.99%` lift ratio on a negative control baseline (`-₹11.17`). Live Streamlit inspection at 1280×800 further revealed Plotly parsing `"00-01"`..`"03-04"` as dates, KPI value/delta truncation (`₹95.1...`), clipped chart titles, and horizontal table clipping in Tabs 1–3. Fixed by wrapping PDF table cells in `Paragraph` flowables, adding the M2 All-Night reconciliation row and M1 dimension summary, enforcing Plotly `type="category"` x-axes, tightening KPI delta text and metric font sizing, moving long waterfall components to captions, stacking wide drill-down/halo tables cleanly, and combining forecast PI bounds.
