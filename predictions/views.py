"""Прогнозы: the coupon for the next round, round pages, the season table, predictor profiles."""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from f1data.models import Race, Team
from f1data.selectors import current_season

from . import services
from .forms import PredictionForm
from .models import Prediction

SIDEBAR = 10


def _season(request: HttpRequest) -> int | None:
    return current_season()


def _coupon(request: HttpRequest, race: Race | None, form: PredictionForm | None = None) -> dict:
    """Everything the coupon needs for one race weekend."""
    if race is None:
        return {"race": None}
    entrants = services.entrants(race)
    f15_out = services.f15_out(race)
    mine = None
    if request.user.is_authenticated:
        mine = (
            Prediction.objects.filter(user=request.user, race=race)
            .select_related("p1", "p2", "p3", "f15")
            .first()
        )
    is_open = services.is_open(race)
    if form is None and is_open and entrants:
        form = PredictionForm(initial=PredictionForm.initial_from(mine), entrants=entrants, f15_out=f15_out)
    return {
        "race": race,
        "deadline": services.deadline(race),
        "is_open": is_open,
        "form": form,
        "mine": mine,
        "has_grid": bool(entrants),
        "f15_out": Team.objects.filter(api_id__in=f15_out).order_by("name"),
        "taken": Prediction.objects.filter(race=race).count(),
    }


def index(request: HttpRequest) -> HttpResponse:
    season = _season(request)
    context = _coupon(request, services.next_race())
    context.update(_overview(request, season))
    return render(request, "predictions/index.html", context)


def _overview(request: HttpRequest, season: int | None) -> dict:
    found = {"season": season, "rules": (services.EXACT, services.PODIUM, services.F15)}
    if not season:
        return found
    found["table"] = services.leaderboard(season, limit=SIDEBAR)
    if request.user.is_authenticated:
        found["my_place"] = services.place_of(request.user, season)
        found["history"] = list(
            Prediction.objects.filter(user=request.user, race__season_id=season)
            .select_related("race", "p1", "p2", "p3", "f15")
            .order_by("-race__round")[:6]
        )
    return found


@require_POST
@login_required
def submit(request: HttpRequest) -> HttpResponse:
    race = services.next_race()
    if race is None or not services.is_open(race):
        messages.error(request, _("Приём прогнозов на этот этап закрыт: квалификация уже началась."))
        return redirect("predictions:index")
    form = PredictionForm(request.POST, entrants=services.entrants(race), f15_out=services.f15_out(race))
    if not form.is_valid():
        context = _coupon(request, race, form)
        context.update(_overview(request, _season(request)))
        return render(request, "predictions/index.html", context, status=400)
    had = Prediction.objects.filter(user=request.user, race=race).exists()
    try:
        services.save_prediction(request.user, race, **form.drivers())
    except services.Closed:
        messages.error(request, _("Приём прогнозов на этот этап закрыт: квалификация уже началась."))
        return redirect("predictions:index")
    if had:
        messages.success(request, _("Прогноз изменён. Править можно до старта квалификации."))
    else:
        messages.success(request, _("Прогноз принят. Править можно до старта квалификации."))
    return redirect(reverse("predictions:index") + "#coupon")


def round_page(request: HttpRequest, season: int, number: int) -> HttpResponse:
    race = get_object_or_404(Race.objects.prefetch_related("sessions"), season_id=season, round=number)
    closed = not services.is_open(race)
    result = services.outcome(race)
    predictions = (
        Prediction.objects.filter(race=race)
        .select_related("user", "p1", "p2", "p3", "f15")
        .order_by("-points", "-exact", "-f15_hit", "user__username")
    )
    mine = predictions.filter(user=request.user).first() if request.user.is_authenticated else None
    drivers = {}
    if result:
        from f1data.models import Driver

        drivers = {d.api_id: d for d in Driver.objects.filter(api_id__in=[*result.podium, result.f15_winner])}
    shown = list(predictions) if closed else []
    ranks = {s.user_id: s.rank for s in services.leaderboard(season, race=race)} if result else {}
    for p in shown:
        p.rank = ranks.get(p.user_id)
    rounds = list(Race.objects.filter(season_id=season).order_by("round").values_list("round", flat=True))
    i = rounds.index(number)
    return render(
        request,
        "predictions/round.html",
        {
            "race": race,
            "season": season,
            "closed": closed,
            "deadline": services.deadline(race),
            "result": result,
            "podium": [drivers.get(d) for d in result.podium] if result else [],
            "f15_winner": drivers.get(result.f15_winner) if result and result.f15_winner else None,
            "predictions": shown,
            "taken": predictions.count(),
            "mine": mine,
            "prev": rounds[i - 1] if i > 0 else None,
            "next": rounds[i + 1] if i + 1 < len(rounds) else None,
            "max_points": services.MAX_POINTS,
        },
    )


def table(request: HttpRequest, season: int | None = None) -> HttpResponse:
    season = season or _season(request)
    if season is None:
        raise Http404
    rows = services.leaderboard(season)
    return render(
        request,
        "predictions/table.html",
        {
            "season": season,
            "rows": rows,
            "scored_rounds": Race.objects.filter(season_id=season, predictions__points__isnull=False)
            .distinct()
            .count(),
        },
    )


def profile(request: HttpRequest, username: str) -> HttpResponse:
    person = get_object_or_404(get_user_model(), username=username)
    season = _season(request)
    history = list(
        Prediction.objects.filter(user=person)
        .select_related("race", "p1", "p2", "p3", "f15")
        .prefetch_related("race__sessions")
        .order_by("-race__season_id", "-race__round")
    )
    if not history and person != request.user:
        raise Http404
    now = timezone.now()
    # someone else's picks for a round still open stay hidden: no copying
    for p in history:
        p.hidden = person != request.user and services.is_open(p.race, now)
    return render(
        request,
        "predictions/profile.html",
        {
            "person": person,
            "season": season,
            "place": services.place_of(person, season) if season else None,
            "history": history,
            "total": sum(p.points or 0 for p in history if p.race.season_id == season),
            "exact": sum(p.exact for p in history if p.race.season_id == season),
            "f15_hits": sum(1 for p in history if p.f15_hit and p.race.season_id == season),
            "players": len(services.leaderboard(season)) if season else 0,
        },
    )
