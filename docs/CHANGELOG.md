# Changelog

All notable project changes are logged here by stage.

## Stage 0 - Project Setup (2026-12-24)
- Created `.gitignore` ignoring raw CSVs (`dataset/*.csv`), local DuckDB files (`*.duckdb`), `.venv/`, caches, and OS/IDE artifacts while allowing `data_cleaned/*.parquet` to be tracked for Streamlit Community Cloud.
- Created `requirements.txt` with core analytical, statistical, dashboard, and PDF reporting dependencies.
- Created Python `.venv` using `uv` and installed project dependencies.
- Initialized `docs/CHANGELOG.md` and `docs/M7_AI_LOG.md`.
