from django.core.exceptions import ValidationError
from django.db import models


class VulnerabilityCategory(models.Model):
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "Vulnerability categories"

    def __str__(self):
        return f"{self.code}: {self.name}"


class Vulnerability(models.Model):
    identifier = models.CharField(max_length=80, unique=True)
    name = models.CharField(max_length=200)
    category = models.ForeignKey(
        VulnerabilityCategory,
        on_delete=models.PROTECT,
        related_name="vulnerabilities",
    )
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["identifier"]
        indexes = [
            models.Index(fields=["category", "is_active"]),
        ]

    def __str__(self):
        return f"{self.identifier}: {self.name}"


class SecurityFinding(models.Model):
    class Severity(models.TextChoices):
        INFO = "info", "Informational"
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        CRITICAL = "critical", "Critical"

    class Outcome(models.TextChoices):
        TRUE_POSITIVE = "true_positive", "True positive"
        TRUE_NEGATIVE = "true_negative", "True negative"
        FALSE_POSITIVE = "false_positive", "False positive"
        FALSE_NEGATIVE = "false_negative", "False negative"

    execution = models.ForeignKey(
        "testing.TestExecution",
        on_delete=models.CASCADE,
        related_name="findings",
    )
    vulnerability = models.ForeignKey(
        Vulnerability,
        on_delete=models.PROTECT,
        related_name="findings",
        null=True,
        blank=True,
    )
    severity = models.CharField(max_length=12, choices=Severity.choices)
    outcome = models.CharField(max_length=16, choices=Outcome.choices)
    affected_endpoint = models.CharField(max_length=500, blank=True)
    description = models.TextField(blank=True)
    evidence_reference = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["execution", "vulnerability", "affected_endpoint", "outcome"],
                name="unique_finding_observation",
            ),
        ]
        indexes = [
            models.Index(fields=["outcome", "severity"]),
            models.Index(fields=["execution", "vulnerability"]),
        ]

    def clean(self):
        if self.outcome == self.Outcome.TRUE_NEGATIVE and self.vulnerability_id:
            raise ValidationError("A true negative must not reference a vulnerability.")
        if self.outcome != self.Outcome.TRUE_NEGATIVE and not self.vulnerability_id:
            raise ValidationError("This finding outcome requires a vulnerability.")

    def __str__(self):
        vulnerability = self.vulnerability.identifier if self.vulnerability_id else "no vulnerability"
        return f"{vulnerability} / {self.outcome}"
