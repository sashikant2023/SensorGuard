"""Django management command to ingest readings/labels and run checks."""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from sensorguard.services import ingest_dataset


class Command(BaseCommand):
    help = "Ingest sensor readings and anomaly labels into the database and optionally run checks."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--run-id", required=True, help="Unique run identifier.")
        parser.add_argument("--readings", help="Path to readings CSV file.")
        parser.add_argument("--labels", help="Path to ground-truth labels CSV file.")
        parser.add_argument(
            "--generate",
            action="store_true",
            help="Generate a synthetic run instead of reading CSVs.",
        )
        parser.add_argument("--seed", type=int, default=42, help="Random seed.")
        parser.add_argument("--duration", type=int, default=3600, help="Duration in seconds.")
        parser.add_argument(
            "--no-anomalies",
            action="store_true",
            help="When generating, omit injected anomalies.",
        )
        parser.add_argument(
            "--calibration",
            action="store_true",
            help="Mark run as a calibration dataset.",
        )
        parser.add_argument(
            "--no-checks",
            action="store_true",
            help="Skip running the checks engine after ingestion.",
        )
        parser.add_argument(
            "--check",
            default="C",
            choices=["R1", "R2", "R3", "R4", "R5", "C", "B", "all"],
            help="Check mode to run after ingestion.",
        )

    def handle(self, *args, **options) -> None:
        if not options["readings"] and not options["generate"]:
            raise CommandError("Specify either --readings <path> or --generate.")

        run = ingest_dataset(
            run_id=options["run_id"],
            readings_csv=options["readings"],
            labels_csv=options["labels"],
            generate=options["generate"],
            seed=options["seed"],
            duration_s=options["duration"],
            inject_anomalies=not options["no_anomalies"],
            is_calibration=options["calibration"],
            run_checks=not options["no_checks"],
            check_mode=options["check"],
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Ingested run '{run.run_id}' ({run.duration_s} s, "
                f"{run.alerts.count()} alerts, {run.results.count()} result(s))."
            )
        )
