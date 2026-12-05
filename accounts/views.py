from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme

from .forms import LoginForm, SignupForm
from .roles import is_admin, is_author, role_label


def _next_url(request: HttpRequest, default: str) -> str:
    target = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        return target
    return default


def signup(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        return redirect("accounts:profile")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return redirect(_next_url(request, reverse_lazy("accounts:profile")))
    return render(request, "accounts/signup.html", {"form": form, "next": _next_url(request, "")})


class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


class LogoutView(auth_views.LogoutView):
    next_page = reverse_lazy("core:home")


@login_required
def profile(request: HttpRequest) -> HttpResponse:
    user = request.user
    context = {"role": role_label(user), "can_write": is_author(user), "can_admin": is_admin(user)}
    if context["can_write"]:
        from news.models import Article

        context["article_counts"] = Article.objects.counts_by_status(author=user)
    return render(request, "accounts/profile.html", context)


def locked(request: HttpRequest, credentials=None, *args, **kwargs) -> HttpResponse:
    """django-axes: too many wrong passwords from this login or address."""
    return render(request, "accounts/locked.html", status=429)
