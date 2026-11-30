from datetime import date, time
from io import StringIO
from types import SimpleNamespace

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from core.models import Discipline, Membership, Project
from tasks.layout import board_bounds, hour_marks, layout_day
from tasks.models import Task


def task_at(start_hour, start_min=0, end_hour=10, end_min=0):
    return SimpleNamespace(
        start_time=time(start_hour, start_min),
        end_time=time(end_hour, end_min),
        title=f'{start_hour}:{start_min:02d}',
    )


class LayoutTests(SimpleTestCase):
    def test_single_task_spans_full_width(self):
        blocks = layout_day([task_at(9, 0, 10, 0)])
        self.assertEqual(len(blocks), 1)
        block = blocks[0]
        self.assertAlmostEqual(block.left, 0)
        self.assertAlmostEqual(block.width, 100)
        # 09:00 is one hour into a 10 hour grid
        self.assertAlmostEqual(block.top, 10)
        self.assertAlmostEqual(block.height, 10)

    def test_overlapping_tasks_share_the_column(self):
        blocks = layout_day([task_at(9, 0, 11, 0), task_at(10, 0, 12, 0)])
        self.assertEqual(len(blocks), 2)
        self.assertTrue(all(b.columns == 2 for b in blocks))
        self.assertEqual(sorted(round(b.width, 2) for b in blocks), [50.0, 50.0])
        self.assertEqual(sorted(round(b.left, 2) for b in blocks), [0.0, 50.0])

    def test_touching_tasks_do_not_share(self):
        blocks = layout_day([task_at(9, 0, 10, 0), task_at(10, 0, 11, 0)])
        self.assertTrue(all(b.columns == 1 for b in blocks))
        self.assertTrue(all(round(b.width, 2) == 100.0 for b in blocks))

    def test_three_way_overlap(self):
        blocks = layout_day(
            [task_at(9, 0, 12, 0), task_at(10, 0, 11, 0), task_at(10, 30, 11, 30)]
        )
        self.assertEqual(len(blocks), 3)
        self.assertTrue(all(b.columns == 3 for b in blocks))

    def test_tasks_outside_the_grid_are_clipped(self):
        blocks = layout_day([task_at(6, 0, 9, 0), task_at(17, 0, 21, 0)])
        self.assertEqual(len(blocks), 2)
        # 06:00-09:00 clipped to 08:00-09:00
        self.assertAlmostEqual(blocks[0].top, 0)
        self.assertAlmostEqual(blocks[0].height, 10)
        # 17:00-21:00 clipped to 17:00-18:00
        self.assertAlmostEqual(blocks[1].top, 90)
        self.assertAlmostEqual(blocks[1].height, 10)

    def test_tasks_entirely_outside_disappear(self):
        blocks = layout_day([task_at(6, 0, 7, 0)])
        self.assertEqual(blocks, [])

    def test_short_tasks_get_a_minimum_height(self):
        blocks = layout_day([task_at(9, 0, 9, 5)])
        self.assertGreaterEqual(blocks[0].height, 4)

    def test_board_bounds_expand_for_early_and_late_tasks(self):
        start, end = board_bounds([task_at(6, 30, 7, 30), task_at(19, 0, 22, 0)])
        self.assertEqual(start, 6 * 60 + 30)
        self.assertEqual(end, 22 * 60)

    def test_wide_bounds_keep_late_tasks_visible(self):
        late = task_at(19, 0, 22, 0)
        start, end = board_bounds([late])
        block = layout_day([late], start, end)[0]
        self.assertLess(block.top, 100)
        self.assertGreater(block.height, 0)
        self.assertLessEqual(block.top + block.height, 100)

    def test_hour_marks_follow_the_visible_bounds(self):
        labels = [mark['label'] for mark in hour_marks()]
        self.assertEqual(labels[0], '08:00')
        self.assertEqual(labels[-1], '18:00')

        wide = [mark['label'] for mark in hour_marks(6 * 60 + 30, 22 * 60)]
        self.assertEqual(wide[0], '07:00')
        self.assertEqual(wide[-1], '22:00')


class TaskViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('sara', password='x')
        self.project = Project.objects.create(name='Demo', owner=self.user)
        Membership.objects.create(
            project=self.project,
            user=self.user,
            role=Membership.ROLE_OWNER,
        )
        self.discipline = Discipline.objects.get_or_create(
            name='QA', slug='qa', defaults={'color': 'purple'}
        )[0]
        self.client.force_login(self.user)

    def payload(self, **overrides):
        data = {
            'title': 'Wireframes',
            'discipline': self.discipline.pk,
            'description': '',
            'status': 'todo',
            'date': '2026-11-16',
            'start_time': '09:00',
            'end_time': '10:00',
            'assignees': [self.user.pk],
        }
        data.update(overrides)
        return data

    def test_malformed_assignee_does_not_crash(self):
        response = self.client.post(
            reverse('task_create', args=[self.project.pk]),
            self.payload(assignees=['abc']),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.project.tasks.count(), 0)
        self.assertIn('assignees', response.context['form'].errors)

    def test_invalid_status_is_shown(self):
        response = self.client.post(
            reverse('task_create', args=[self.project.pk]),
            self.payload(status='bogus'),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('status', response.context['form'].errors)
        self.assertContains(response, 'field__error')

    def test_saving_keeps_the_tasks_week(self):
        response = self.client.post(
            reverse('task_create', args=[self.project.pk]),
            self.payload(date='2026-11-23'),
        )
        expected = f'{reverse("board", args=[self.project.pk])}?week=2026-11-23'
        self.assertEqual(response.url, expected)

    def test_deleting_keeps_the_tasks_week(self):
        task = Task.objects.create(
            project=self.project,
            discipline=self.discipline,
            title='Wireframes',
            date=date(2026, 11, 23),
            start_time=time(9, 0),
            end_time=time(10, 0),
        )
        response = self.client.post(
            reverse('task_delete', args=[self.project.pk, task.pk])
        )
        expected = f'{reverse("board", args=[self.project.pk])}?week=2026-11-23'
        self.assertEqual(response.url, expected)

    def test_new_task_defaults_to_the_viewed_week(self):
        response = self.client.get(
            f'{reverse("task_create", args=[self.project.pk])}?week=2026-11-23'
        )
        self.assertEqual(response.context['form'].initial['date'], date(2026, 11, 23))


class SeedDemoTests(TestCase):
    def test_seed_is_idempotent_and_keeps_existing_tasks(self):
        call_command('seed_demo', stdout=StringIO())
        project = Project.objects.get(name='Mobile app redesign')
        count = project.tasks.count()
        self.assertGreater(count, 0)

        extra = Task.objects.create(
            project=project,
            discipline=project.tasks.first().discipline,
            title='Keep me',
            date=date(2026, 11, 16),
            start_time=time(9, 0),
            end_time=time(10, 0),
        )
        call_command('seed_demo', stdout=StringIO())

        self.assertEqual(project.tasks.count(), count + 1)
        self.assertTrue(project.tasks.filter(pk=extra.pk).exists())

    def test_seed_refuses_a_project_owned_by_someone_else(self):
        other = User.objects.create_user('other', password='x')
        Project.objects.create(name='Mobile app redesign', owner=other)
        with self.assertRaises(CommandError):
            call_command('seed_demo', stdout=StringIO())


class TaskValidationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('sara', password='x')
        self.project = Project.objects.create(name='Demo', owner=self.user)
        self.discipline = Discipline.objects.create(
            name='QA', slug='qa', color='purple'
        )

    def build(self, **kwargs):
        defaults = {
            'project': self.project,
            'discipline': self.discipline,
            'title': 'Wireframes',
            'date': date(2026, 11, 16),  # a Monday
            'start_time': time(9, 0),
            'end_time': time(10, 0),
        }
        defaults.update(kwargs)
        return Task(**defaults)

    def test_valid_task_passes(self):
        self.build().full_clean()

    def test_end_before_start_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.build(start_time=time(11, 0), end_time=time(10, 0)).full_clean()

    def test_weekend_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.build(date=date(2026, 11, 21)).full_clean()  # Saturday

    def test_progress_follows_status(self):
        self.assertEqual(self.build(status='todo').progress, 0)
        self.assertEqual(self.build(status='doing').progress, 40)
        self.assertEqual(self.build(status='review').progress, 75)
        self.assertEqual(self.build(status='done').progress, 100)
