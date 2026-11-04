from datetime import timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from xml.etree import ElementTree

import pytest
from bs4 import BeautifulSoup
from django.urls import reverse
from django.utils import timezone
from test_views import create_post

from jiri_one.models import Post

pytestmark = pytest.mark.django_db


def test_empty_feed(client):
    response = client.get(reverse("jiri_one:rss"), secure=True)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/rss+xml; charset=utf-8"
    root = ElementTree.fromstring(response.content)
    assert root.attrib["version"] == "2.0"
    assert root.findtext("channel/title") == "Jiřího blog"
    assert root.findtext("channel/link") == "https://testserver/"
    assert root.findtext("channel/language") == "cs"
    assert root.findall("channel/item") == []


def test_post_metadata_and_readable_excerpt(client):
    post = create_post(
        title_cze="Český zápisek",
        content_cze=(
            "<p>První odstavec &amp; čeština.</p>"
            "<p>Druhý odstavec s <a href='/jiny-zapisek/'>odkazem</a> "
            "a kódem <code>&lt;em&gt;text&lt;/em&gt;</code>.</p>"
        ),
    )

    response = client.get(reverse("jiri_one:rss"), secure=True)

    assert response.status_code == 200
    item = ElementTree.fromstring(response.content).find("channel/item")
    assert item is not None
    assert item.findtext("title") == post.title_cze
    assert item.findtext("link") == f"https://testserver/{post.url_cze}/"
    excerpt = item.findtext("description")
    assert excerpt is not None
    assert "<em>" not in excerpt
    assert "<a " not in excerpt
    assert unescape(excerpt) == (
        "První odstavec & čeština. Druhý odstavec s odkazem a kódem <em>text</em> ."
    )
    pubdate = item.findtext("pubDate")
    assert pubdate is not None
    assert parsedate_to_datetime(pubdate) == post.pub_time.replace(microsecond=0)
    assert parsedate_to_datetime(response["Last-Modified"]) == post.mod_time.replace(
        microsecond=0
    )


def test_only_latest_twenty_posts_in_publication_order(client):
    newest = timezone.now()
    posts = []
    for index in range(22):
        post = create_post(title_cze=f"Zápisek {index}", content_cze="Krátký text.")
        Post.objects.filter(pk=post.pk).update(pub_time=newest - timedelta(days=index))
        posts.append(post)

    response = client.get(reverse("jiri_one:rss"))

    assert response.status_code == 200
    items = ElementTree.fromstring(response.content).findall("channel/item")
    assert [item.findtext("title") for item in items] == [
        post.title_cze for post in posts[:20]
    ]


def test_excerpt_is_short(client):
    create_post(
        title_cze="Dlouhý zápisek", content_cze="<p>" + "slovo " * 1000 + "</p>"
    )

    response = client.get(reverse("jiri_one:rss"))

    assert response.status_code == 200
    excerpt = ElementTree.fromstring(response.content).findtext(
        "channel/item/description"
    )
    assert excerpt is not None
    assert excerpt.startswith("slovo ")
    assert len(excerpt.split()) < 100


def test_renaming_post_keeps_guid_and_updates_link(client):
    post = create_post(title_cze="Původní název", content_cze="Text.")
    before = client.get(reverse("jiri_one:rss"))
    original_guid = ElementTree.fromstring(before.content).findtext("channel/item/guid")

    post.title_cze = "Nový název"
    post.save()
    after = client.get(reverse("jiri_one:rss"))

    item = ElementTree.fromstring(after.content).find("channel/item")
    assert item is not None
    guid = item.find("guid")
    assert guid is not None
    assert guid.text == original_guid
    assert guid.attrib["isPermaLink"] == "false"
    assert item.findtext("link") == f"http://testserver/{post.url_cze}/"


def test_reusing_deleted_post_id_does_not_reuse_guid(client):
    create_post(title_cze="Starší zápisek", content_cze="Text.")
    deleted = create_post(title_cze="Smazaný zápisek", content_cze="Text.")
    deleted_id = deleted.pk
    before = client.get(reverse("jiri_one:rss"))
    original_guid = ElementTree.fromstring(before.content).findtext("channel/item/guid")
    assert original_guid is not None

    deleted.delete()
    replacement = create_post(title_cze="Nový zápisek", content_cze="Jiný text.")
    after = client.get(reverse("jiri_one:rss"))

    assert replacement.pk == deleted_id
    new_guid = ElementTree.fromstring(after.content).findtext("channel/item/guid")
    assert new_guid is not None
    assert new_guid != original_guid


def test_homepage_offers_rss_subscription_and_discovery(client):
    response = client.get("/")

    assert response.status_code == 200
    page = BeautifulSoup(response.content, "html.parser")
    discovery = page.find("link", rel="alternate", type="application/rss+xml")
    assert discovery is not None
    assert discovery["href"] == reverse("jiri_one:rss")
    subscription = page.select_one(".feed-subscription a")
    assert subscription is not None
    assert subscription["href"] == reverse("jiri_one:rss")
    assert "Odebírat nové zápisky přes RSS" in subscription.get_text()
