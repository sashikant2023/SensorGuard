"""CSV and JSON metadata writers/readers for simulated tank datasets."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from simulator.tank import ReadingRecord, TankConfig

CSV_FIELDNAMES = ["t", "level", "inflow", "outflow", "pump_state"]


def write_readings_csv(readings: Iterable[ReadingRecord], path: str | Path) -> Path:
    """Write 1 Hz readings to a CSV file."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDNAMES)
        writer.writeheader()
        for rec in readings:
            writer.writerow(rec.to_dict())
    return target


def load_readings_csv(path: str | Path) -> list[ReadingRecord]:
    """Load 1 Hz readings from a CSV file."""
    source = Path(path)
    records: list[ReadingRecord] = []
    with source.open("r", newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            records.append(
                ReadingRecord(
                    t=int(row["t"]),
                    level=float(row["level"]),
                    inflow=float(row["inflow"]),
                    outflow=float(row["outflow"]),
                    pump_state=int(float(row["pump_state"])),
                )
            )
    return records


def write_run_metadata(
    run_id: str,
    config: TankConfig,
    path: str | Path,
    extra: dict[str, Any] | None = None,
) -> Path:
    """Write run configuration and metadata to a JSON file."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "run_id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "config": config.to_dict(),
    }
    if extra:
        payload["extra"] = extra
    with target.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    return target
