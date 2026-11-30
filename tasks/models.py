from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Avg, Case, IntegerField, Value, When

from core.models import Discipline, Project

STATUS_WEIGHTS = {
    'todo': 0,
    'doing': 40,
    'review': 75,
    'done': 100,
}

STATUS_CHOICES = [
    ('todo', 'To do'),
    ('doing', 'In progress'),
    ('review', 'In review'),
    ('done', 'Done'),
]


def status_expression():
    """Aggregate expression turning task statuses into an average percentage."""
    return Avg(
        Case(
            *[When(status=key, then=Value(weight)) for key, weight in STATUS_WEIGHTS.items()],
            default=Value(0),
            output_field=IntegerField(),
        )
    )


class Task(models.Model):
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name='tasks'
    )
    discipline = models.ForeignKey(
        Discipline, on_delete=models.PROTECT, related_name='tasks'
    )
    title = models.CharField(max_length=140)
    description = models.TextField(blank=True)
    status = models.CharField(
        max_length=8, choices=STATUS_CHOICES, default='todo'
    )
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    assignees = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name='assigned_tasks'
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_tasks',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['date', 'start_time']
        indexes = [models.Index(fields=['project', 'date'])]

    def __str__(self):
        return self.title

    def clean(self):
        if self.date and self.date.weekday() >= 5:
            raise ValidationError(
                {'date': 'The board shows Monday to Friday. Pick a weekday.'}
            )
        if self.start_time and self.end_time:
            if self.end_time <= self.start_time:
                raise ValidationError(
                    {'end_time': 'End time must be after the start time.'}
                )

    @property
    def progress(self):
        return STATUS_WEIGHTS.get(self.status, 0)

    @property
    def duration_minutes(self):
        start = self.start_time.hour * 60 + self.start_time.minute
        end = self.end_time.hour * 60 + self.end_time.minute
        return max(0, end - start)

    @property
    def time_range(self):
        return (
            f'{self.start_time.strftime("%H:%M")}–{self.end_time.strftime("%H:%M")}'
        )
