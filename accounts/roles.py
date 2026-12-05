"""Roles are Django groups: Reader (everyone who signs up), Author (writes news), Admin (runs the site).

The groups and their permissions are (re)created after every `migrate`, so a fresh database has
them without a data migration that would run before the news permissions exist.
"""

from __future__ import annotations

READER, AUTHOR, ADMIN = "Reader", "Author", "Admin"

# Permissions per role, as "app_label.codename". Authors work through the site, not the admin.
ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    READER: (),
    AUTHOR: (),
    ADMIN: (
        "news.view_article",
        "news.change_article",
        "news.delete_article",
        "news.view_comment",
        "news.change_comment",
        "news.delete_comment",
        "news.view_reaction",
        "accounts.view_user",
        "accounts.change_user",
    ),
}


def role_names(user) -> set[str]:
    """The user's group names, read once per request object."""
    if not getattr(user, "is_authenticated", False):
        return set()
    cached = getattr(user, "_role_names", None)
    if cached is None:
        cached = set(user.groups.values_list("name", flat=True))
        user._role_names = cached
    return cached


def is_admin(user) -> bool:
    return bool(getattr(user, "is_authenticated", False)) and (user.is_superuser or ADMIN in role_names(user))


def is_author(user) -> bool:
    return is_admin(user) or AUTHOR in role_names(user)


def role_label(user) -> str:
    from django.utils.translation import gettext as _

    if is_admin(user):
        return _("Админ")
    if is_author(user):
        return _("Автор")
    return _("Читатель")


def ensure_roles(**kwargs) -> None:
    """post_migrate: create the three groups and give each its permissions (idempotent)."""
    from django.contrib.auth.models import Group, Permission

    for name, perms in ROLE_PERMISSIONS.items():
        group, _ = Group.objects.get_or_create(name=name)
        wanted = []
        for perm in perms:
            app_label, codename = perm.split(".")
            found = Permission.objects.filter(content_type__app_label=app_label, codename=codename).first()
            if found:
                wanted.append(found)
        group.permissions.add(*wanted)
