from datetime import time, timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Discipline, EmailOTP, Membership, Project
from core.services import verify_otp
from tasks.models import Task


@override_settings(RECAPTCHA_ENABLED=False, SIGNUP_RATE_LIMIT=1000)
class AuthFlowTests(TestCase):
    def test_signup_creates_an_inactive_account_and_emails_a_code(self):
        response = self.client.post(
            reverse('signup'),
            {
                'username': 'newbie',
                'email': 'newbie@example.com',
                'password1': 'a-very-long-passphrase',
                'password2': 'a-very-long-passphrase',
            },
        )
        self.assertRedirects(response, reverse('verify_otp'))
        user = User.objects.get(username='newbie')
        self.assertFalse(user.is_active)
        self.assertEqual(user.email, 'newbie@example.com')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('newbie@example.com', mail.outbox[0].to)
        self.assertEqual(
            int(self.client.session['pending_user']), user.pk
        )
        self.assertTrue(EmailOTP.objects.filter(user=user).exists())

    def test_signup_requires_an_email(self):
        response = self.client.post(
            reverse('signup'),
            {
                'username': 'noemail',
                'email': '',
                'password1': 'a-very-long-passphrase',
                'password2': 'a-very-long-passphrase',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='noemail').exists())

    def test_honeypot_blocks_the_signup(self):
        response = self.client.post(
            reverse('signup'),
            {
                'username': 'robot',
                'email': 'robot@example.com',
                'password1': 'a-very-long-passphrase',
                'password2': 'a-very-long-passphrase',
                'website': 'http://spam.example',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='robot').exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_login_page_renders(self):
        self.assertEqual(self.client.get(reverse('login')).status_code, 200)

    @override_settings(SIGNUP_RATE_LIMIT=1)
    def test_signup_is_rate_limited_per_ip(self):
        cache.clear()
        payload = {
            'username': 'first',
            'email': 'first@example.com',
            'password1': 'a-very-long-passphrase',
            'password2': 'a-very-long-passphrase',
        }
        self.client.post(reverse('signup'), payload)
        second = dict(payload, username='second', email='second@example.com')
        response = self.client.post(reverse('signup'), second, follow=True)
        self.assertContains(response, 'Too many signups')
        self.assertFalse(User.objects.filter(username='second').exists())

    def test_home_requires_login(self):
        response = self.client.get(reverse('home'))
        self.assertRedirects(response, f"{reverse('login')}?next=/")


@override_settings(RECAPTCHA_ENABLED=False)
class OTPFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            'pending', email='pending@example.com', password='x', is_active=False
        )
        self.code = 'K7M2QP'
        self.otp = EmailOTP.objects.create(
            user=self.user,
            code_hash=make_password(self.code),
            expires_at=timezone.now() + timedelta(minutes=10),
        )
        session = self.client.session
        session['pending_user'] = self.user.pk
        session.save()

    def test_verifying_activates_and_logs_in(self):
        response = self.client.post(reverse('verify_otp'), {'code': self.code.lower()})
        self.assertRedirects(response, reverse('project_list'))
        self.user.refresh_from_db()
        self.otp.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.assertIsNotNone(self.otp.consumed_at)
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)
        self.assertNotIn('pending_user', self.client.session)

    def test_a_code_cannot_be_used_twice(self):
        first = verify_otp(self.user, self.code)
        self.assertTrue(first.ok)
        second = verify_otp(self.user, self.code)
        self.assertFalse(second.ok)
        self.assertEqual(second.reason, 'missing')

    def test_wrong_code_is_counted(self):
        self.client.post(reverse('verify_otp'), {'code': 'AAAAAA'})
        self.otp.refresh_from_db()
        self.assertEqual(self.otp.attempts, 1)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

    def test_five_wrong_codes_lock_the_otp(self):
        for _ in range(settings.OTP_MAX_ATTEMPTS):
            self.client.post(reverse('verify_otp'), {'code': 'AAAAAA'})
        self.otp.refresh_from_db()
        self.assertEqual(self.otp.attempts, settings.OTP_MAX_ATTEMPTS)
        # Even the correct code no longer works.
        self.client.post(reverse('verify_otp'), {'code': self.code})
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

    def test_expired_code_is_rejected(self):
        self.otp.expires_at = timezone.now() - timedelta(seconds=1)
        self.otp.save(update_fields=['expires_at'])
        response = self.client.post(reverse('verify_otp'), {'code': self.code})
        self.assertContains(response, 'expired')
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

    def test_resend_is_rate_limited(self):
        response = self.client.post(reverse('resend_code'), follow=True)
        self.assertContains(response, 'Another code is available')
        self.assertEqual(EmailOTP.objects.filter(user=self.user).count(), 1)

    def test_resend_after_the_cooldown_issues_a_new_code(self):
        self.otp.created_at = timezone.now() - timedelta(
            seconds=settings.OTP_RESEND_SECONDS + 1
        )
        self.otp.save(update_fields=['created_at'])
        response = self.client.post(reverse('resend_code'), follow=True)
        self.assertContains(response, 'new code is on its way')
        self.assertEqual(EmailOTP.objects.filter(user=self.user).count(), 2)
        self.otp.refresh_from_db()
        self.assertIsNotNone(self.otp.consumed_at)

    def test_unverified_login_sends_a_code_and_redirects(self):
        self.otp.created_at = timezone.now() - timedelta(
            seconds=settings.OTP_RESEND_SECONDS + 1
        )
        self.otp.save(update_fields=['created_at'])
        response = self.client.post(
            reverse('login'),
            {'username': 'pending', 'password': 'x'},
            follow=True,
        )
        self.assertContains(response, 'Confirm your email first')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            int(self.client.session['pending_user']), self.user.pk
        )

    def test_unverified_login_does_not_spam_codes(self):
        self.client.post(
            reverse('login'), {'username': 'pending', 'password': 'x'}
        )
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(
            int(self.client.session['pending_user']), self.user.pk
        )

    def test_verify_page_without_a_pending_user_goes_to_signup(self):
        self.client.logout()
        response = self.client.get(reverse('verify_otp'))
        self.assertRedirects(response, reverse('signup'))


