from bs4 import BeautifulSoup
from django import forms

from jiri_one.antispam import turnstile_enabled

from .models import Author, Post


class PostAdminForm(forms.ModelForm):
    class Meta:
        model = Post
        exclude = ("author",)

    def clean_content_cze(self):
        content = self.cleaned_data["content_cze"]
        document = BeautifulSoup(content, "html.parser")
        for element in document(["script", "style", "template"]):
            element.decompose()
        # An empty editor can submit HTML such as <div><br></div>.
        if not document.get_text().replace("\u200b", "").strip() and not document.select_one(
            "img, video, audio, iframe, object, embed, svg, canvas, hr, figure[data-trix-attachment]"
        ):
            raise forms.ValidationError(self.fields["content_cze"].error_messages["required"], code="required")
        return content

    def clean(self):
        cleaned_data = super().clean()
        if self.instance._state.adding:
            try:
                self.instance.author = Author.objects.get()
            except Author.DoesNotExist as error:
                raise forms.ValidationError(
                    "Před vytvořením příspěvku založte autora v administraci.", code="missing_author"
                ) from error
            except Author.MultipleObjectsReturned as error:
                raise forms.ValidationError(
                    "Je evidováno více autorů. Vlastníka nových příspěvků nelze jednoznačně určit.",
                    code="ambiguous_author",
                ) from error
        return cleaned_data


class CommentForm(forms.Form):
    comment_header = forms.CharField(label="Nadpis", max_length=100)
    comment_nick = forms.CharField(label="Přezdívka", max_length=20)
    comment_content = forms.CharField(
        label="Text komentáře",
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 8}),
    )
    antispam = forms.IntegerField(
        label="Antispam: napište číslem pětku", min_value=5, max_value=5
    )
    website = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "off", "tabindex": "-1"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if turnstile_enabled():
            del self.fields["antispam"]

    def clean_website(self):
        if self.cleaned_data["website"]:
            raise forms.ValidationError("Odeslání komentáře se nezdařilo.")
        return ""
