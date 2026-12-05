"""Starting colours for teams, by Jolpica constructorId.

Applied once, when the sync first meets a team; after that the colour is the admin's to edit
(Админка → Данные F1 → Команды). Values follow the broadcast graphics' team colours.
"""

TEAM_COLORS = {
    "mercedes": "#27F4D2",
    "ferrari": "#E8002D",
    "red_bull": "#3671C6",
    "mclaren": "#FF8000",
    "rb": "#6692FF",
    "alpine": "#0093CC",
    "haas": "#B6BABD",
    "williams": "#64C4FF",
    "aston_martin": "#229971",
    "audi": "#F50537",
    "cadillac": "#C7C7C7",
    # earlier seasons
    "sauber": "#52E252",
    "alphatauri": "#5E8FAA",
    "alfa": "#C92D4B",
    "racing_point": "#F596C8",
    "renault": "#FFF500",
}


def default_color(api_id: str) -> str | None:
    return TEAM_COLORS.get(api_id)


# Short names for tables and chips, also applied once and then left to the admin.
TEAM_SHORT_NAMES = {
    "rb": "Racing Bulls",
    "alpine": "Alpine",
    "haas": "Haas",
    "cadillac": "Cadillac",
    "red_bull": "Red Bull",
    "aston_martin": "Aston Martin",
}


def default_short_name(api_id: str) -> str:
    return TEAM_SHORT_NAMES.get(api_id, "")
