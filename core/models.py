import secrets

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone


PALETTE = [
    ('green', 'Sage'),
    ('pink', 'Rose'),
    ('yellow', 'Butter'),
    ('blue', 'Sky'),
    ('purple', 'Lilac'),
    ('orange', 'Peach'),
]


class Discipline(models.Model):
    """A work stream, e.g. Design. Its colour drives the card colour."""

    name = models.CharField(max_length=40)
    slug = models.SlugField(max_length=40, unique=True)
    color = models.CharField(max_length=16, choices=PALETTE, default='green')
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['position', 'name']

    def __str__(self):
        return self.name


class Project(models.Model):
    name = models.CharField(max_length=80)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='owned_projects',
    )
    invite_code = models.CharField(max_length=8, unique=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.invite_code:
            self.invite_code = self._new_code()
        super().save(*args, **kwargs)

    @staticmethod
    def _new_code():
        while True:
            code = secrets.token_hex(4).upper()
            if not Project.objects.filter(invite_code=code).exists():
                return code

    def is_member(self, user):
        if not user.is_authenticated:
            return False
        return self.memberships.filter(user=user).exists()

    def is_owner(self, user):
        return user.is_authenticated and self.owner_id == user.id

    def remove_member(self, user_id):
        """Drop membership and clear that member's task assignments.

        Removing the `Membership` row alone would leave the user assigned to
        tasks; `Task.assignees` is a separate many-to-many table.
        """
        # Local import: tasks.models imports core.models at module level.
        from tasks.models import Task

        user_pk = getattr(user_id, 'pk', user_id)
        if user_pk == self.owner_id:
            raise ValueError('The owner cannot be removed.')

        with transaction.atomic():
            self.memberships.filter(user_id=user_pk).delete()
            Task.assignees.through.objects.filter(
                task__project_id=self.pk, user_id=user_pk
            ).delete()

    @property
    def progress(self):
        """Average completion of every task in the project, 0-100."""
        from tasks.models import status_expression

        value = self.tasks.aggregate(avg=status_expression())['avg']
        return round(value or 0)

    @property
    def member_count(self):
        return self.memberships.count()


class Membership(models.Model):
    ROLE_OWNER = 'owner'
    ROLE_MEMBER = 'member'
    ROLES = [
        (ROLE_OWNER, 'Owner'),
        (ROLE_MEMBER, 'Member'),
    ]

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name='memberships'
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='memberships',
    )
    role = models.CharField(max_length=10, choices=ROLES, default=ROLE_MEMBER)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['joined_at']
        constraints = [
            models.UniqueConstraint(
                fields=['project', 'user'], name='unique_project_member'
            )
        ]

    def __str__(self):
        return f'{self.user} in {self.project}'


class EmailOTP(models.Model):
    """A short-lived code proving someone controls the email they signed up with.

    The code itself is never stored — only a hash — so a leaked database dump
    does not hand over working verification codes. Attempts are counted here
    rather than in the session, so clearing cookies does not reset the limit.
    """

    PURPOSE_SIGNUP = 'signup'
    PURPOSES = [(PURPOSE_SIGNUP, 'Signup')]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='email_otps',
    )
    code_hash = models.CharField(max_length=128)
    purpose = models.CharField(
        max_length=20, choices=PURPOSES, default=PURPOSE_SIGNUP
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    consumed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'purpose', 'consumed_at']),
        ]

    def __str__(self):
        return f'{self.purpose} code for {self.user}'

    @property
    def is_expired(self):
        return timezone.now() >= self.expires_at

    @property
    def attempts_left(self):
        return max(0, settings.OTP_MAX_ATTEMPTS - self.attempts)

    @property
    def is_usable(self):
        return (
            self.consumed_at is None
            and not self.is_expired
            and self.attempts_left > 0
        )
