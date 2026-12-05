"""Who may do what with news. Checked on the server in every view, not only by hiding buttons."""

from accounts.roles import is_admin, is_author

from .models import Article, Comment


def can_write(user) -> bool:
    return is_author(user)


def can_edit(user, article: Article) -> bool:
    return is_admin(user) or (is_author(user) and article.author_id == user.pk)


def can_see(user, article: Article) -> bool:
    """Readers see public articles; drafts, schedules and the archive only their author and admins."""
    return article.is_public or can_edit(user, article)


def can_change_comment(user, comment: Comment) -> bool:
    return user.is_authenticated and comment.author_id == user.pk and not comment.is_hidden


def can_moderate(user) -> bool:
    return is_admin(user)
