from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from .models import Project


class SignupForm(UserCreationForm):
    """Account details only — the email has to be real, it carries the code."""

    email = forms.EmailField(
        required=True,
        help_text='We send a 6-character code here to confirm it is yours.',
    )

    # Bot trap: invisible to people, irresistible to naive form-fillers.
    website = forms.CharField(
        required=False,
        widget=forms.TextInput(
            attrs={
                'class': 'hp-field',
                'tabindex': '-1',
                'autocomplete': 'off',
                'aria-hidden': 'true',
            }
        ),
    )

    class Meta:
        model = User
        fields = ('username', 'email')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Django's default is a four-item <ul> of password rules, which turns
        # the signup card into a wall of text. One line says the same thing.
        self.fields['password1'].help_text = (
            'At least 8 characters. Avoid common passwords and your username.'
        )
        self.fields['password2'].help_text = ''

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('website'):
            raise ValidationError('Something went wrong. Please try again.')
        return cleaned


class VerifyCodeForm(forms.Form):
    code = forms.CharField(
        max_length=6,
        min_length=6,
        label='Verification code',
        widget=forms.TextInput(
            attrs={
                'class': 'otp-input',
                'autocomplete': 'one-time-code',
                'autocapitalize': 'characters',
                'spellcheck': 'false',
                'placeholder': '······',
                'autofocus': True,
                'aria-describedby': 'otp-help',
            }
        ),
    )

    def clean_code(self):
        return self.cleaned_data['code'].strip().upper()


class MikaAuthenticationForm(AuthenticationForm):
    """Stashes an unverified account so the login view can send a new code.

    Django's ModelBackend refuses inactive users before the form ever sees
    them, so the check happens here: correct password plus inactive account
    means "you still owe us a code", not "wrong password".
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.inactive_user = None

    def clean(self):
        username = self.cleaned_data.get('username')
        password = self.cleaned_data.get('password')
        if username and password:
            user = User.objects.filter(username=username).first()
            if (
                user is not None
                and not user.is_active
                and user.check_password(password)
            ):
                self.inactive_user = user
                raise ValidationError(
                    self.error_messages['inactive'], code='inactive'
                )
        return super().clean()


class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        fields = ('name',)
        widgets = {
            'name': forms.TextInput(
                attrs={'placeholder': 'e.g. Mobile app redesign', 'autofocus': True}
            )
        }


class JoinForm(forms.Form):
    invite_code = forms.CharField(
        max_length=8,
        label='Invite code',
        widget=forms.TextInput(
            attrs={'placeholder': 'A1B2C3D4', 'class': 'input input--code'}
        ),
    )

    def clean_invite_code(self):
        code = self.cleaned_data['invite_code'].strip().upper()
        if not Project.objects.filter(invite_code=code).exists():
            raise forms.ValidationError('No project uses that invite code.')
        return code

    def get_project(self):
        return Project.objects.get(invite_code=self.cleaned_data['invite_code'])
