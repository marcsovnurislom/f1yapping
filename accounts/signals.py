from django.contrib.auth.models import Group
from django.db.models.signals import m2m_changed, post_save
from django.dispatch import receiver

from .models import User
from .roles import ADMIN, READER


@receiver(post_save, sender=User)
def new_users_are_readers(sender, instance: User, created: bool, raw: bool = False, **kwargs):
    if created and not raw:
        group, _ = Group.objects.get_or_create(name=READER)
        instance.groups.add(group)


@receiver(m2m_changed, sender=User.groups.through)
def admins_can_open_the_admin(sender, instance, action: str, pk_set, **kwargs):
    """Putting someone in the Admin group is enough: they also get into /admin/."""
    if action != "post_add" or not isinstance(instance, User) or instance.is_staff:
        return
    if Group.objects.filter(pk__in=pk_set, name=ADMIN).exists():
        User.objects.filter(pk=instance.pk).update(is_staff=True)
        instance.is_staff = True
