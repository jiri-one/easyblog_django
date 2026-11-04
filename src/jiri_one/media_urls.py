import json
import re
from html import escape, unescape
from html.parser import HTMLParser
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from django.http import Http404, HttpResponsePermanentRedirect

from jiri_one.pictures import ATTRIBUTE

LEGACY_MEDIA_ROUTE = (
    r"^(?:wp-content(?:/|$)|(?:files|soubory)/(?:.*/)?wp-content(?:/|$)).*$"
)
URL_ATTRIBUTES = {"src", "href", "poster", "data", "background"}
SPACE = " \t\n\r\f"
CSS_URL = re.compile(
    r"""/\*.*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|"""
    r"""(?<![\w-])url\(\s*(?:"(?P<double>[^"\\]*)"|'(?P<single>[^'\\]*)'|(?P<bare>[^\s'"()\\]*))\s*\)""",
    re.I | re.S,
)


def without_wordpress(path):
    return "/".join(part for part in path.split("/") if part != "wp-content")


def canonical_media_url(url):
    try:
        parts = urlsplit(url.strip())
        if parts.scheme not in ("", "http", "https"):
            return url
        if parts.netloc:
            if (
                parts.hostname not in {"jiri.one", "www.jiri.one"}
                or parts.username is not None
                or parts.password is not None
                or parts.port not in (None, 443 if parts.scheme != "http" else 80)
            ):
                return url
        elif parts.scheme:
            return url
        path = unquote(parts.path, errors="strict")
    except (ValueError, UnicodeError):
        return url
    if "\\" in path or any(ord(char) < 32 for char in path):
        return url
    # Old hand-written HTML also uses media paths relative to the article.
    if not parts.netloc:
        while path.startswith(("./", "../")):
            path = path.split("/", 1)[1]
    path = "/" + path.lstrip("/")
    if ".." in path.split("/") or "." in path.split("/") or "//" in path:
        return url
    if path.startswith(("/files/", "/soubory/")):
        relative = path.split("/", 2)[2]
    elif path == "/wp-content" or path.startswith("/wp-content/"):
        relative = path[1:]
    else:
        return url
    if "wp-content" not in relative.split("/"):
        return url
    path = "/files/" + quote(without_wordpress(relative), safe="/-_.~")
    return urlunsplit(("", "", path, parts.query, parts.fragment))


def legacy_media_redirect(request):
    original = request.get_full_path()
    target = canonical_media_url(original)
    if target == original:
        raise Http404
    return HttpResponsePermanentRedirect(target)


def rewrite_srcset(value, rewrite):
    edits = []
    pos = 0
    while pos < len(value):
        while pos < len(value) and value[pos] in SPACE + ",":
            pos += 1
        start = pos
        while pos < len(value) and value[pos] not in SPACE:
            pos += 1
        end = pos
        while end > start and value[end - 1] == ",":
            end -= 1
        if end > start:
            edits.append((start, end, rewrite(value[start:end])))
        if end != pos:
            continue
        # A comma inside a data URL belongs to the URL; descriptors end at a comma.
        depth = 0
        while pos < len(value):
            char = value[pos]
            pos += 1
            if char == "(":
                depth += 1
            elif char == ")":
                depth = max(0, depth - 1)
            elif char == "," and depth == 0:
                break
    for start, end, replacement in reversed(edits):
        value = value[:start] + replacement + value[end:]
    return value


def rewrite_css(value, rewrite):
    def replace(match):
        group = next(
            (
                name
                for name in ("double", "single", "bare")
                if match.group(name) is not None
            ),
            None,
        )
        if group is None:
            return match.group()
        start, end = match.span(group)
        return (
            value[match.start() : start]
            + rewrite(match.group(group))
            + value[end : match.end()]
        )

    return CSS_URL.sub(replace, value)


class MediaHTML(HTMLParser):
    def __init__(self, html, rewrite):
        super().__init__(convert_charrefs=False)
        self.html = html
        self.rewrite = rewrite
        self.lines = [0] + [match.end() for match in re.finditer("\n", html)]
        self.edits = []
        self.in_style = False
        self.feed(html)
        self.close()

    def attribute(self, name, value):
        if name in URL_ATTRIBUTES:
            return self.rewrite(value)
        if name in {"srcset", "imagesrcset"}:
            return rewrite_srcset(value, self.rewrite)
        if name == "style":
            return rewrite_css(value, self.rewrite)
        if name == "data-trix-attachment":
            try:
                data = json.loads(value)
            except (ValueError, RecursionError):
                return value
            if isinstance(data, dict):
                updated = dict(data)
                for key in ("url", "href"):
                    if isinstance(data.get(key), str):
                        updated[key] = self.rewrite(data[key])
                if isinstance(data.get("content"), str):
                    updated["content"] = rewrite_media_html(
                        data["content"], self.rewrite
                    )
                if updated != data:
                    return json.dumps(
                        updated, ensure_ascii=False, separators=(",", ":")
                    )
        return value

    def handle_starttag(self, tag, attrs):
        if tag == "style":
            self.in_style = True
        raw = self.get_starttag_text() or ""
        name = re.match(r"<[^\s/>]+", raw)
        if not name:
            return
        line, column = self.getpos()
        offset = self.lines[line - 1] + column
        pos = name.end()
        while match := ATTRIBUTE.match(raw, pos):
            pos = match.end()
            written = match.group("value")
            if written is None:
                continue
            quoted = written[0] in "\"'"
            value = unescape(written[1:-1] if quoted else written)
            updated = self.attribute(match.group("name").lower(), value)
            if updated != value:
                self.edits.append(
                    (
                        offset + match.start("value"),
                        offset + match.end("value"),
                        '"' + escape(updated, quote=True) + '"',
                    )
                )

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag == "style":
            self.in_style = False

    def handle_data(self, data):
        if self.in_style:
            updated = rewrite_css(data, self.rewrite)
            if updated != data:
                line, column = self.getpos()
                start = self.lines[line - 1] + column
                self.edits.append((start, start + len(data), updated))

    def result(self):
        result = self.html
        for start, end, value in reversed(self.edits):
            result = result[:start] + value + result[end:]
        return result


def rewrite_media_html(html, rewrite=canonical_media_url):
    return MediaHTML(html, rewrite).result() if html else html
