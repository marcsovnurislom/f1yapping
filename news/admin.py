from django.contrib import admin
from django.shortcuts import redirect
from django.utils.translation import gettext_lazy as _

from .models import Article, ArticleImage, Comment, Reaction, TelegramPost


class CommentInline(admin.TabularInline):
    model = Comment
    extra = 0
    fields = ("author", "text", "created_at", "is_hidden")
    readonly_fields = ("author", "created_at")


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    """The admin is where articles are deleted for good; on the site "delete" means the archive."""

    list_display = ("title", "author", "status", "lang", "stamp", "published_at", "is_demo")
    list_filter = ("status", "lang", "stamp", "is_demo")
    search_fields = ("title", "lead")
    date_hierarchy = "created_at"
    autocomplete_fields = ("author",)  # search by login instead of typing a user id
    filter_horizontal = ("drivers", "teams")
    readonly_fields = ("slug", "created_at", "updated_at", "body")
    inlines = [CommentInline]
    actions = ["archive_selected"]

    def add_view(self, request, form_url="", extra_context=None):
        """Articles are written in the site's editor (text, pictures, cover crop), not here."""
        return redirect("news:write")

    @admin.action(description=_("Убрать в архив"))
    def archive_selected(self, request, queryset):
        queryset.update(status=Article.Status.ARCHIVED)


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("article", "author", "short", "created_at", "is_hidden")
    list_filter = ("is_hidden",)
    list_editable = ("is_hidden",)
    search_fields = ("text", "author__username")
    raw_id_fields = ("article", "author")

    @admin.display(description=_("текст"))
    def short(self, obj):
        return obj.text[:80]


@admin.register(Reaction)
class ReactionAdmin(admin.ModelAdmin):
    list_display = ("article", "user", "kind", "created_at")
    list_filter = ("kind",)
    raw_id_fields = ("article", "user")


@admin.register(ArticleImage)
class ArticleImageAdmin(admin.ModelAdmin):
    list_display = ("file", "width", "height", "uploaded_by", "created_at")


@admin.register(TelegramPost)
class TelegramPostAdmin(admin.ModelAdmin):
    list_display = ("article", "status", "attempts", "created_at", "sent_at")
    list_filter = ("status",)
    readonly_fields = ("article", "status", "attempts", "message_id", "error", "created_at", "sent_at")
    actions = ("retry",)

    @admin.action(description=_("Отправить ещё раз"))
    def retry(self, request, queryset):
        queryset.exclude(status=TelegramPost.Status.SENT).update(
            status=TelegramPost.Status.PENDING, attempts=0, error=""
        )
