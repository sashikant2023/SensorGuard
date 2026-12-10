"""Django management command to seed default sensors and detection rules."""

from django.core.management.base import BaseCommand

from sensorguard.services import seed_default_sensors_and_rules


class Command(BaseCommand):
    help = "Seed default Sensor and Rule records (R1-R5, C, B)."

    def handle(self, *args, **options) -> None:
        seed_default_sensors_and_rules()
        self.stdout.write(self.style.SUCCESS("Default sensors and rules seeded."))
