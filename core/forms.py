from django import forms
from django.utils.translation import gettext_lazy as _


class StyledFormMixin:
    """Gives every widget the design-system class. Use in every form of the project."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                css = "check"
            elif isinstance(widget, forms.RadioSelect | forms.CheckboxSelectMultiple):
                css = ""
            else:
                css = "input"
            if css:
                widget.attrs["class"] = f"{css} {widget.attrs.get('class', '')}".strip()


class StyleguideDemoForm(StyledFormMixin, forms.Form):
    """Only for /styleguide/: shows every field state."""

    title = forms.CharField(
        label=_("Заголовок"), max_length=120, help_text=_("До 120 символов. Чем абсурднее, тем лучше.")
    )
    lead = forms.CharField(label=_("Лид"), widget=forms.Textarea(attrs={"rows": 3}), required=False)
    lang = forms.ChoiceField(label=_("Язык статьи"), choices=[("ru", "Русский"), ("en", "English")])
    password = forms.CharField(label=_("Пароль"), widget=forms.PasswordInput)
    on_home = forms.BooleanField(label=_("Показать на главной"), required=False)
    locked = forms.CharField(
        label=_("Недоступное поле"), required=False, disabled=True, initial="DRS disabled"
    )
