# Changelog

All notable project changes are logged here by stage.

## Stage 0 - Project Setup (2026-12-24)
- Created `.gitignore` ignoring raw CSVs (`dataset/*.csv`), local DuckDB files (`*.duckdb`), `.venv/`, caches, and OS/IDE artifacts while allowing `data_cleaned/*.parquet` to be tracked for Streamlit Community Cloud.
- Created `requirements.txt` with core analytical, statistical, dashboard, and PDF reporting dependencies.
- Created Python `.venv` using `uv` and installed project dependencies.
- Initialized `docs/CHANGELOG.md` and `docs/M7_AI_LOG.md`.
- Initialized Git repository on `main` (`chore: stage 0 project setup, gitignore, and docs`).

## Stage 1 - Data Cleaning and Audit (2026-12-24)
- Added `scripts/01_cleaning.py` to normalize cities, convert `legacy_pos` UTC timestamps to naive `Asia/Kolkata`, verify field equality and deduplicate by `order_id`, exclude test and cancelled rows, link `-R` refunds to parent delivered orders, and build the 896-row `store_nights_calendar`.
- Exported compressed `.parquet` tables to `data_cleaned/` and built local `data_cleaned/zippto.duckdb`.
- Created `docs/DATA_AUDIT.md` (M1) with full row reconciliation (`340,249` raw -> `316,981` cleaned delivered) and updated `docs/M7_AI_LOG.md`.

## Stage 2 - SQL Queries, 12 Business Questions, and Unit Economics (2026-12-24)
- Created `sql/00_schema_and_views.sql`, `sql/12_questions.sql`, and `sql/unit_economics.sql` for DuckDB.
- Created `scripts/02_unit_economics_and_12q.py` to execute all SQL files directly in DuckDB and cross-verify every metric independently in `pandas` (zero mismatches).
- Exported `data_cleaned/ue_segment.parquet`, `ue_hour_band.parquet`, `ue_city.parquet`, `ue_city_hour_band.parquet`, and `stage2_summary.json`.
- Created `docs/ANSWERS_12Q.md` (M2 + M3) documenting exact answers, SQL queries, refund accounting sensitivity, and pro-rata vs hourly-fixed store-cost waterfalls.
