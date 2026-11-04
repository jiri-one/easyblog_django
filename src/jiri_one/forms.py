from bs4 import BeautifulSoup
from django import forms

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
