# SensorGuard

**SensorGuard** is a Python 3.12 / Django 5 / PostgreSQL 16 telemetry simulation, fault-and-manipulation injection, rule-based anomaly detection, and evaluation platform modeled on a 1 Hz water tank system.

## Architecture

- `simulator/` — 1 Hz single water tank physics model (`TankConfig`, `TankSimulator`), hysteresis pump controller (`< 0.8 m` ON, `> 1.6 m` OFF), Gaussian sensor noise (`±0.005 m` level, `±0.0005 m³/s` flow) seeded via NumPy `default_rng(seed)`, and CSV/JSON writers.
- `injector/` — Injects 6 anomaly types (4 **Corrupted**: `spike`, `frozen`, `drift`, `out_of_range`; 2 **Manipulated**: `replay`, `stealthy_bias`) and writes ground-truth labels (`run_id`, `sensor`, `anomaly_type`, `category`, `start_t`, `end_t`).
- `detection/` — Abstract `Rule` base class, `Alert` dataclass, `ChecksEngine`, rules **R1–R5** (`RangeRule`, `RateOfChangeRule`, `StuckValueRule`, `MassBalanceRule`, `PumpStateRule`), **Combined (`C`)**, and **Z-score baseline (`B`)**.
- `sensorguard/` — Django 5 project with normalized PostgreSQL models (`Sensor`, `Run`, `Reading`, `InjectedEvent`, `Rule`, `Alert`, `Result`), management commands (`seed_defaults`, `ingest_run`, `run_experiments`), Tailwind CSS + Chart.js dashboard (**Live**, **Alerts**, **Experiments**, **Rules**), and CSV export.
- `evaluation/` — Strict reading-by-reading scorer (no point adjustment) computing `TP`, `FP`, `FN`, `TN`, `Precision`, `Recall`, `False Alarm Rate`, `F1`, `Detection Delay`, `Event Detection Rate` (reported separately), and `ms/reading`, plus the **E1–E6** experiment runner across disjoint calibration and evaluation seeds and 5 threshold levels.
- `tests/` — `pytest` + `pytest-django` unit/functional suite (**UT1–UT8**) and Playwright headless browser test.

## Setup

1. **Create and activate a virtual environment**:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python -m playwright install chromium
   ```

2. **Configure environment variables**:
   Copy `.env.example` to `.env` and set your PostgreSQL 16 credentials and `DJANGO_SECRET_KEY`:
   ```powershell
   Copy-Item .env.example .env
   ```

3. **Create the PostgreSQL 16 database and run migrations**:
   ```sql
   CREATE DATABASE sensorguard;
   ```
   ```powershell
   python manage.py migrate
   python manage.py seed_defaults
   ```

## Usage

### Ingest a Simulated Run
```powershell
python manage.py ingest_run --run-id demo_001 --generate --seed 42 --duration 3600 --check C
```
Or ingest existing CSV files:
```powershell
python manage.py ingest_run --run-id custom_001 --readings path/to/readings.csv --labels path/to/labels.csv --check C
```

### Run Dashboard
```powershell
python manage.py runserver
```
Open `http://127.0.0.1:8000/` for:
- **Live** (`/`) — 4 live sensor cards (`OK` / `ALERT`), 10-minute `level` Chart.js plot with setpoint/physical limits, active alerts with **Acknowledge**, polling every 2 s.
- **Alerts** (`/alerts/`) — Filterable alert history and acknowledgement actions.
- **Experiments** (`/experiments/`) — Run evaluations per check (`R1`–`R5`, `C`, `B`, `all`), inspect metrics table & Chart.js comparison, and export CSV (`/experiments/export/`).
- **Rules** (`/rules/`) — Edit rule thresholds, window sizes, and enabled flags in DB, or reset to defaults.

### Run Experiments E1–E6
```powershell
python manage.py run_experiments --output-dir outputs --duration 3600
```
Outputs aggregated CSV tables (`outputs/tables/`) and PNG charts (`outputs/charts/`).

## Running Tests
```powershell
pytest
```
Note: `tests/conftest.py` sets `USE_SQLITE=True` by default for isolated test runs when no PostgreSQL instance is running. To run `pytest` against PostgreSQL 16, set `USE_SQLITE=False` and configure `DB_*` environment variables.
