import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import (
    JoinForm,
    MikaAuthenticationForm,
    ProjectForm,
    SignupForm,
    VerifyCodeForm,
)
from .models import Discipline, Membership, Project
from .services import (
    issue_otp,
    recaptcha_valid,
    seconds_until_resend,
    signup_rate_limited,
    verify_otp,
)

SESSION_PENDING_USER = 'pending_user'

logger = logging.getLogger(__name__)


def _send_code(user):
    """Email a fresh code. False means the mail server refused, not the user."""
    try:
        issue_otp(user)
    except Exception:
        logger.exception('Could not send a verification email to %s', user.email)
        return False
    return True


# ---------------------------------------------------------------- accounts --


class MikaLoginView(LoginView):
    """Normal login — except an unverified account gets a fresh code instead."""

    template_name = 'registration/login.html'
    authentication_form = MikaAuthenticationForm

    def form_invalid(self, form):
        user = form.inactive_user
        if user is not None:
            if seconds_until_resend(user) == 0 and _send_code(user):
                messages.info(
                    self.request,
                    'Confirm your email first — we just sent you a new code.',
                )
            else:
                messages.info(
                    self.request,
                    'Confirm your email first. Check your inbox for the code.',
                )
            self.request.session[SESSION_PENDING_USER] = user.pk
            return redirect('verify_otp')
        return super().form_invalid(form)


def _signup_context(form):
    return {
        'form': form,
        'recaptcha_site_key': settings.RECAPTCHA_SITE_KEY,
        'recaptcha_enabled': settings.RECAPTCHA_ENABLED,
    }


def signup(request):
    if request.user.is_authenticated:
        return redirect('home')

    form = SignupForm(request.POST or None)

    if request.method == 'POST':
        if signup_rate_limited(request):
            messages.error(
                request, 'Too many signups from here. Please try again later.'
            )
            return redirect('signup')

        if not recaptcha_valid(request):
            form.add_error(None, 'Please complete the reCAPTCHA.')
            return render(
                request, 'registration/signup.html', _signup_context(form)
            )

        if form.is_valid():
            user = form.save(commit=False)
            user.is_active = False
            user.save()
            if _send_code(user):
                messages.info(request, f'We sent a code to {user.email}.')
            else:
                messages.error(
                    request,
                    'Your account was created, but the email could not be '
                    'sent. Check the server email settings, then resend.',
                )
            request.session[SESSION_PENDING_USER] = user.pk
            return redirect('verify_otp')

    return render(request, 'registration/signup.html', _signup_context(form))


def _pending_user(request):
    """The half-created account waiting for its code, if any."""
    user_id = request.session.get(SESSION_PENDING_USER)
    if not user_id:
        return None
    return User.objects.filter(pk=user_id, is_active=False).first()


def _otp_error_message(result):
    if result.reason == 'expired':
        return 'That code has expired. Send yourself a new one.'
    if result.reason == 'locked':
        return 'Too many wrong attempts. Send yourself a new code.'
    if result.reason == 'missing':
        return 'There is no code waiting. Send yourself a new one.'
    if result.attempts_left:
        return f'That code is not right. {result.attempts_left} tries left.'
    return 'That code is not right.'


def verify_code(request):
    user = _pending_user(request)
    if user is None:
        messages.error(request, 'Start by creating an account.')
        return redirect('signup')

    form = VerifyCodeForm(request.POST or None)

    if request.method == 'POST' and form.is_valid():
        result = verify_otp(user, form.cleaned_data['code'])
        if result.ok:
            user.is_active = True
            user.save(update_fields=['is_active'])
            request.session.pop(SESSION_PENDING_USER, None)
            login(
                request,
                user,
                backend='django.contrib.auth.backends.ModelBackend',
            )
            messages.success(request, 'Email confirmed. Welcome to Mika.')
            return redirect('project_list')
        messages.error(request, _otp_error_message(result))

    return render(
        request,
        'registration/verify_otp.html',
        {
            'form': form,
            'email': user.email,
            'resend_in': seconds_until_resend(user),
            'ttl_minutes': settings.OTP_TTL_MINUTES,
        },
    )


