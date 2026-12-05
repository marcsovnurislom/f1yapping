import json

from django import forms
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from f1data.models import Driver, Team
from f1data.selectors import current_season

from .models import Article, Comment


class ArticleForm(forms.ModelForm):
    """The editor's form. `action` is the button that was pressed:
    save (keep the status), preview, schedule, publish, draft (back to the drafts)."""

    ACTIONS = ("save", "preview", "schedule", "publish", "draft")

    body = forms.CharField(required=False, widget=forms.HiddenInput)
    cover = forms.FileField(
        label=_("Обложка"),
        required=False,
        widget=forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        help_text=_("JPG, PNG или WebP до 10 МБ. Кадр 16:9 выбирается прямо здесь."),
    )
    crop_x = forms.FloatField(required=False, widget=forms.HiddenInput)
    crop_y = forms.FloatField(required=False, widget=forms.HiddenInput)
    crop_w = forms.FloatField(required=False, widget=forms.HiddenInput)
    crop_h = forms.FloatField(required=False, widget=forms.HiddenInput)
    publish_at = forms.DateTimeField(
        label=_("Когда опубликовать"),
        required=False,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
    )
    action = forms.ChoiceField(choices=[(a, a) for a in ACTIONS], required=False)

    class Meta:
        model = Article
        fields = ("title", "lead", "lang", "stamp", "cover_alt", "drivers", "teams")
        widgets = {
            "title": forms.Textarea(
                attrs={"rows": 2, "maxlength": 200, "placeholder": _("Заголовок"), "class": "title-input"}
            ),
            "lead": forms.Textarea(
                attrs={
                    "rows": 3,
                    "maxlength": 400,
                    "placeholder": _("Лид: о чём это, в двух фразах"),
                    "class": "lead-input",
                }
            ),
            "lang": forms.RadioSelect,
            "stamp": forms.RadioSelect,
            "drivers": forms.CheckboxSelectMultiple,
            "teams": forms.CheckboxSelectMultiple,
        }
        labels = {
            "lang": _("Язык статьи"),
            "stamp": _("Метка"),
            "drivers": _("Пилоты"),
            "teams": _("Команды"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        year = current_season()
        chosen_d = self.instance.drivers.all() if self.instance.pk else Driver.objects.none()
        chosen_t = self.instance.teams.all() if self.instance.pk else Team.objects.none()
        self.fields["drivers"].queryset = (
            Driver.objects.filter(Q(results__race__season_id=year) | Q(pk__in=chosen_d))
            .distinct()
            .order_by("family_name")
        )
        self.fields["teams"].queryset = (
            Team.objects.filter(Q(results__race__season_id=year) | Q(pk__in=chosen_t))
            .distinct()
            .order_by("name")
        )
        self.fields["drivers"].label_from_instance = lambda d: d.full_name
        self.fields["teams"].label_from_instance = lambda t: t.display_name
        self.fields["lead"].required = False
        if self.instance.pk and not self.is_bound:
            self.initial["body"] = json.dumps(self.instance.body or {}, ensure_ascii=False)

    def clean_body(self):
        raw = self.cleaned_data.get("body") or "{}"
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise forms.ValidationError(_("Текст статьи не прочитался. Обновите страницу.")) from exc
        return data if isinstance(data, dict) else {}

    def crop_box(self):
        values = [self.cleaned_data.get(k) for k in ("crop_x", "crop_y", "crop_w", "crop_h")]
        return None if any(v is None for v in values) else tuple(values)

    def clean(self):
        data = super().clean()
        data["action"] = data.get("action") or "save"
        if data.get("action") == "schedule":
            when = data.get("publish_at")
            if not when:
                self.add_error("publish_at", _("Укажите дату и время публикации."))
            elif when <= timezone.now():
                self.add_error("publish_at", _("Время публикации должно быть в будущем."))
        return data


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ("text",)
        widgets = {"text": forms.Textarea(attrs={"rows": 3, "maxlength": 2000})}
        labels = {"text": _("Ваш комментарий")}
