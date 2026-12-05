from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from accounts.models import User
from accounts.roles import is_admin, is_author

from . import selectors, seo, services
from .forms import ArticleForm, CommentForm
from .models import Article, Comment, Reaction, reaction_counts
from .permissions import can_change_comment, can_edit, can_moderate, can_see, can_write

PAGE_SIZE = 12


def article_list(request: HttpRequest) -> HttpResponse:
    """The feed: newest first, 12 per page, filters by language, driver and team.
    "Load more" asks for the next page over HTMX and gets only the cards and the next button."""
    flt = selectors.FeedFilter.from_query(request.GET)
    page = Paginator(selectors.feed(flt), PAGE_SIZE).get_page(request.GET.get("page"))
    context = {
        "page": page,
        "flt": flt,
        "lang": flt.lang,
        "lang_all": flt.query(lang=""),
        "lang_ru": flt.query(lang="ru"),
        "lang_en": flt.query(lang="en"),
        "more_query": flt.query(page=page.next_page_number()) if page.has_next() else "",
        "photo_credits": selectors.photo_credits(page.object_list),
        **selectors.tag_choices(),
    }
    context["driver"] = next((d for d in context["drivers"] if d.api_id == flt.driver), None)
    context["team"] = next((t for t in context["teams"] if t.api_id == flt.team), None)
    if request.htmx and request.GET.get("more"):
        return render(request, "news/_feed_page.html", context)
    return render(request, "news/list.html", context)


def search(request: HttpRequest) -> HttpResponse:
    q = request.GET.get("q", "").strip()
    results = selectors.search(q) if q else Article.objects.none()
    page = Paginator(results, PAGE_SIZE).get_page(request.GET.get("page"))
    return render(
        request,
        "news/search.html",
        {
            "q": q,
            "page": page,
            "too_short": bool(q) and len(q) < selectors.MIN_QUERY,
            "photo_credits": selectors.photo_credits(page.object_list),
        },
    )


def author(request: HttpRequest, username: str) -> HttpResponse:
    person = get_object_or_404(User, username=username)
    articles = selectors.cards(Article.objects.public().filter(author=person))
    if not articles.exists() and not is_author(person):
        raise Http404
    page = Paginator(articles, PAGE_SIZE).get_page(request.GET.get("page"))
    stats = (
        Article.objects.public()
        .filter(author=person)
        .aggregate(n=Count("id"), comments=Count("comments", filter=Q(comments__is_hidden=False)))
    )
    return render(
        request,
        "news/author.html",
        {
            "person": person,
            "page": page,
            "stats": stats,
            "photo_credits": selectors.photo_credits(page.object_list),
        },
    )


def _article(slug: str) -> Article:
    return get_object_or_404(
        Article.objects.select_related("author").prefetch_related("drivers", "teams"), slug=slug
    )


def reactions_context(article: Article, user) -> dict:
    counts = reaction_counts(article)
    mine = None
    if user.is_authenticated:
        mine = article.reactions.filter(user=user).values_list("kind", flat=True).first()
    return {
        "article": article,
        "reactions": [
            {"kind": k, "label": label, "emoji": Reaction.EMOJI[k], "count": counts[k], "pressed": k == mine}
            for k, label in Reaction.Kind.choices
        ],
    }


def comments_context(article: Article, user, form: CommentForm | None = None, error: str = "") -> dict:
    comments = list(article.comments.visible_to(user).select_related("author"))
    return {
        "article": article,
        "comments": comments,
        "comment_form": form or CommentForm(),
        "comment_error": error,
        "can_comment": user.is_authenticated and article.is_public,
        "moderator": can_moderate(user),
    }


def _team_color(article: Article) -> str:
    team = next(iter(article.teams.all()), None)
    return team.color if team else "var(--red)"


