# SensorGuard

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
