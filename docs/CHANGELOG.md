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

## Stage 3 - Experiment Readout and Novelty Analysis (2026-12-24)
- Created `scripts/03_experiment_analysis.py` covering SRM chi-square test, pre-launch baseline balance (Weeks 1-8), treatment effects across conversion, frequency, AOV, variable margin, and full CM (with two-proportion z, Welch t-tests, and customer-clustered OLS SEs), and Week 9-16 weekly novelty decay tests.
- Exported `data_cleaned/exp_balance.parquet`, `exp_city_balance.parquet`, `exp_effects.parquet`, `exp_weekly_novelty.parquet`, and `stage3_summary.json`.
- Verified covariate adjustment for signup tenure and city leaves treatment estimates unchanged (`+0.0966` vs `+0.0968` orders/user; `-₹12.73` vs `-₹12.73` var. margin/user).
- Updated `docs/M7_AI_LOG.md`.

## Stage 4 - Bonus Halo/Cannibalization and 4-Week Demand Forecast (2026-12-24)
- Created `scripts/04_bonus_analysis.py` running randomized day-order halo/cannibalization checks (post-launch Welch t-tests and W1-W8 vs W9-W16 Difference-in-Differences), an observational night-buyer vs day-only DiD comparison, and 4-week (W17-W20) damped-trend Holt demand forecasts overall, by city, and under free-delivery removal.
- Exported `data_cleaned/bonus_halo_experimental.parquet`, `bonus_halo_observational.parquet`, `bonus_night_history.parquet`, `bonus_night_forecast.parquet`, and `stage4_summary.json`.
- Updated `docs/M7_AI_LOG.md`.

## Stage 5 - Interactive Streamlit Dashboard (2026-12-24)
- Created `.streamlit/config.toml` (clean light theme) and `dashboard/app.py` loading exclusively from `data_cleaned/*.parquet` via relative paths and `@st.cache_data` for zero-login Streamlit Community Cloud deployment.
- Implemented sidebar filters (Period, City, Hour Band, Week, Experiment Group), 6 M5 KPI cards, Unit Economics & City x Hour-Band drill-down + Store-Night utilization, Experiment & Novelty decay charts, Halo/Cannibalization + 4-week Forecast fan chart, and a zero-API-key DuckDB "Ask the Data" tab.
- Verified with `streamlit.testing.v1.AppTest` across default and Night-only filter states (0 exceptions) and verified all 8 Ask-the-Data SQL presets.

## Stage 6 - Charts, PDF Report, 1-Page CFO Memo, and README (2026-12-24)
- Created `scripts/build_report.py` generating 4 matplotlib PNG charts in `docs/charts/` and compiling the 7-page `report/Zippto_Night_Owl_Report.pdf` using bundled `DejaVuSans` TTF fonts for clean `₹` rendering.
- Enforced strict 1-page CFO Memo on Page 1 via `MemoTrackerDoc` (verified PageBreak lands on Page 1), followed by M1 Data Quality, M2 Unit Economics, M3 12 Questions, M4 Experiment Readout, Bonus Halo & Forecast, and M7 AI Judgment.
- Visually inspected all 4 charts and 7 PDF pages to fix table wrapping, title margins, and negative-base lift display.
- Created root `README.md` with project summary, structure, local reproduction steps, and deployment link placeholders.
- Updated `docs/M7_AI_LOG.md`.

## Post-Stage 6 QA Polish (2026-12-24)
- Fixed Plotly heatmap x-axis parsing `"00-01"`..`"03-04"` as dates in `dashboard/app.py` by enforcing `type="category"` with explicit `categoryarray` ordering.
- Standardized `<1e-100` p-value formatting and `"—"` Lift % on negative baselines in both `dashboard/app.py` (Tab 2) and `scripts/build_report.py` (Page 5 M4 table).
- Renamed and rounded Tab 3 Halo & Forecast table columns (`Forecast Orders`, `80%/95% PI`, `User Segment`, `Period`, 2-decimal rates/currency).
- Re-verified `streamlit.testing.v1.AppTest` (0 exceptions) and regenerated `report/Zippto_Night_Owl_Report.pdf`.

## Final Submission Audit & Polish (2026-12-25)
- **PDF (`scripts/build_report.py` -> `report/Zippto_Night_Owl_Report.pdf`)**: Tightened Page 1 `SCOPE:` header width so it stays on one line and clarified Hyderabad/Gurugram pause net vs. fixed-cost savings (`-₹557k` net CM / `₹1.03M` overhead); added cleaned dimension/calendar table on Page 2 and comma formatting on `3,579`; added bold `All Night (Total)` reconciliation row on Page 3; widened Q-table SQL column and formatted Q2 Net GMV to 2 decimals on Page 4; added `Day orders/user` and `Day VM/user` DiD rows with consistent `₹` CI formatting on Page 6; added Stage 5–6 QA entry on Page 7.
- **Dashboard (`dashboard/app.py`)**: Prevented 1280×800 KPI card/delta truncation via concise deltas and compact metric sizing; moved long waterfall breakdown to caption and Store ID axis label; placed chart legends below plots and shortened titles to prevent right-edge clipping; stacked City × Hour-Band and Halo tables vertically and combined 80%/95% PI bounds so tables no longer clip horizontally; fixed `"worst store"` routing in Tab 4 and unified `₹` symbols.
- **Git & Repo**: Ignored `dataset/` cleanly in `.gitignore` and added macOS/Linux `.venv/bin/` note in `README.md`.
