"""Django ORM models for SensorGuard: RUN, SENSOR, READING, INJECTED_EVENT, RULE, ALERT, RESULT."""

from __future__ import annotations

from django.db import models
from django.utils import timezone


class Sensor(models.Model):
    """SENSOR entity representing one of the 4 physical tank telemetry channels."""

    name = models.CharField(max_length=32, unique=True)
    unit = models.CharField(max_length=16)
    min_valid = models.FloatField(default=0.0)
    max_valid = models.FloatField(default=2.0)
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "sensor"
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.name} ({self.unit})"


class Run(models.Model):
    """RUN entity representing a simulation or evaluation dataset run."""

    run_id = models.CharField(max_length=64, unique=True)
    seed = models.IntegerField(default=42)
    duration_s = models.IntegerField(default=3600)
    config_json = models.JSONField(default=dict)
    is_calibration = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "run"
        ordering = ["-created_at", "run_id"]

    def __str__(self) -> str:
        return f"{self.run_id} (seed={self.seed}, {self.duration_s}s)"


class Reading(models.Model):
    """READING entity storing 1 Hz telemetry per run and sensor."""

    run = models.ForeignKey(Run, on_delete=models.CASCADE, related_name="readings")
    sensor = models.ForeignKey(Sensor, on_delete=models.CASCADE, related_name="readings")
    t = models.IntegerField(db_index=True)
    value = models.FloatField()

    class Meta:
        db_table = "reading"
        unique_together = ("run", "sensor", "t")
        indexes = [
            models.Index(fields=["run", "t"]),
            models.Index(fields=["run", "sensor", "t"]),
        ]
        ordering = ["t", "sensor_id"]

    def __str__(self) -> str:
        return f"{self.run.run_id} t={self.t} {self.sensor.name}={self.value}"


class InjectedEvent(models.Model):
    """INJECTED_EVENT ground-truth anomaly interval."""

    run = models.ForeignKey(Run, on_delete=models.CASCADE, related_name="injected_events")
    sensor = models.ForeignKey(
        Sensor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="injected_events",
    )
    anomaly_type = models.CharField(max_length=32)
    category = models.CharField(max_length=32)
    start_t = models.IntegerField()
    end_t = models.IntegerField()
    params_json = models.JSONField(default=dict)

    class Meta:
        db_table = "injected_event"
        ordering = ["start_t"]

    def __str__(self) -> str:
        return f"{self.run.run_id} {self.anomaly_type} [{self.start_t}, {self.end_t}]"


class Rule(models.Model):
    """RULE entity storing configurable thresholds and defaults for R1-R5, C, B."""

    code = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=64)
    sensor = models.ForeignKey(
        Sensor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rules",
    )
    threshold = models.FloatField()
    secondary_threshold = models.FloatField(null=True, blank=True)
    window_s = models.IntegerField(default=1)
    params_json = models.JSONField(default=dict)
    enabled = models.BooleanField(default=True)
    description = models.TextField(blank=True)

    default_threshold = models.FloatField()
    default_secondary_threshold = models.FloatField(null=True, blank=True)
    default_window_s = models.IntegerField(default=1)
    default_params_json = models.JSONField(default=dict)

    class Meta:
        db_table = "rule"
        ordering = ["code"]

    def reset_to_default(self) -> None:
        self.threshold = self.default_threshold
        self.secondary_threshold = self.default_secondary_threshold
        self.window_s = self.default_window_s
        self.params_json = dict(self.default_params_json)
        self.enabled = True
        self.save()

    def __str__(self) -> str:
        return f"{self.code}: {self.name} (enabled={self.enabled})"


class Alert(models.Model):
    """ALERT entity emitted by the detection engine."""

    run = models.ForeignKey(Run, on_delete=models.CASCADE, related_name="alerts")
    t = models.IntegerField(db_index=True)
    rule = models.ForeignKey(Rule, on_delete=models.CASCADE, related_name="alerts")
    sensor = models.ForeignKey(
        Sensor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="alerts",
    )
    value = models.FloatField()
    threshold = models.FloatField()
    severity = models.CharField(max_length=16, default="warning")
    reason = models.TextField()
    acknowledged = models.BooleanField(default=False, db_index=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "alert"
        indexes = [
            models.Index(fields=["run", "t"]),
            models.Index(fields=["run", "acknowledged"]),
        ]
        ordering = ["-t", "-id"]

    def __str__(self) -> str:
        return f"[{self.rule.code}] {self.run.run_id} t={self.t} ack={self.acknowledged}"


class Result(models.Model):
    """RESULT entity storing evaluation metrics per run and check."""

    run = models.ForeignKey(Run, on_delete=models.CASCADE, related_name="results")
    check_name = models.CharField(max_length=32)
    tp = models.IntegerField()
    fp = models.IntegerField()
    fn = models.IntegerField()
    tn = models.IntegerField()
    precision = models.FloatField()
    recall = models.FloatField()
    false_alarm_rate = models.FloatField()
    f1_score = models.FloatField()
    mean_delay_s = models.FloatField(null=True, blank=True)
    event_detection_rate = models.FloatField(default=0.0)
    processing_ms_per_reading = models.FloatField(default=0.0)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "result"
        ordering = ["-created_at", "check_name"]

    def __str__(self) -> str:
        return (
            f"{self.run.run_id} [{self.check_name}] "
            f"P={self.precision:.3f} R={self.recall:.3f} FAR={self.false_alarm_rate:.4f}"
        )
