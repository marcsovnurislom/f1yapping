from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.utils.translation import gettext_lazy as _

from .models import User


class SignupForm(UserCreationForm):
    """Username and password only: no e-mail is asked for or stored."""

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username",)
        help_texts = {
            "username": _("Латиница, цифры и @ . + - _, до 150 символов. Его увидят под комментариями.")
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = _("Логин")
        self.fields["username"].widget.attrs.update(autocomplete="username", autocapitalize="none")
        self.fields["password1"].help_text = _("Не короче 8 символов, не только цифры и не «qwerty123».")


class LoginForm(AuthenticationForm):
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": _("Логин или пароль не подходят. Регистр букв важен."),
    }
    username = forms.CharField(
        label=_("Логин"), widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"})
    )
