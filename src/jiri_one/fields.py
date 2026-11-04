import json
import re
import urllib.parse

import nh3
from django.db import models
from prose.fields import RichTextField
from prose.widgets import RichTextEditor

from jiri_one.pictures import process_pictures

# Trix needs its attachment metadata and image sizes to reopen saved posts.
TRIX_TAGS = {
    "a", "b", "blockquote", "br", "code", "del", "div", "em", "figcaption", "figure",
    "h1", "h2", "h3", "hr", "i", "img", "li", "ol", "p", "pre", "s", "span", "strong", "u", "ul",
}  # fmt: skip
TRIX_ATTRIBUTES = {
    "a": {"href", "title"},
    "div": {"class"},
    "figcaption": {"class"},
    "figure": {"class", "data-trix-attachment", "data-trix-attributes", "data-trix-content-type"},
    "img": {"alt", "height", "src", "title", "width"},
    "span": {"class"},
}
# Trix renders attachment "content" as HTML, bypassing the outer sanitizer.
ATTACHMENT_KEYS = {
    "contentType": str, "filename": str, "filesize": int, "height": int, "href": "url",
    "previewable": bool, "url": "url", "width": int,
}  # fmt: skip
ATTACHMENT_ATTRIBUTE_KEYS = {"caption": str, "presentation": str}


def safe_url(value):
    if not isinstance(value, str):
        return False
    try:
        scheme = urllib.parse.urlsplit(value).scheme
    except ValueError:
        return False
    return scheme in ("http", "https") if scheme else not value.startswith("//")


def clean_json(value, allowed):
    try:
        data = json.loads(value)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    kept = {}
    for key, item in data.items():
        kind = allowed.get(key)
        if kind == "url":
            ok = safe_url(item)
        elif kind is int:
            ok = isinstance(item, int) and not isinstance(item, bool)
        else:
            ok = kind is not None and isinstance(item, kind)
        if ok:
            kept[key] = item
    return json.dumps(kept, ensure_ascii=False, separators=(",", ":"))


def editor_attribute(tag, attribute, value):
    if tag == "figure" and attribute == "data-trix-attachment":
        return clean_json(value, ATTACHMENT_KEYS)
    if tag == "figure" and attribute == "data-trix-attributes":
        return clean_json(value, ATTACHMENT_ATTRIBUTE_KEYS)
    if tag == "figure" and attribute == "data-trix-content-type":
        return value if re.fullmatch(r"[\w.+-]+(/[\w.+-]+)?", value) else None
    if tag == "img" and attribute in ("width", "height"):
        return value if value.isdigit() else None
    return value


def clean_editor_html(html):
    return nh3.clean(
        html,
        tags=TRIX_TAGS,
        attributes=TRIX_ATTRIBUTES,
        attribute_filter=editor_attribute,
        clean_content_tags={"script", "style"},
        url_schemes={"http", "https", "mailto"},
        link_rel=None,
    )


class TrixEditor(RichTextEditor):
    """django-prose's default Trix version lacks security fixes."""

    class Media(RichTextEditor.Media):
        extend = False
        css = {"all": ("trix/trix.css", "prose/editor.css")}
        js = ("trix/trix.umd.min.js", "js/editor.js")


class PostContentField(RichTextField):
    """Raw HTML posts may use styles and elements the editor would discard."""

    def formfield(self, **kwargs):
        kwargs["widget"] = TrixEditor  # RichTextField.formfield would replace this widget.
        return models.TextField.formfield(self, **kwargs)

    def pre_save(self, model_instance, add):
        html = getattr(model_instance, self.attname)
        if html:
            if not getattr(model_instance, "edit_as_html", False):
                html = clean_editor_html(html)
            html = process_pictures(html)
            setattr(model_instance, self.attname, html)
        return html
