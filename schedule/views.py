"""Season calendar, finished rounds with podiums, and one round's full results."""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render

from f1data.models import Race
from f1data.selectors import calendar, current_season, podiums, round_results, weekend_start
from f1data.standings import f15_excluded


def _season():
    from f1data.models import Season

    year = current_season()
    if year is None:  # no results yet: show the newest calendar we have
        year = Season.objects.order_by("-year").values_list("year", flat=True).first()
    return year


def index(request: HttpRequest) -> HttpResponse:
    year = _season()
    rounds = calendar(year) if year else []
    ahead = [r for r in rounds if r["state"] != "past"]
    return render(
        request,
        "schedule/index.html",
        {"season": year, "rounds": ahead, "past_count": len(rounds) - len(ahead)},
    )


def past(request: HttpRequest) -> HttpResponse:
    year = _season()
    rounds = [r for r in calendar(year) if r["has_results"]] if year else []
    rounds.reverse()  # the latest first
    excluded = set(f15_excluded(year)) if year else set()
    found = podiums(year, excluded) if year else {}
    for r in rounds:
        r["podium"] = found.get(r["race"].round)
    return render(request, "schedule/past.html", {"season": year, "rounds": rounds})


def round_detail(request: HttpRequest, season: int, number: int) -> HttpResponse:
    race = get_object_or_404(Race.objects.select_related("circuit"), season_id=season, round=number)
    excluded = set(f15_excluded(season))
    results = round_results(race, excluded)
    neighbours = Race.objects.filter(season_id=season)
    return render(
        request,
        "schedule/round.html",
        {
            "race": race,
            "start": weekend_start(race),
            "sessions": sorted(race.sessions.all(), key=lambda s: s.start),
            "results": results,
            "quali_times": any(q.q1 or q.q2 or q.q3 for q in results["qualifying"]),
            "previous": neighbours.filter(round=number - 1).first(),
            "next": neighbours.filter(round=number + 1).first(),
        },
    )
