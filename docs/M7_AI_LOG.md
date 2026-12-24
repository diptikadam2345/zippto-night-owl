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
