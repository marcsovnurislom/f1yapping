from django import forms
from django.utils.translation import gettext_lazy as _

from f1data.models import Driver

from .services import Entrant


class PredictionForm(forms.Form):
    """P1, P2, P3 and the F1.5 winner, picked from the expected grid (grouped by team)."""

    p1 = forms.ChoiceField(label="P1")
    p2 = forms.ChoiceField(label="P2")
    p3 = forms.ChoiceField(label="P3")
    f15 = forms.ChoiceField(label=_("Победитель F1.5"))

    def __init__(self, *args, entrants: list[Entrant], f15_out: list[str], **kwargs):
        super().__init__(*args, **kwargs)
        self.entrants = {e.driver.api_id: e for e in entrants}
        self.f15_out = set(f15_out)

        def grouped(only_f15: bool) -> list:
            groups: dict[str, list] = {}
            for e in entrants:
                if only_f15 and e.team and e.team.api_id in self.f15_out:
                    continue
                team = e.team.display_name if e.team else "—"
                groups.setdefault(team, []).append((e.driver.api_id, e.driver.full_name))
            return [("", _("Выберите пилота")), *groups.items()]

        for name in ("p1", "p2", "p3"):
            self.fields[name].choices = grouped(False)
        self.fields["f15"].choices = grouped(True)

    def clean(self):
        data = super().clean()
        podium = [data.get(n) for n in ("p1", "p2", "p3")]
        if all(podium) and len(set(podium)) < 3:
            raise forms.ValidationError(_("Один пилот не может занять два места на подиуме."))
        return data

    def drivers(self) -> dict[str, Driver]:
        """The cleaned picks as Driver objects."""
        return {name: self.entrants[self.cleaned_data[name]].driver for name in ("p1", "p2", "p3", "f15")}

    @classmethod
    def initial_from(cls, prediction) -> dict:
        if prediction is None:
            return {}
        return {
            "p1": prediction.p1.api_id,
            "p2": prediction.p2.api_id,
            "p3": prediction.p3.api_id,
            "f15": prediction.f15.api_id,
        }
