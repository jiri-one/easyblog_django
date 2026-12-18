import pytest
from bs4 import BeautifulSoup
from django.contrib.staticfiles import finders
from django.test import TestCase
from PIL import Image

from jiri_one.models import Author, Post

SITE_DESCRIPTION = "Osobní blog o knihách, Linuxu, programování a prostě o životě."


def create_post(title_cze: str, content_cze: str) -> Post:
    author, _ = Author.objects.get_or_create(
        nick="Test",
        defaults={"nick": "Test", "first_name": "Test", "last_name": "Test"},
    )
    return Post.objects.create(
        title_cze=title_cze, content_cze=content_cze, author=author
    )


class PostModelTests(TestCase):
    def test_post_is_displayed(self):
        post = create_post(title_cze="Test", content_cze="Test content.")
        assert isinstance(post, Post)
        response = self.client.get("/")
        self.assertQuerySetEqual(
            response.context["posts"],
            [post],
        )


def link_preview(response):
    soup = BeautifulSoup(response.content, "html.parser")
    assert soup.title is not None
    tags = soup.select("meta[property^='og:'], meta[name='description'], meta[name='twitter:card']")
    meta = {str(tag.get("property") or tag["name"]): str(tag["content"]) for tag in tags}
    assert len(meta) == len(tags), "duplicate preview tags"
    return soup.title.string, meta


@pytest.mark.django_db
def test_index_link_preview_ignores_post_pictures(client):
    create_post("Šťastný nový rok", '<p><img src="/files/ohnostroj.gif" width="240" height="180"></p>')

    title, meta = link_preview(client.get("/?lang=eng", secure=True))

    assert title == "Jiřího blog"
    assert meta == {
        "description": SITE_DESCRIPTION,
        "og:type": "website",
        "og:title": "Jiřího blog",
        "og:description": SITE_DESCRIPTION,
        "og:site_name": "Jiřího blog",
        "og:locale": "cs_CZ",
        "og:url": "https://testserver/",
        "og:image": "https://testserver/static/img/og-image.png",
        "og:image:width": "1200",
        "og:image:height": "630",
        "og:image:alt": "Logo Jiřího blogu",
        "twitter:card": "summary",
    }
    image_path = finders.find("img/og-image.png")
    assert isinstance(image_path, str)
    with Image.open(image_path) as image:
        assert image.size == (1200, 630)


@pytest.mark.django_db
def test_post_link_preview_names_the_post(client):
    post = create_post(
        'Kniha "Duna" & <spol>',
        "<p>První <b>věta</b>.</p>" + "<p>slovo</p>" * 40 + '<img src="/files/obalka.jpg">',
    )

    title, meta = link_preview(client.get(f"/{post.url_cze}/", secure=True))

    assert title == 'Kniha "Duna" & <spol> – Jiřího blog'
    assert meta["og:type"] == "article"
    assert meta["og:title"] == 'Kniha "Duna" & <spol>'
    assert meta["description"] == meta["og:description"] == "První věta . " + "slovo " * 26 + "slovo…"
    assert meta["og:url"] == f"https://testserver/{post.url_cze}/"
    assert meta["og:image"] == "https://testserver/static/img/og-image.png"
