"""Signup verification: one-time codes, email delivery and reCAPTCHA checks.

Everything that talks to the outside world (SMTP, Google) lives here so the
views stay readable and the logic stays testable without a browser.
"""

import json
import logging
import secrets
import string
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils import timezone

from .models import EmailOTP

logger = logging.getLogger(__name__)

# A-Z and 0-9, like the course reference, so the code is easy to read out loud.
CODE_ALPHABET = string.ascii_uppercase + string.digits


@dataclass
class OTPResult:
    """Outcome of a verification attempt, with enough detail for a message."""

    ok: bool
    reason: str = 'ok'
    attempts_left: int = 0


def generate_code():
    return ''.join(secrets.choice(CODE_ALPHABET) for _ in range(settings.OTP_LENGTH))


def issue_otp(user, purpose=EmailOTP.PURPOSE_SIGNUP):
    """Invalidate older codes, create a fresh one and email it to the user."""
    EmailOTP.objects.filter(
        user=user, purpose=purpose, consumed_at__isnull=True
    ).update(consumed_at=timezone.now())

    code = generate_code()
    otp = EmailOTP.objects.create(
        user=user,
        purpose=purpose,
        code_hash=make_password(code),
        expires_at=timezone.now() + timedelta(minutes=settings.OTP_TTL_MINUTES),
    )

    body = render_to_string(
        'email/otp.txt',
        {
            'user': user,
            'code': code,
            'ttl_minutes': settings.OTP_TTL_MINUTES,
        },
    )
    send_mail(
        'Your Mika verification code',
        body,
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        fail_silently=False,
    )
    logger.info('Issued %s code for %s', purpose, user.username)
    return otp


def verify_otp(user, code, purpose=EmailOTP.PURPOSE_SIGNUP):
    """Check a submitted code. Wrong guesses are counted on the row itself."""
    otp = (
        EmailOTP.objects.filter(
            user=user, purpose=purpose, consumed_at__isnull=True
        )
        .order_by('-created_at')
        .first()
    )
    if otp is None:
        return OTPResult(False, 'missing')
    if otp.is_expired:
        return OTPResult(False, 'expired')
    if otp.attempts_left <= 0:
        return OTPResult(False, 'locked')

    if not check_password((code or '').strip().upper(), otp.code_hash):
        otp.attempts += 1
        otp.save(update_fields=['attempts'])
        return OTPResult(False, 'invalid', otp.attempts_left)

    otp.consumed_at = timezone.now()
    otp.save(update_fields=['consumed_at'])
    return OTPResult(True, 'ok', otp.attempts_left)


def seconds_until_resend(user, purpose=EmailOTP.PURPOSE_SIGNUP):
    """How long the user still has to wait before another code is sent."""
    latest = (
        EmailOTP.objects.filter(user=user, purpose=purpose)
        .order_by('-created_at')
        .first()
    )
    if latest is None:
        return 0
    elapsed = (timezone.now() - latest.created_at).total_seconds()
    return max(0, int(settings.OTP_RESEND_SECONDS - elapsed))


def recaptcha_valid(request):
    """Server-side check of the reCAPTCHA v2 token.

    Returns True when the feature is disabled or has no secret configured, so
    the project runs out of the box with the console backend and test keys.
    """
    if not settings.RECAPTCHA_ENABLED:
        return True
    secret = settings.RECAPTCHA_SECRET_KEY
    if not secret:
        return True

    token = request.POST.get('g-recaptcha-response', '').strip()
    if not token:
        return False

    payload = urllib.parse.urlencode(
        {
            'secret': secret,
            'response': token,
            'remoteip': request.META.get('REMOTE_ADDR', ''),
        }
    ).encode()

    try:
        with urllib.request.urlopen(
            'https://www.google.com/recaptcha/api/siteverify',
            payload,
            timeout=10,
        ) as response:
            result = json.loads(response.read().decode('utf-8'))
    except Exception:
        # Google unreachable: school firewall, offline demo, no DNS. Let the
        # request through rather than making signup impossible. This is a
        # deliberate availability trade-off.
        logger.warning('reCAPTCHA unreachable; allowing the request through')
        return True

    return bool(result.get('success'))


def rate_limited(key, limit, window_seconds):
    """Fixed-window counter in the default cache. True when over the limit."""
    bucket = f'rl:{key}:{int(time.time() // window_seconds)}'
    if cache.add(bucket, 1, window_seconds):
        return False
    try:
        count = cache.incr(bucket)
    except ValueError:
        # Key expired between add() and incr().
        cache.set(bucket, 1, window_seconds)
        return False
    return count > limit


def signup_rate_limited(request):
    ip = request.META.get('REMOTE_ADDR', 'unknown')
    return rate_limited(
        f'signup:{ip}', limit=settings.SIGNUP_RATE_LIMIT, window_seconds=3600
    )
