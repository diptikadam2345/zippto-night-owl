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
