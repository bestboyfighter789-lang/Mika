"""Fill the current week with a realistic team so the board looks alive.

    python manage.py seed_demo
"""

from datetime import time, timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core.models import Discipline, Membership, Project
from tasks.models import Task

PASSWORD = 'mika12345'
DEMO_PROJECT = 'Mobile app redesign'

PEOPLE = [
    ('piter', 'Piter Aung'),
    ('sara', 'Sara Lin'),
    ('ahmed', 'Ahmed Karim'),
    ('mei', 'Mei Than'),
    ('tun', 'Tun Zaw'),
]

# (day offset 0=Mon, start, end, discipline slug, status, title, assignees)
TASKS = [
    (0, time(9, 0), time(10, 30), 'design', 'doing', 'Low-fidelity wireframe for mobile', ['sara', 'mei']),
    (0, time(10, 30), time(11, 30), 'research', 'review', 'Analyse target audience behaviour', ['piter', 'ahmed']),
    (0, time(13, 0), time(14, 0), 'development', 'todo', 'Fix header layout on mobile view', ['tun']),
    (1, time(8, 30), time(10, 0), 'research', 'done', 'Auditing information architecture', ['piter', 'mei', 'sara']),
    (1, time(10, 0), time(12, 0), 'content', 'doing', 'Previous clarity support documentation', ['ahmed']),
    (1, time(14, 0), time(15, 0), 'design', 'todo', 'Icon set consistency pass', ['mei']),
    (2, time(9, 0), time(10, 30), 'design', 'doing', 'Adjust typography scale across M pages', ['sara', 'mei', 'tun']),
    (2, time(9, 0), time(9, 30), 'content', 'review', 'Edit billing copy for launch', ['ahmed', 'piter']),
    (2, time(11, 0), time(12, 30), 'development', 'doing', 'Make the dashboard render without layout shift', ['tun', 'piter']),
    (3, time(8, 0), time(9, 0), 'research', 'todo', 'Prepare interview script for testers', ['piter']),
    (3, time(10, 0), time(11, 30), 'content', 'doing', 'Rewrite onboarding empty states', ['mei', 'ahmed']),
    (3, time(14, 0), time(16, 0), 'development', 'review', 'Toast component, all variants', ['tun', 'sara']),
    (4, time(9, 0), time(10, 0), 'design', 'done', 'Final review of the design tokens', ['sara']),
    (4, time(10, 0), time(12, 0), 'development', 'doing', 'Wire the invite code flow', ['tun', 'mei']),
    (4, time(13, 0), time(14, 30), 'research', 'doing', 'Summarise usability findings', ['piter', 'ahmed']),
]


class Command(BaseCommand):
    help = (
        'Create demo users, a project and a populated current week. '
        'Existing projects and tasks are left alone; use --reset to rebuild '
        'the demo project\u2019s tasks.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Delete the demo project\u2019s tasks and rebuild this week.',
        )

    @transaction.atomic
    def handle(self, *args, **options):
        users = {}
        for username, full_name in PEOPLE:
            user, created = User.objects.get_or_create(username=username)
            # Keep the documented demo logins working on every run.
            user.set_password(PASSWORD)
            # Demo accounts are pre-verified: the marker logs in with a password
            # only, even when SMTP is unreachable.
            user.is_active = True
            if username == 'piter':
                # Owner of the demo project and the admin account, so /admin/
                # works immediately after seed_demo.
                user.is_staff = True
                user.is_superuser = True
            first, _, last = full_name.partition(' ')
            user.first_name = first
            user.last_name = last
            user.save()
            users[username] = user

        owner = users['piter']
        project, created = Project.objects.get_or_create(
            name=DEMO_PROJECT, defaults={'owner': owner}
        )
        if not created and project.owner_id != owner.pk:
            raise CommandError(
                f'A project named “{DEMO_PROJECT}” already exists and is owned '
                'by someone else. Rename it, or delete it, before running '
                'seed_demo.'
            )

        for user in users.values():
            membership, _ = Membership.objects.get_or_create(
                project=project,
                user=user,
                defaults={
                    'role': Membership.ROLE_OWNER
                    if user == owner
                    else Membership.ROLE_MEMBER
                },
            )
            if user == owner and membership.role != Membership.ROLE_OWNER:
                membership.role = Membership.ROLE_OWNER
                membership.save(update_fields=['role'])

        disciplines = {d.slug: d for d in Discipline.objects.all()}
        monday = timezone.localdate() - timedelta(days=timezone.localdate().weekday())
        week_end = monday + timedelta(days=4)

        if options['reset']:
            project.tasks.all().delete()

        already_seeded = project.tasks.filter(date__range=(monday, week_end)).exists()
        if already_seeded:
            self.stdout.write(
                f'“{project.name}” already has tasks for the week of {monday}; '
                'leaving them in place. Use --reset to rebuild the week.'
            )
        else:
            for offset, start, end, slug, status, title, people in TASKS:
                task = Task.objects.create(
                    project=project,
                    discipline=disciplines[slug],
                    title=title,
                    status=status,
                    date=monday + timedelta(days=offset),
                    start_time=start,
                    end_time=end,
                    created_by=owner,
                )
                task.assignees.set([users[name] for name in people])
            self.stdout.write(
                self.style.SUCCESS(
                    f'Seeded “{project.name}” with {len(TASKS)} tasks '
                    f'for the week of {monday}.'
                )
            )

        self.stdout.write(
            f'Log in as piter / sara / ahmed / mei / tun — password: {PASSWORD}'
        )
