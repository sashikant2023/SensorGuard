from django.core.exceptions import ValidationError
from django.db import models


class RequirementCategory(models.Model):
    name = models.CharField(max_length=80, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "Requirement categories"

    def __str__(self):
        return self.name


class Requirement(models.Model):
    class RequirementType(models.TextChoices):
        FUNCTIONAL = "functional", "Functional"
        NON_FUNCTIONAL = "non_functional", "Non-functional"
        SECURITY = "security", "Security"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PLANNED = "planned", "Planned"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"
        DEFERRED = "deferred", "Deferred"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        CRITICAL = "critical", "Critical"

    requirement_id = models.CharField(max_length=32, unique=True)
    title = models.CharField(max_length=200)
    description = models.TextField()
    requirement_type = models.CharField(max_length=24, choices=RequirementType.choices)
    category = models.ForeignKey(
        RequirementCategory,
        on_delete=models.PROTECT,
        related_name="requirements",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.MEDIUM)
    source = models.CharField(max_length=200, blank=True)
    acceptance_criteria = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["requirement_id"]
        indexes = [
            models.Index(fields=["requirement_type", "status"]),
            models.Index(fields=["category", "priority"]),
        ]

    def __str__(self):
        return f"{self.requirement_id}: {self.title}"


class RequirementRelation(models.Model):
    class RelationType(models.TextChoices):
        REFINES = "refines", "Refines"
        DEPENDS_ON = "depends_on", "Depends on"
        DERIVED_FROM = "derived_from", "Derived from"
        SATISFIES = "satisfies", "Satisfies"

    from_requirement = models.ForeignKey(
        Requirement,
        on_delete=models.CASCADE,
        related_name="outgoing_relations",
    )
    to_requirement = models.ForeignKey(
        Requirement,
        on_delete=models.CASCADE,
        related_name="incoming_relations",
    )
    relation_type = models.CharField(max_length=20, choices=RelationType.choices)
    notes = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["from_requirement", "to_requirement", "relation_type"],
                name="unique_requirement_relation",
            ),
        ]

    def clean(self):
        if self.from_requirement_id == self.to_requirement_id:
            raise ValidationError("A requirement cannot relate to itself.")

    def __str__(self):
        return f"{self.from_requirement} -> {self.to_requirement}"