def detail(request: HttpRequest, slug: str) -> HttpResponse:
    article = _article(slug)
    if not can_see(request.user, article):
        raise Http404
    if article.is_public and not can_edit(request.user, article):
        selectors.count_view(request, article)
    others = selectors.cards().exclude(pk=article.pk)
    related = list(
        others.filter(Q(drivers__in=article.drivers.all()) | Q(teams__in=article.teams.all())).distinct()[:3]
    )
    if not related:
        related = list(others[:3])
    tags = [
        {"name": d.full_name, "url": reverse("standings:driver", args=[d.api_id]), "color": ""}
        for d in article.drivers.all()
    ] + [
        {"name": t.display_name, "url": reverse("standings:team", args=[t.api_id]), "color": t.color}
        for t in article.teams.all()
    ]
    return render(
        request,
        "news/detail.html",
        {
            "article": article,
            "body_html": services.render_body(article.body),
            "editable": can_edit(request.user, article),
            "related": related,
            "tags": tags,
            "accent": _team_color(article),
            "photo_credits": selectors.photo_credits([article, *related]),
            "ld": seo.news_article_ld(request, article) if article.is_public else None,
            "share_image": seo.cover_url(request, article),
            **reactions_context(article, request.user),
            **comments_context(article, request.user),
        },
    )


# ---------- writing ----------


def _author_only(request: HttpRequest) -> None:
    if not request.user.is_authenticated:
        raise PermissionDenied
    if not can_write(request.user):
        raise PermissionDenied


@login_required
def write(request: HttpRequest) -> HttpResponse:
    _author_only(request)
    return _editor(request, Article(author=request.user))


@login_required
def edit(request: HttpRequest, slug: str) -> HttpResponse:
    article = _article(slug)
    if not can_edit(request.user, article):
        raise PermissionDenied
    return _editor(request, article)


def _editor(request: HttpRequest, article: Article) -> HttpResponse:
    is_new = article.pk is None
    form = ArticleForm(request.POST or None, request.FILES or None, instance=article)
    body_errors: list[str] = []
    if request.method == "POST" and form.is_valid():
        body, body_errors = services.clean_body(form.cleaned_data["body"])
        cover = None
        if form.cleaned_data.get("cover"):
            try:
                cover = services.crop_cover(services.read_image(form.cleaned_data["cover"]), form.crop_box())
            except ValidationError as exc:
                form.add_error("cover", exc)
        if not body_errors and not form.errors:
            return _save(request, form, body, cover, is_new)
    return render(
        request,
        "news/editor.html",
        {"form": form, "article": article, "is_new": is_new, "body_errors": body_errors},
    )


def _save(request: HttpRequest, form: ArticleForm, body: dict, cover, is_new: bool) -> HttpResponse:
    article = form.save(commit=False)
    if is_new:
        article.author = request.user
        article.slug = services.unique_slug(article.title)
    article.body = body
    article.save()
    form.save_m2m()
    if cover is not None:
        services.save_cover(article, cover)

    action = form.cleaned_data["action"]
    if action in ("publish", "schedule"):
        problems = services.ready_problems(article)
        if problems:
            for problem in problems:
                messages.error(request, problem)
            messages.info(request, _("Статья сохранена, но пока не вышла."))
            return redirect("news:edit", article.slug)
        if action == "publish":
            services.publish(article)
            messages.success(request, _("Опубликовано."))
            return redirect(article)
        services.schedule(article, form.cleaned_data["publish_at"])
        messages.success(request, _("Запланировано."))
        return redirect("news:mine")
    if action == "draft" and article.status != Article.Status.DRAFT:
        services.to_draft(article)
        messages.success(request, _("Статья снова в черновиках."))
        return redirect("news:edit", article.slug)
    if action == "preview":
        return redirect(article)
    messages.success(request, _("Сохранено."))
    return redirect("news:edit", article.slug)


@login_required
@require_POST
def archive(request: HttpRequest, slug: str) -> HttpResponse:
    article = _article(slug)
    if not can_edit(request.user, article):
        raise PermissionDenied
    services.archive(article)
    messages.success(request, _("Статья убрана в архив. Вернуть её можно из «Моих статей»."))
    return redirect("news:mine")


@login_required
def mine(request: HttpRequest) -> HttpResponse:
    _author_only(request)
    everyone = is_admin(request.user) and request.GET.get("all") == "1"
    articles = Article.objects.select_related("author").order_by("-updated_at")
    if not everyone:
        articles = articles.filter(author=request.user)
    return render(
        request,
        "news/mine.html",
        {
            "articles": articles,
            "everyone": everyone,
            "can_see_all": is_admin(request.user),
            "now": timezone.now(),
        },
    )


