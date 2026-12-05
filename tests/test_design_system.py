import re
from pathlib import Path

import pytest
from django.conf import settings
from django.template import Context, Template
from django.test import override_settings
from django.urls import reverse
from django.utils import translation

from core.forms import StyleguideDemoForm
from core.navigation import build_nav

ROOT = Path(settings.BASE_DIR)


# ---------- styleguide is development-only ----------


@override_settings(DEBUG=True)
def test_styleguide_renders_in_debug(client):
    response = client.get(reverse("core:styleguide"))
    assert response.status_code == 200
    html = response.content.decode()
    for marker in ("tower-row", "news-card", "plate-lead", "stamp", "kerb", "data-countdown"):
        assert marker in html, marker


@override_settings(DEBUG=True)
def test_device_preview_renders_in_debug(client):
    response = client.get(reverse("core:styleguide_devices") + "?path=/ru/")
    assert response.status_code == 200
    assert 'src="/ru/"' in response.content.decode()


@override_settings(DEBUG=True)
def test_device_preview_ignores_foreign_urls(client):
    response = client.get(reverse("core:styleguide_devices") + "?path=//evil.example")
    assert "evil.example" not in response.content.decode()


@pytest.mark.parametrize("name", ["core:styleguide", "core:styleguide_devices"])
def test_dev_pages_do_not_exist_in_production(client, name):
    assert client.get(reverse(name)).status_code == 404


@override_settings(DEBUG=True)
@pytest.mark.parametrize("name", ["combo", "tabloid", "broadcast", "livery"])
def test_design_concepts_render_in_debug(client, name):
    response = client.get(reverse("core:concept", args=[name]))
    assert response.status_code == 200
    html = response.content.decode()
    assert "data-countdown" in html
    assert "Это сатира" in html
    assert "CC BY-SA" in html  # photo credits are on every concept


@override_settings(DEBUG=True)
@pytest.mark.parametrize(
    ("query", "expected"), [("a", "nav-a"), ("b", "nav-b"), ("c", "nav-c"), ("zzz", "nav-a")]
)
def test_combo_navbar_variants(client, query, expected):
    html = client.get(reverse("core:concept", args=["combo"]) + f"?nav={query}").content.decode()
    assert f"nav {expected}" in html
    assert 'id="menu"' in html  # phone menu exists in every variant


@override_settings(DEBUG=True)
def test_device_preview_desktop_width_is_validated(client):
    url = reverse("core:styleguide_devices") + "?path=/ru/"
    assert 'width="1280"' in client.get(url + "&w=1280").content.decode()
    assert 'width="99999"' not in client.get(url + "&w=99999").content.decode()


@override_settings(DEBUG=True)
def test_unknown_concept_is_404(client):
    assert client.get(reverse("core:concept", args=["neon"])).status_code == 404


def test_concepts_do_not_exist_in_production(client):
    assert client.get(reverse("core:concept", args=["tabloid"])).status_code == 404


# ---------- layout ----------


@pytest.mark.django_db
def test_header_marks_home_active_and_future_sections_lead_to_soon_pages(client):
    html = client.get(reverse("core:home")).content.decode()
    assert html.count('aria-current="page"') == 2  # the sticker and the phone-menu link
    assert html.count("/ru/soon/") >= 2  # predictions, twice (strip + phone menu)
    assert 'aria-disabled="true"' not in html  # no greyed-out stickers
    assert 'id="menu"' in html and "nav-c" in html


def test_nav_links_future_sections_to_soon_pages():
    translation.activate("ru")
    items = build_nav("core:home")
    by_label = {str(i["label"]): i for i in items}
    assert by_label["Главная"]["url"] == "/ru/" and by_label["Главная"]["active"]
    assert by_label["Новости"]["url"] == "/ru/news/" and not by_label["Новости"]["soon"]
    assert by_label["Лаборатория F1.X"]["url"] == "/ru/lab/" and not by_label["Лаборатория F1.X"]["soon"]
    assert by_label["Прогнозы"]["url"] == "/ru/soon/predict/" and by_label["Прогнозы"]["soon"]
    assert by_label["Таблица F1.5"]["f15"] is True
    soon_nav = {str(i["label"]): i["active"] for i in build_nav("core:soon", "f15")}
    assert soon_nav["Таблица F1.5"] and not soon_nav["Главная"]


