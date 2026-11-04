import io
import os
import re
import urllib.parse
from dataclasses import dataclass
from html import escape
from html.parser import HTMLParser
from typing import cast

from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image, ImageCms, ImageOps

PREVIEW_DIR = "nahledy"
WIDER = 2.5
DENSITY = 2  # Keep previews sharp on high-density screens.
BOX = (480, 400)
UPLOAD_MAX_SIDE = 2560
UPLOAD_MAX_BYTES = 30 * 1024 * 1024
OLD_MEDIA_URL = "/soubory/"
UNUSABLE = (OSError, SyntaxError, ValueError, SuspiciousFileOperation, Image.DecompressionBombError)
SRGB = ImageCms.createProfile("sRGB")  # Browsers assume sRGB when no profile is embedded.


@dataclass
class Tag:
    start: int
    raw: str
    attrs: dict


@dataclass
class Img(Tag):
    link: Tag | None
    from_editor: bool
    in_picture: bool


class PictureFinder(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.line_starts = [0] + [m.end() for m in re.finditer("\n", html)]
        self.links = []
        self.figures = []
        self.pictures = 0
        self.imgs = []
        self.feed(html)
        self.close()

    def tag(self, attrs):
        line, column = self.getpos()
        return Tag(self.line_starts[line - 1] + column, self.get_starttag_text() or "", dict(attrs))

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.append(self.tag(attrs))
        elif tag == "figure":
            self.figures.append((dict(attrs).get("class") or "").split())
        elif tag == "picture":
            self.pictures += 1
        elif tag == "img":
            found = self.tag(attrs)
            from_editor = any("attachment--preview" in classes for classes in self.figures)
            link = self.links[-1] if self.links else None
            self.imgs.append(Img(found.start, found.raw, found.attrs, link, from_editor, self.pictures > 0))

    def handle_startendtag(self, tag, attrs):
        if tag == "img":  # Self-closing links and figures must not affect nesting.
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == "a" and self.links:
            self.links.pop()
        elif tag == "figure" and self.figures:
            self.figures.pop()
        elif tag == "picture" and self.pictures:
            self.pictures -= 1


def media_path(url):
    """Saved URLs may use a different prefix from the current MEDIA_URL."""
    try:
        parts = urllib.parse.urlsplit(url or "")
    except ValueError:
        return None
    if parts.netloc not in ("", "jiri.one", "www.jiri.one"):
        return None
    path = urllib.parse.unquote(parts.path)
    for prefix in (settings.MEDIA_URL, "/files/", OLD_MEDIA_URL):
        if path.startswith(prefix):
            path = path[len(prefix) :]
            if not path or path.startswith("/") or "\0" in path or ".." in path.split("/"):
                return None
            return path
    return None


def media_url(path):
    return settings.MEDIA_URL + urllib.parse.quote(path, safe="/-_.~")


def picture_size(path):
    try:
        with default_storage.open(path) as file, Image.open(file) as im:
            if getattr(im, "n_frames", 1) > 1:
                return None
            w, h = im.size
            if im.getexif().get(0x0112, 1) in (5, 6, 7, 8):  # EXIF rotation changes the displayed aspect ratio.
                w, h = h, w
            return w, h
    except UNUSABLE:
        return None


PX = re.compile(r"\s*(\d+(?:\.\d+)?|\.\d+)\s*(?:px)?\s*", re.I)


def written_size(img, prop):
    css = re.search(rf"(?:^|;)\s*{prop}\s*:\s*([^;]*)", img.attrs.get("style") or "", re.I)
    return css.group(1) if css else img.attrs.get(prop)


def px(value):
    m = PX.fullmatch(value or "")
    return float(m.group(1)) if m else None


def fit(size, box):
    scale = min(1, box[0] / size[0], box[1] / size[1])
    return max(1, round(size[0] * scale)), max(1, round(size[1] * scale))


def height_for(width, size):
    return max(1, round(width * size[1] / size[0]))


def other_units(img):
    """Pixel dimensions would override the author's relative sizing or hidden images."""
    for prop in ("width", "height"):
        value = written_size(img, prop)
        if value is not None and not px(value):
            return True
    return False


def shown_size(img, size):
    """Trix dimensions describe the source image, not the intended display size."""
    w, h = (px(written_size(img, prop)) for prop in ("width", "height"))
    if not img.from_editor:
        if w:
            return max(1, round(w)), height_for(w, size), True
        if h:
            return max(1, round(h * size[0] / size[1])), max(1, round(h)), True
    return *fit(size, BOX), False


def in_colours(im, mode):
    """A source ICC profile is invalid once conversion changes its colour space."""
    icc = im.info.get("icc_profile")
    try:
        profile = icc and ImageCms.ImageCmsProfile(io.BytesIO(icc))
        # Pillow's annotation also permits an unparsed profile file.
        space = profile and profile.profile.xcolor_space.strip()  # pyright: ignore[reportAttributeAccessIssue]
        if not profile or space == ("GRAY" if mode == "L" else "RGB"):
            return (im if im.mode == mode else im.convert(mode)), icc
        # Only inPlace=True permits a None result.
        im = cast(Image.Image, ImageCms.profileToProfile(im, profile, SRGB, outputMode=mode))
    except (OSError, ValueError, ImageCms.PyCMSError):
        im = im.convert(mode)
    im.info.pop("icc_profile", None)
    return im, None


def make_preview(path, size):
    with default_storage.open(path) as file, Image.open(file) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode.startswith("I"):  # Direct RGB conversion clips 16-bit grey to white.
            im = im.convert("I").point(lambda value: value / 256).convert("L")
        see_through = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
        if see_through:
            im, icc = in_colours(im, "RGBA")
            see_through = cast(tuple[int, int], im.getchannel("A").getextrema())[0] < 255
        # Retaining the source extension prevents JPEG/PNG name collisions.
        name = f"{PREVIEW_DIR}/{path}-{size[0]}x{size[1]}.{'png' if see_through else 'jpg'}"
        if default_storage.exists(name):
            return name
        im, icc = in_colours(im, "RGBA" if see_through else "RGB")
        im = im.resize(size, Image.Resampling.LANCZOS, reducing_gap=3.0)
        out = io.BytesIO()
        if see_through:
            im.save(out, "PNG", optimize=True, icc_profile=icc)
        else:
            im.save(out, "JPEG", quality=85, optimize=True, progressive=True, icc_profile=icc)
    default_storage.save(name, ContentFile(out.getvalue()))
    return name


ATTRIBUTE = re.compile(r"""\s+(?P<name>[^\s"'>/=]+)(?:\s*=\s*(?P<value>"[^"]*"|'[^']*'|[^\s>]+))?""")


def set_attr(tag, name, value):
    """Walking attributes avoids mistaking quoted text for attribute names."""
    value = escape(str(value))
    name_end = re.match(r"<[^\s/>]+", tag)
    assert name_end, tag
    pos = name_end.end()
    while m := ATTRIBUTE.match(tag, pos):
        if m.group("name").lower() == name:
            if m.group("value") is None:
                return f'{tag[: m.end("name")]}="{value}"{tag[m.end("name") :]}'
            return f'{tag[: m.start("value")]}"{value}"{tag[m.end("value") :]}'
        pos = m.end()
    return f'{tag[:pos]} {name}="{value}"{tag[pos:]}'


DEFAULT_CAPTION = re.compile(
    r'<figcaption class="attachment__caption">\s*(<span class="attachment__name">[^<]*</span>)?\s*'
    r'(<span class="attachment__size">[^<]*</span>)?\s*</figcaption>'
)
PICTURE_FIGURE = re.compile(r'<figure\b[^>]*\battachment--preview\b[^>]*>.*?</figure>', re.S)


PREVIEW_NAME = re.compile(rf"{PREVIEW_DIR}/(.+)-(\d+)x(\d+)\.(?:jpg|png)")


def original_of(preview, link):
    """Older preview names omit the source extension, so their links supply it."""
    m = PREVIEW_NAME.fullmatch(preview)
    for path in (m and m.group(1), link and media_path(link.attrs.get("href"))):
        if path and not path.startswith(PREVIEW_DIR + "/") and default_storage.exists(path):
            return path
    return None


def process_pictures(html):
    """Reserializing the whole document would alter the author's HTML."""
    edits = []
    links_done = set()
    for img in PictureFinder(html).imgs:
        path = media_path(img.attrs.get("src"))
        if path is None or (other_units(img) and not img.from_editor):
            continue
        if img.in_picture or "srcset" in img.attrs:
            continue  # Preserve the author's responsive image choices.
        current = None
        if path.startswith(PREVIEW_DIR + "/"):
            current, path = path, original_of(path, img.link)
            if path is None:
                continue
        size = picture_size(path)
        if size is None:
            continue
        w, h, given = shown_size(img, size)
        new = img.raw
        preview = size[0] >= WIDER * w
        if preview:
            wanted = (DENSITY * w, height_for(DENSITY * w, size))
            m = current and PREVIEW_NAME.fullmatch(current)
            if m and (int(m.group(2)), int(m.group(3))) == wanted and default_storage.exists(m.group(0)):
                preview_path = current
            else:
                try:
                    preview_path = make_preview(path, wanted)
                except UNUSABLE:  # A valid header does not guarantee decodable pixels.
                    continue
            new = set_attr(new, "src", media_url(preview_path))
        elif current:
            new = set_attr(new, "src", media_url(path))
        if img.from_editor or "width" in img.attrs or "height" in img.attrs or (preview and not given):
            new = set_attr(set_attr(new, "width", w), "height", h)
        if img.link is None:
            if preview:
                new = f'<a href="{escape(media_url(path))}">{new}</a>'
        elif img.link.start not in links_done:
            # Caddy ignores Trix's download query parameter.
            href = img.link.attrs.get("href") or ""
            plain = href.removesuffix("?content-disposition=attachment")
            if plain != href:
                edits.append((img.link.start, img.link.raw, set_attr(img.link.raw, "href", plain)))
                links_done.add(img.link.start)
        if new != img.raw:
            edits.append((img.start, img.raw, new))
    for start, old, new in sorted(edits, reverse=True):  # Editing backwards preserves offsets.
        assert html[start : start + len(old)] == old
        html = html[:start] + new + html[start + len(old) :]
    # Trix's filename/size captions add noise.
    return PICTURE_FIGURE.sub(lambda m: DEFAULT_CAPTION.sub("", m.group(0)), html)


class PictureRefusedError(Exception):
    """Unreadable photos may still contain GPS metadata."""


JPEG_START, PNG_START = b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n"


def prepare_upload(name, data):
    ext = os.path.splitext(name)[1].lstrip(".").lower()
    if not re.fullmatch(r"[a-z0-9]{1,10}", ext):
        ext = "bin"
    refused = PictureRefusedError(
        f"Obrázek {name} se nepodařilo zpracovat (je poškozený, nebo má přes 179 megapixelů), "
        "proto se nenahrál: zůstala by v něm metadata, třeba poloha z GPS."
    )
    try:
        im = Image.open(io.BytesIO(data))
    except Image.UnidentifiedImageError as error:
        if data.startswith((JPEG_START, PNG_START)):
            raise refused from error
        return data, ext
    except UNUSABLE as error:
        raise refused from error
    if im.format not in ("JPEG", "MPO", "PNG") or (im.format == "PNG" and getattr(im, "n_frames", 1) > 1):
        return data, ext
    out = io.BytesIO()
    try:
        im.load()
        if im.format == "PNG":
            icc = im.info.get("icc_profile")
            ImageOps.exif_transpose(im).save(out, "PNG", optimize=True, icc_profile=icc)
            return out.getvalue(), "png"
        # JPEG metadata can follow scans or live in appended images.
        im = ImageOps.exif_transpose(im)
        im.thumbnail((UPLOAD_MAX_SIDE, UPLOAD_MAX_SIDE), Image.Resampling.LANCZOS)
        im, icc = in_colours(im, "L" if im.mode == "L" else "RGB")
        # Pillow otherwise copies the source JPEG comment.
        im.save(out, "JPEG", quality=90, optimize=True, progressive=True, icc_profile=icc, comment=b"")
        return out.getvalue(), "jpg"
    except UNUSABLE as error:
        raise refused from error
