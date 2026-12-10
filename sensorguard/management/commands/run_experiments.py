"""Django management command to execute E1-E6 experiments and export tables/charts."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from evaluation.experiments import ExperimentRunner


class Command(BaseCommand):
    help = "Run experiments E1-E6 and export aggregated CSV tables and PNG charts."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--output-dir",
            default="outputs",
            help="Directory to write CSV tables and charts.",
        )
        parser.add_argument(
            "--duration",
            type=int,
            default=3600,
            help="Simulation duration in seconds per seed.",
        )

    def handle(self, *args, **options) -> None:
        runner = ExperimentRunner(duration_s=options["duration"])
        results = runner.run_all(output_dir=options["output_dir"])
        for exp_name, rows in results.items():
            self.stdout.write(f"{exp_name}: {len(rows)} aggregated rows")
        self.stdout.write(
            self.style.SUCCESS(f"Experiments E1-E6 finished -> {options['output_dir']}")
        )
