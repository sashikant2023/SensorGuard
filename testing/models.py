from django.db import models

from findings.models import VulnerabilityCategory


class TestCase(models.Model):
    test_id = models.CharField(max_length=32, unique=True)
    title = models.CharField(max_length=200)
    vulnerability_category = models.ForeignKey(
        VulnerabilityCategory,
        on_delete=models.PROTECT,
        related_name="test_cases",
    )
    affected_endpoint = models.CharField(max_length=500)
    objective = models.TextField()
    preconditions = models.TextField(blank=True)
    expected_baseline_behavior = models.TextField()
    expected_secured_behavior = models.TextField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["test_id"]
        indexes = [
            models.Index(fields=["vulnerability_category", "is_active"]),
        ]

    def __str__(self):
        return f"{self.test_id}: {self.title}"


class TestExecution(models.Model):
    class Phase(models.TextChoices):
        BASELINE = "baseline", "Baseline"
        SECURED = "secured", "Secured"

    class Status(models.TextChoices):
        PASSED = "passed", "Passed"
        FAILED = "failed", "Failed"
        INCONCLUSIVE = "inconclusive", "Inconclusive"

    test_case = models.ForeignKey(
        TestCase,
        on_delete=models.CASCADE,
        related_name="executions",
    )
    execution_version = models.CharField(max_length=80)
    phase = models.CharField(max_length=10, choices=Phase.choices)
    status = models.CharField(max_length=14, choices=Status.choices)
    actual_result = models.TextField()
    evidence_reference = models.CharField(max_length=500, blank=True)
    executed_at = models.DateTimeField()
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-executed_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["test_case", "execution_version", "phase"],
                name="unique_test_execution_version_phase",
            ),
        ]
        indexes = [
            models.Index(fields=["phase", "status"]),
            models.Index(fields=["execution_version", "executed_at"]),
        ]

    def __str__(self):
        return f"{self.test_case.test_id} / {self.execution_version} / {self.phase}"