@require_POST
def resend_code(request):
    user = _pending_user(request)
    if user is None:
        messages.error(request, 'Start by creating an account.')
        return redirect('signup')

    wait = seconds_until_resend(user)
    if wait:
        # The page already shows "Another code is available in N seconds",
        # so no message is needed here.
        return redirect('verify_otp')

    if not _send_code(user):
        messages.error(
            request,
            'We could not send the email. Check the server email settings.',
        )
        return redirect('verify_otp')

    messages.success(request, f'A new code is on its way to {user.email}.')
    return redirect('verify_otp')


# ------------------------------------------------------------------ pages --


@login_required
def home(request):
    last_id = request.session.get('last_project')
    if last_id and Project.objects.filter(
        pk=last_id, memberships__user=request.user
    ).exists():
        return redirect('board', project_id=last_id)
    return redirect('project_list')


def get_project(user, pk):
    """Fetch a project the given user belongs to, or 404."""
    return get_object_or_404(
        Project.objects.filter(memberships__user=user), pk=pk
    )


@login_required
def project_list(request):
    projects = (
        Project.objects.filter(memberships__user=request.user)
        .select_related('owner')
        .prefetch_related('memberships')
    )
    join_form = JoinForm()
    return render(
        request,
        'core/project_list.html',
        {'projects': projects, 'join_form': join_form},
    )


@login_required
def project_create(request):
    form = ProjectForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            project = form.save(commit=False)
            project.owner = request.user
            project.save()
            Membership.objects.create(
                project=project,
                user=request.user,
                role=Membership.ROLE_OWNER,
            )
        messages.success(request, f'“{project.name}” created.')
        return redirect('board', project_id=project.pk)
    return render(request, 'core/project_form.html', {'form': form})


@login_required
def project_join(request):
    if request.method != 'POST':
        return redirect('project_list')
    form = JoinForm(request.POST)
    if not form.is_valid():
        messages.error(request, form.errors['invite_code'][0])
        return redirect('project_list')
    project = form.get_project()
    _, created = Membership.objects.get_or_create(
        project=project, user=request.user
    )
    if created:
        messages.success(request, f'Joined “{project.name}”.')
    else:
        messages.info(request, f'You are already in “{project.name}”.')
    return redirect('board', project_id=project.pk)


@login_required
def members(request, pk):
    project = get_project(request.user, pk)
    return render(
        request,
        'core/members.html',
        {
            'project': project,
            'memberships': project.memberships.select_related('user'),
            'can_manage': project.is_owner(request.user),
        },
    )


@login_required
def member_remove(request, pk, user_id):
    project = get_project(request.user, pk)
    if not project.is_owner(request.user):
        raise PermissionDenied
    if request.method == 'POST':
        if user_id == project.owner_id:
            messages.error(request, 'The owner cannot be removed.')
        else:
            # Clears membership AND unassigns them from this project's tasks.
            project.remove_member(user_id)
            messages.success(request, 'Member removed.')
    return redirect('project_members', pk=project.pk)


@login_required
def project_delete(request, pk):
    project = get_project(request.user, pk)
    if not project.is_owner(request.user):
        raise PermissionDenied
    if request.method == 'POST':
        name = project.name
        project.delete()
        messages.success(request, f'“{name}” deleted.')
        return redirect('project_list')
    return render(request, 'core/project_confirm_delete.html', {'project': project})


@login_required
def styleguide(request):
    """Dev-only page: every token and component in one place."""
    if not request.user.is_staff:
        raise PermissionDenied
    return render(
        request,
        'styleguide.html',
        {'disciplines': Discipline.objects.all(), 'today': timezone.localdate()},
    )
