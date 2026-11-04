from bs4 import BeautifulSoup
from django.contrib.syndication.views import Feed
from django.urls import reverse
from django.utils.html import escape
from django.utils.text import Truncator

from jiri_one.models import Post


class LatestPostsFeed(Feed):
    title = "Jiřího blog"
    link = "/"
    description = "Nejnovější zápisky z Jiřího blogu."
    item_guid_is_permalink = False

    def items(self):
        return Post.objects.order_by("-pub_time", "-pk")[:20]

    def item_description(self, item: Post):
        text = BeautifulSoup(item.content_cze, "html.parser").get_text(" ", strip=True)
        return escape(Truncator(text).words(60))

    def item_link(self, item: Post):
        return reverse("jiri_one:post", args=[item.url_cze])

    def item_guid(self, item: Post):
        return f"jiri.one:post:{item.pk}:{item.pub_time.isoformat()}"

    def item_pubdate(self, item: Post):
        return item.pub_time

    def item_updateddate(self, item: Post):
        return item.mod_time
