# Zippto Night Owl: Unit Economics & Experiment Analysis

**Submission Links (Public / No Login Required)**
- **Live Dashboard (Streamlit Community Cloud)**: https://zippto-night-owl-2345.streamlit.app/
- **Public Report & 1-Page CFO Memo (PDF / Google Doc)**: https://drive.google.com/drive/folders/1BIJnbKjcundHOUvauZ0szi7N_WwBkUsx

---

## Decision Summary

Zippto should **modify** night operations rather than expand or fully shut down:
1. **End free night delivery immediately**: Waiving the ₹25 delivery fee lifted night orders per assigned user by `+14.85%` (`0.7467` vs. `0.6501`, `p = 1.66e-10`), far short of the `+71.75%` break-even lift needed, losing `-₹12.73/user` (`-₹261,130` total). Order lift decayed from `+36.57%` in Week 9 to `-0.03%` (`p = 0.994`) by Week 16.
2. **Cut 02:00–04:00 IST hours and trim Hyderabad & Gurugram night stores**: Night orders earn `+₹45.87/order` variable margin but lose `-₹24.36/order` (`-₹714,893` total) after `₹2,060,800` in night store overhead (`896` store-nights × `₹2,300`). On an hourly fixed-cost basis (`₹575/store-hour`), `00:00–01:00 IST` breaks even (`+₹3.97/order`), while `03:00–04:00 IST` loses `-₹128.06/order`. Bengaluru (`-₹4.69/order`) and Mumbai (`-₹12.34/order`) carry twice the order density of Gurugram (`-₹53.49`) and Hyderabad (`-₹54.67`).

---

## Key Verified Metrics

| Metric | Value | Source |
|---|---:|---|
| Cleaned delivered orders (16 weeks) | 316,981 | `docs/DATA_AUDIT.md` |
| Duplicate order_id rows removed | 3,702 | `1,133` exact + `2,569` cross-system/spelling |
| Raw UTC rows converted to IST | 102,224 | `source_system = 'legacy_pos'` |
| Post-launch night share (W9–W16) | 16.89% | `29,343` night / `173,726` total |
| Night vs. Day AOV (GMV) | ₹475.08 vs. ₹575.30 | `docs/ANSWERS_12Q.md` |
| Night vs. Day On-Time % | 80.31% vs. 66.58% | `docs/ANSWERS_12Q.md` |
| Night vs. Day Contribution Margin / Order | -₹24.36 vs. +₹94.88 | Incl. all `896` post-launch store-nights |
| Night repeat rate (2+ night orders) | 85.72% | `7,687` / `8,968` night buyers |
| Experiment orders/user lift (W9–W16) | +14.85% (`p = 1.66e-10`) | `-₹12.73/user` incremental variable margin |
| 4-week night demand forecast (W17–W20) | ~14,156 orders | `~3,535–3,545`/week (Damped Holt) |

---

## Repository Structure

```text
├── .streamlit/config.toml              # Light theme config for Streamlit Cloud
├── requirements.txt                    # Dependencies for local .venv and Streamlit Cloud
├── data_cleaned/                       # Lightweight compressed parquet & JSON summaries
├── scripts/
│   ├── 01_cleaning.py                  # Stage 1: IST conversion, deduplication, audit, DuckDB build
│   ├── 02_unit_economics_and_12q.py    # Stage 2: DuckDB SQL execution + independent pandas check
│   ├── 03_experiment_analysis.py       # Stage 3: SRM, balance, 95% CIs, weekly novelty decay
│   ├── 04_bonus_analysis.py            # Stage 4: Halo/cannibalization DiD + 4-week Holt forecast
│   └── build_report.py                 # Stage 6: 4 matplotlib PNG charts + PDF report & CFO memo
├── sql/
│   ├── 00_schema_and_views.sql         # DuckDB analytical views
│   ├── 12_questions.sql                # Queries for Q1–Q12
│   └── unit_economics.sql              # Waterfall queries by segment, hour band, and city
├── dashboard/
│   └── app.py                          # Streamlit app (KPIs, drill-downs, experiment, Ask the Data)
├── docs/
│   ├── DATA_AUDIT.md                   # M1 data quality reconciliation
│   ├── ANSWERS_12Q.md                  # M2 + M3 answer table and SQL
│   ├── M7_AI_LOG.md                    # M7 AI verification and error log
│   ├── CHANGELOG.md                    # Stage-by-stage change log
│   └── charts/                         # Saved 300 DPI report figures
└── report/
    └── Zippto_Night_Owl_Report.pdf     # Final report (Page 1 = 1-page CFO memo)
```

---

## Reproduce Locally

Place the raw competition files inside `dataset/` (`orders.csv`, `customers.csv`, `stores.csv`, `riders.csv`, `experiment_assignment.csv`, `cost_sheet.json`, `cost_rider_by_hour.csv`, `questions.md`), then run:

```bash
uv venv .venv
uv pip install -r requirements.txt --python .venv/Scripts/python.exe

.venv/Scripts/python.exe scripts/01_cleaning.py
.venv/Scripts/python.exe scripts/02_unit_economics_and_12q.py
.venv/Scripts/python.exe scripts/03_experiment_analysis.py
.venv/Scripts/python.exe scripts/04_bonus_analysis.py
.venv/Scripts/python.exe scripts/build_report.py

.venv/Scripts/streamlit.exe run dashboard/app.py
```

Note: `dashboard/app.py` reads directly from `data_cleaned/*.parquet` and runs standalone without `dataset/`, `zippto.duckdb`, or any external API keys. On macOS/Linux, replace `.venv/Scripts/` with `.venv/bin/`.