@pytest.mark.django_db
def test_soon_pages(client):
    response = client.get("/ru/soon/lab/")
    assert response.status_code == 200
    assert "Лаборатория F1.X: механики ещё крутят гайки" in response.content.decode()
    assert client.get("/ru/soon/nothing/").status_code == 404


def test_nav_is_translated():
    with translation.override("en"):
        labels = [str(i["label"]) for i in build_nav(None)]
    assert labels[:2] == ["Home", "News"]


@pytest.mark.django_db
def test_fonts_are_self_hosted_and_preloaded(client):
    html = client.get(reverse("core:home")).content.decode()
    assert 'rel="preload"' in html and "onest-cyrillic.woff2" in html and "fsec-cyrillic-900.woff2" in html
    assert "fonts.googleapis" not in html
    for font in ("fsec-cyrillic-900", "unbounded-cyrillic", "onest-cyrillic", "source-serif-4-cyrillic"):
        assert (ROOT / "static" / "fonts" / f"{font}.woff2").exists(), font


# ---------- components ----------


def render(src: str, **ctx) -> str:
    return Template("{% load ui %}" + src).render(Context(ctx))


@pytest.mark.parametrize(
    ("value", "css", "text"),
    [(3, "delta-up", "3"), (-2, "delta-down", "2"), (0, "delta-same", "–")],
)
def test_delta_component(value, css, text):
    html = render("{% delta v %}", v=value)
    assert css in html and text in html


def test_delta_without_previous_round_renders_blank():
    assert "delta-up" not in render("{% delta None %}")


@pytest.mark.parametrize(
    ("points", "leader", "expected"), [(412, 412, "—"), (371, 412, "+41"), (12.5, 20, "+7.5")]
)
def test_gap_filter(points, leader, expected):
    assert render("{{ p|gap:l }}", p=points, l=leader) == expected


def test_icon_is_hidden_from_screen_readers_unless_labelled():
    assert 'aria-hidden="true"' in render('{% icon "menu" %}')
    labelled = render('{% icon "menu" 24 "Меню" %}')
    assert 'aria-label="Меню"' in labelled and "aria-hidden" not in labelled


def test_tower_row_marks_leader_with_purple_and_f15_with_yellow():
    row = {"pos": 1, "name": "Тест", "team": "Команда", "team_color": "#123456", "points": 10}
    tpl = Template('{% include "components/tower_row.html" with row=row f15=f15 kind="drivers" %}')
    assert "plate-lead" in tpl.render(Context({"row": row, "f15": False}))
    assert "plate-f15" in tpl.render(Context({"row": row, "f15": True}))


def test_next_event_strip_renders_nothing_without_event():
    html = Template('{% include "components/next_event.html" with event=None %}').render(Context())
    assert html.strip() == ""


def test_forms_get_design_system_classes():
    form = StyleguideDemoForm()
    assert "input" in form.fields["title"].widget.attrs["class"]
    assert "check" in form.fields["on_home"].widget.attrs["class"]
    html = str(form)
    assert 'class="field-label"' in html


def test_invalid_field_is_announced():
    form = StyleguideDemoForm(data={"title": ""})
    form.is_valid()
    assert 'aria-invalid="true"' in str(form["title"])


# ---------- guard rails from the design brief ----------

BANNED_FONTS = re.compile(r"font-family:[^;]*\b(Inter|Poppins|Montserrat|Roboto)\b", re.I)


def test_no_banned_fonts_in_css():
    css = (ROOT / "assets" / "css" / "source.css").read_text(encoding="utf8")
    assert not BANNED_FONTS.search(css)


def test_no_soft_ai_look_in_templates():
    banned = ("rounded-2xl", "rounded-3xl", "backdrop-blur", "from-purple", "to-blue", "shadow-2xl")
    for path in ROOT.glob("**/templates/**/*.html"):
        if ".venv" in path.parts:
            continue
        text = path.read_text(encoding="utf8")
        for token in banned:
            assert token not in text, f"{token} in {path}"


def test_multiline_template_comments_are_not_used():
    """{# … #} is single-line only in Django; a multi-line one leaks into the page."""
    for path in ROOT.glob("**/templates/**/*.html"):
        if ".venv" in path.parts:
            continue
        for match in re.finditer(r"\{#(.*?)#\}", path.read_text(encoding="utf8"), re.S):
            assert "\n" not in match.group(1), path