@override_settings(
    RECAPTCHA_ENABLED=True,
    RECAPTCHA_SECRET_KEY='test-secret',
    RECAPTCHA_SITE_KEY='test-site-key',
    SIGNUP_RATE_LIMIT=1000,
)
class RecaptchaTests(TestCase):
    def payload(self):
        return {
            'username': 'captcha',
            'email': 'captcha@example.com',
            'password1': 'a-very-long-passphrase',
            'password2': 'a-very-long-passphrase',
        }

    def test_missing_token_is_rejected(self):
        response = self.client.post(reverse('signup'), self.payload())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'complete the reCAPTCHA')
        self.assertFalse(User.objects.filter(username='captcha').exists())

    def test_signup_page_includes_the_widget(self):
        response = self.client.get(reverse('signup'))
        self.assertContains(response, 'g-recaptcha')
        self.assertContains(response, 'recaptcha/api.js')

    @override_settings(RECAPTCHA_ENABLED=False)
    def test_kill_switch_skips_the_check(self):
        response = self.client.post(reverse('signup'), self.payload())
        self.assertRedirects(response, reverse('verify_otp'))
        self.assertTrue(User.objects.filter(username='captcha').exists())


@override_settings(RECAPTCHA_ENABLED=False)
class DemoAccountTests(TestCase):
    def test_demo_users_are_usable_without_email(self):
        from django.core.management import call_command

        call_command('seed_demo', verbosity=0)
        user = User.objects.get(username='piter')
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_superuser)
        self.assertTrue(self.client.login(username='piter', password='mika12345'))


class ProjectFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('owner', password='x')

    def test_creating_a_project_makes_you_owner(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse('project_create'), {'name': 'Alpha'})
        project = Project.objects.get(name='Alpha')
        self.assertRedirects(response, reverse('board', args=[project.pk]))
        membership = project.memberships.get(user=self.user)
        self.assertEqual(membership.role, Membership.ROLE_OWNER)
        self.assertEqual(project.owner, self.user)
        self.assertEqual(len(project.invite_code), 8)

    def test_join_with_invite_code(self):
        owner = User.objects.create_user('boss', password='x')
        project = Project.objects.create(name='Beta', owner=owner)
        Membership.objects.create(
            project=project, user=owner, role=Membership.ROLE_OWNER
        )
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('project_join'), {'invite_code': project.invite_code.lower()}
        )
        self.assertRedirects(response, reverse('board', args=[project.pk]))
        self.assertTrue(project.memberships.filter(user=self.user).exists())

    def test_bad_invite_code_is_reported(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('project_join'), {'invite_code': 'NOPE1234'}, follow=True
        )
        self.assertContains(response, 'No project uses that invite code')

    def test_non_members_cannot_open_a_board(self):
        owner = User.objects.create_user('boss', password='x')
        project = Project.objects.create(name='Secret', owner=owner)
        self.client.force_login(self.user)
        self.assertEqual(
            self.client.get(reverse('board', args=[project.pk])).status_code, 404
        )

    def test_removing_a_member_clears_their_assignments(self):
        member = User.objects.create_user('member', password='x')
        project = Project.objects.create(name='Gamma', owner=self.user)
        Membership.objects.create(project=project, user=self.user,
                                  role=Membership.ROLE_OWNER)
        Membership.objects.create(project=project, user=member)
        task = Task.objects.create(
            project=project,
            discipline=Discipline.objects.get(slug='design'),
            title='Shared work',
            date='2026-11-16',
            start_time=time(9, 0),
            end_time=time(10, 0),
        )
        task.assignees.set([member, self.user])

        self.client.force_login(self.user)
        self.client.post(reverse('member_remove', args=[project.pk, member.pk]))

        self.assertFalse(
            project.memberships.filter(user=member).exists()
        )
        task.refresh_from_db()
        self.assertNotIn(member, task.assignees.all())
        self.assertIn(self.user, task.assignees.all())
        # The task itself is untouched.
        self.assertTrue(Task.objects.filter(pk=task.pk).exists())

    def test_remove_member_model_method_protects_the_owner(self):
        project = Project.objects.create(name='Gamma', owner=self.user)
        Membership.objects.create(project=project, user=self.user,
                                  role=Membership.ROLE_OWNER)
        with self.assertRaises(ValueError):
            project.remove_member(self.user.pk)
        self.assertTrue(project.memberships.filter(user=self.user).exists())

    def test_admin_created_project_adds_the_owner_as_a_member(self):
        root = User.objects.create_superuser('root', 'root@example.com', 'x')
        self.client.force_login(root)
        response = self.client.post(
            reverse('admin:core_project_add'),
            {
                'name': 'AdminProj',
                'owner': root.pk,
                'memberships-TOTAL_FORMS': '0',
                'memberships-INITIAL_FORMS': '0',
                'memberships-MIN_NUM_FORMS': '0',
                'memberships-MAX_NUM_FORMS': '1000',
                '_save': 'Save',
            },
        )
        self.assertIn(response.status_code, (200, 302))
        project = Project.objects.get(name='AdminProj')
        self.assertTrue(
            project.memberships.filter(user=root, role=Membership.ROLE_OWNER).exists()
        )
        # ...and the owner is no longer 404'd.
        self.assertEqual(
            self.client.get(reverse('board', args=[project.pk])).status_code, 200
        )

    def test_only_the_owner_can_delete_a_project(self):
        owner = User.objects.create_user('boss', password='x')
        project = Project.objects.create(name='Gamma', owner=owner)
        Membership.objects.create(project=project, user=owner)
        Membership.objects.create(project=project, user=self.user)

        self.client.force_login(self.user)
        self.assertEqual(
            self.client.get(reverse('project_delete', args=[project.pk])).status_code,
            403,
        )

        self.client.force_login(owner)
        self.client.post(reverse('project_delete', args=[project.pk]))
        self.assertFalse(Project.objects.filter(pk=project.pk).exists())


class BoardTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('sara', password='x')
        self.project = Project.objects.create(name='Delta', owner=self.user)
        Membership.objects.create(
            project=self.project, user=self.user, role=Membership.ROLE_OWNER
        )
        self.discipline = Discipline.objects.get(slug='design')

    def make_task(self, **kwargs):
        defaults = {
            'project': self.project,
            'discipline': self.discipline,
            'title': 'Wireframes',
            'status': 'doing',
            'date': '2026-11-16',
            'start_time': time(9, 0),
            'end_time': time(10, 30),
        }
        defaults.update(kwargs)
        return Task.objects.create(**defaults)

    def test_board_renders_tasks_and_progress(self):
        self.make_task()
        self.make_task(title='Second', status='done', start_time=time(13, 0),
                       end_time=time(14, 0), date='2026-11-17')
        self.client.force_login(self.user)
        response = self.client.get(
            reverse('board', args=[self.project.pk]) + '?week=2026-11-16'
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Wireframes')
        self.assertContains(response, 'Second')
        # one task at 40%, one at 100% -> 70%
        self.assertEqual(response.context['stats']['overall'], 70)

    def test_creating_a_task(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('task_create', args=[self.project.pk]),
            {
                'title': 'New thing',
                'discipline': self.discipline.pk,
                'description': '',
                'status': 'doing',
                'date': '2026-11-18',
                'start_time': '10:00',
                'end_time': '11:00',
                'assignees': [self.user.pk],
            },
        )
        self.assertRedirects(
            response,
            f'{reverse("board", args=[self.project.pk])}?week=2026-11-16',
        )
        task = Task.objects.get(title='New thing')
        self.assertEqual(task.project, self.project)
        self.assertEqual(task.created_by, self.user)
        self.assertEqual(list(task.assignees.all()), [self.user])

    def test_weekend_dates_are_rejected(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('task_create', args=[self.project.pk]),
            {
                'title': 'Weekend work',
                'discipline': self.discipline.pk,
                'status': 'todo',
                'date': '2026-11-21',  # Saturday
                'start_time': '10:00',
                'end_time': '11:00',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Task.objects.filter(title='Weekend work').exists())
        self.assertContains(response, 'Pick a weekday')

    def test_editing_a_task(self):
        task = self.make_task()
        self.client.force_login(self.user)
        self.client.post(
            reverse('task_edit', args=[self.project.pk, task.pk]),
            {
                'title': 'Renamed',
                'discipline': self.discipline.pk,
                'status': 'done',
                'date': '2026-11-16',
                'start_time': '09:00',
                'end_time': '10:30',
            },
        )
        task.refresh_from_db()
        self.assertEqual(task.title, 'Renamed')
        self.assertEqual(task.status, 'done')

    def test_deleting_a_task(self):
        task = self.make_task()
        self.client.force_login(self.user)
        self.client.post(reverse('task_delete', args=[self.project.pk, task.pk]))
        self.assertFalse(Task.objects.filter(pk=task.pk).exists())

    def test_empty_week_shows_a_hint(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse('board', args=[self.project.pk]) + '?week=2030-01-07'
        )
        self.assertContains(response, 'Nothing scheduled this week')
