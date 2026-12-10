"""UT6: Functional tests for Django models and management commands."""

from __future__ import annotations

import pytest
from django.core.management import call_command

from injector import write_labels_csv
from injector.anomalies import inject_standard_suite
from sensorguard.models import Alert, InjectedEvent, Reading, Result, Rule, Run, Sensor
from simulator import TankConfig, TankSimulator, write_readings_csv


@pytest.mark.django_db
def test_ut6_seed_defaults_and_ingest_generated_run() -> None:
    call_command("seed_defaults")
    assert Sensor.objects.count() == 4
    assert Rule.objects.count() == 7

    call_command(
        "ingest_run",
        "--run-id",
        "ut6_gen_run",
        "--generate",
        "--seed",
        "42",
        "--duration",
        "650",
        "--check",
        "C",
    )

    run = Run.objects.get(run_id="ut6_gen_run")
    assert Reading.objects.filter(run=run).count() == 650 * 4
    assert InjectedEvent.objects.filter(run=run).count() == 6
    assert Alert.objects.filter(run=run).exists()
    res = Result.objects.get(run=run, check_name="C")
    assert res.tp + res.fp + res.fn + res.tn == 650


@pytest.mark.django_db
def test_ut6_ingest_csv_files(tmp_path) -> None:
    clean = TankSimulator(TankConfig(seed=15, duration_s=620)).run()
    corrupted, labels = inject_standard_suite(clean, run_id="ut6_csv", seed=15)

    r_csv = tmp_path / "readings.csv"
    l_csv = tmp_path / "labels.csv"
    write_readings_csv(corrupted, r_csv)
    write_labels_csv(labels, l_csv)

    call_command(
        "ingest_run",
        "--run-id",
        "ut6_csv",
        "--readings",
        str(r_csv),
        "--labels",
        str(l_csv),
        "--check",
        "B",
    )
    run = Run.objects.get(run_id="ut6_csv")
    assert Reading.objects.filter(run=run).count() == 620 * 4
    assert Result.objects.filter(run=run, check_name="B").exists()
