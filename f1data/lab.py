"""Лаборатория F1.X: any set of teams taken out of the season, and the season's dynamics.

Everything here works on the computed tables (`f1data.standings`): the presets, reading
`?exclude=` from a URL, the tabloid headline, and the data for the bump chart.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from django.utils.text import get_text_list
from django.utils.translation import gettext as _

from .standings import Standings, f15_excluded, official_order

MAX_NAMED = 4  # more excluded teams than this and the headline counts them instead of naming them

# Three-letter circuit codes for the chart's round labels; unknown circuits get their first letters.
CIRCUIT_CODES = {
    "albert_park": "MEL",
    "shanghai": "SHA",
    "suzuka": "SUZ",
    "bahrain": "BHR",
    "jeddah": "JED",
    "miami": "MIA",
    "villeneuve": "MTL",
    "monaco": "MON",
    "catalunya": "BCN",
    "red_bull_ring": "RBR",
    "silverstone": "SIL",
    "spa": "SPA",
    "hungaroring": "HUN",
    "zandvoort": "ZAN",
    "monza": "MZA",
    "madring": "MAD",
    "baku": "BAK",
    "sepang": "SEP",
    "marina_bay": "SIN",
    "americas": "COT",
    "rodriguez": "MEX",
    "interlagos": "INT",
    "vegas": "LVG",
    "losail": "LUS",
    "yas_marina": "YMC",
    "imola": "IMO",
    "ricard": "LEC",
    "portimao": "POR",
    "istanbul": "IST",
    "sochi": "SOC",
    "mugello": "MUG",
    "nurburgring": "NUR",
}


def circuit_code(api_id: str) -> str:
    return CIRCUIT_CODES.get(api_id) or "".join(ch for ch in api_id if ch.isalpha())[:3].upper()


# ---------- what is excluded ----------


def parse_exclude(raw: str | None, known: list[str]) -> list[str]:
    """`?exclude=mercedes,ferrari` → the valid ids, in the order of `known` (one link = one URL)."""
    asked = {part.strip() for part in (raw or "").split(",") if part.strip()}
    return [team for team in known if team in asked]


def as_param(excluded) -> str:
    return ",".join(excluded)


@dataclass(frozen=True)
class Preset:
    key: str
    label: str
    excluded: tuple[str, ...]


def presets(year: int) -> list[Preset]:
    """Ready-made worlds. "Только середина" drops the top three and the bottom three of the
    official Constructors' table, so only the midfield is left to race."""
    teams = official_order(year)[1]
    middle = tuple(teams[:3] + teams[-3:]) if len(teams) > 6 else ()
    found = [
        Preset("f1", "F1", ()),
        Preset("f15", "F1.5", tuple(f15_excluded(year))),
        Preset("top6", _("Без топ-6"), tuple(teams[:6])),
        Preset("middle", _("Только середина"), middle),
    ]
    return [p for p in found if p.key == "f1" or p.excluded]


def preset_for(excluded: list[str], found: list[Preset]) -> str:
    chosen = set(excluded)
    return next((p.key for p in found if set(p.excluded) == chosen), "")


# ---------- the headline ----------


def headline(standings: Standings, excluded_names: list[str], total_teams: int, *, complete: bool) -> str:
    """«В мире без Mercedes и Ferrari чемпион — Ландо Норрис». While the season is on, the
    leader "ведёт" the championship instead."""
    from .models import Driver

    if not standings.drivers:
        return _("В мире без всех команд гонку никто не начал")
    leader = Driver.objects.filter(api_id=standings.drivers[0].id).first()
    name = leader.full_name if leader else standings.drivers[0].id
    if not excluded_names:
        world = _("В мире, где все на месте,")
    elif len(excluded_names) > MAX_NAMED:
        world = _("В мире без %(n)s из %(total)s команд") % {"n": len(excluded_names), "total": total_teams}
    else:
        world = _("В мире без %(teams)s") % {"teams": get_text_list(excluded_names, _("и"))}
    if complete:
        return _("%(world)s чемпион — %(name)s") % {"world": world, "name": name}
    return _("%(world)s чемпионат ведёт %(name)s") % {"world": world, "name": name}


# ---------- the bump chart ----------


def _num(value: Decimal | None) -> float | None:
    if value is None:
        return None
    return int(value) if value == value.to_integral_value() else float(value)


def dynamics(standings: Standings, year: int) -> dict:
    """Places and points after every round, for drivers and for teams, ready for json_script.

    The second driver of a team is drawn dashed: teammates share a colour."""
    from .models import Driver, Race, Team

    season_races = Race.objects.filter(season_id=year, round__in=standings.rounds).select_related("circuit")
    races = {r.round: r for r in season_races}
    teams = {t.api_id: t for t in Team.objects.all()}
    drivers = {d.api_id: d for d in Driver.objects.filter(api_id__in=[e.id for e in standings.drivers])}

    def series(entries, *, is_team: bool) -> list[dict]:
        seen_team: dict[str, int] = {}
        out = []
        for e in entries:
            team = teams.get(e.id if is_team else e.team)
            if is_team:
                label, code = (team.display_name if team else e.id), (team.display_name if team else e.id)
                dashed = False
            else:
                person = drivers.get(e.id)
                label = person.family_name if person else e.id
                code = (person.code if person else "") or label[:3].upper()
                seen_team[e.team] = seen_team.get(e.team, 0) + 1
                dashed = seen_team[e.team] > 1
            out.append(
                {
                    "id": e.id,
                    "label": label,
                    "code": code,
                    "team": team.display_name if team else "",
                    "color": team.color if team else "#888888",
                    "dashed": dashed,
                    "position": e.position,
                    "points": _num(e.points),
                    "places": e.history_positions,
                    "totals": [_num(p) for p in e.history_points],
                }
            )
        return out

    return {
        "rounds": [
            {
                "round": n,
                "code": circuit_code(races[n].circuit.api_id) if n in races else f"R{n}",
                "name": races[n].name if n in races else "",
            }
            for n in standings.rounds
        ],
        "drivers": series(standings.drivers, is_team=False),
        "teams": series(standings.teams, is_team=True),
    }


def ink_on(color: str) -> str:
    """Black or white text, whichever reads better on a team colour."""
    try:
        r, g, b = (int(color.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return "#000"
    return "#000" if 0.299 * r + 0.587 * g + 0.114 * b > 150 else "#fff"