@login_required
@require_POST
def upload_image(request: HttpRequest) -> JsonResponse:
    """Editor.js image tool endpoint: {success: 1, file: {url}} or {success: 0, message}."""
    if not can_write(request.user):
        return JsonResponse({"success": 0, "message": _("Нет прав.")}, status=403)
    upload = request.FILES.get("image")
    if upload is None:
        return JsonResponse({"success": 0, "message": _("Файл не пришёл.")}, status=400)
    try:
        picture = services.save_body_image(upload, request.user)
    except ValidationError as exc:
        return JsonResponse({"success": 0, "message": " ".join(exc.messages)}, status=400)
    return JsonResponse(
        {"success": 1, "file": {"url": picture.file.url, "width": picture.width, "height": picture.height}}
    )


# ---------- reactions and comments ----------


@login_required
@require_POST
def react(request: HttpRequest, slug: str) -> HttpResponse:
    article = _article(slug)
    if not article.is_public:
        raise Http404
    try:
        services.set_reaction(article, request.user, request.POST.get("kind", ""))
    except ValidationError as exc:
        raise Http404 from exc
    if request.htmx:
        return render(request, "news/_reactions.html", reactions_context(article, request.user))
    return redirect(article.get_absolute_url() + "#reactions")


def _comments_reply(request: HttpRequest, article: Article, **extra) -> HttpResponse:
    if request.htmx:
        return render(request, "news/_comments.html", comments_context(article, request.user, **extra))
    if extra.get("error"):
        messages.error(request, extra["error"])
    return redirect(article.get_absolute_url() + "#comments")


@login_required
@require_POST
def comment_create(request: HttpRequest, slug: str) -> HttpResponse:
    article = _article(slug)
    if not article.is_public:
        raise Http404
    form = CommentForm(request.POST)
    limit = services.comment_limit(request.user)
    if limit:
        return _comments_reply(request, article, form=form, error=limit.message)
    if not form.is_valid() or not services.clean_comment(form.cleaned_data["text"]):
        return _comments_reply(request, article, form=form, error=_("Комментарий пустой."))
    Comment.objects.create(
        article=article, author=request.user, text=services.clean_comment(form.cleaned_data["text"])
    )
    return _comments_reply(request, article)


@login_required
def comment_edit(request: HttpRequest, pk: int) -> HttpResponse:
    comment = get_object_or_404(Comment.objects.select_related("article", "author"), pk=pk)
    if not can_change_comment(request.user, comment):
        raise PermissionDenied
    form = CommentForm(request.POST or None, instance=comment)
    context = {
        "c": comment,
        "article": comment.article,
        "edit_form": form,
        "moderator": can_moderate(request.user),
    }
    if request.method == "POST":
        text = services.clean_comment(request.POST.get("text", ""))
        if form.is_valid() and text:
            comment.text = text
            comment.edited_at = timezone.now()
            comment.save(update_fields=["text", "edited_at"])
            if request.htmx:
                return render(request, "news/_comment.html", {**context, "edit_form": None})
            return redirect(comment.article.get_absolute_url() + f"#c{comment.pk}")
        context["edit_error"] = _("Комментарий пустой.")
    if request.GET.get("cancel") and request.htmx:
        return render(request, "news/_comment.html", {**context, "edit_form": None})
    template = "news/_comment.html" if request.htmx else "news/comment_edit.html"
    return render(request, template, context)


@login_required
@require_POST
def comment_delete(request: HttpRequest, pk: int) -> HttpResponse:
    comment = get_object_or_404(Comment.objects.select_related("article"), pk=pk)
    if not (can_change_comment(request.user, comment) or can_moderate(request.user)):
        raise PermissionDenied
    article = comment.article
    comment.delete()
    return _comments_reply(request, article)


@login_required
@require_POST
def comment_hide(request: HttpRequest, pk: int) -> HttpResponse:
    comment = get_object_or_404(Comment.objects.select_related("article"), pk=pk)
    if not can_moderate(request.user):
        raise PermissionDenied
    comment.is_hidden = not comment.is_hidden
    comment.save(update_fields=["is_hidden"])
    return _comments_reply(request, comment.article)
