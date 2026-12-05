from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """Project user. Created before the first migration so it can grow later
    (avatar, bio, prediction stats) without a painful swap. Login is by username
    and password only; roles (Reader / Author / Admin) are Django groups, added in stage 5."""

    class Meta(AbstractUser.Meta):
        swappable = "AUTH_USER_MODEL"
