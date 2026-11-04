import io
import json
import os
from html import escape, unescape

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError
from django.db.models.query import QuerySet

from jiri_one.media_urls import canonical_media_url, rewrite_media_html
from jiri_one.models import Author, Post


@pytest.mark.parametrize(
    "prefix",
    [
        "/files/",
        "/soubory/",
        "/",
        "files/",
        "./files/",
        "../files/",
        "https://jiri.one/files/",
        "http://www.jiri.one/soubory/",
        "//jiri.one/",
        "https://JIRI.ONE:443/files/",
    ],
)
def test_local_urls(prefix):
    url = prefix + "wp-content/uploads/Příliš%20žlutý.jpg?size=2&x=3#image"
    assert (
        canonical_media_url(url)
        == "/files/uploads/P%C5%99%C3%ADli%C5%A1%20%C5%BElut%C3%BD.jpg?size=2&x=3#image"
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://other.test/wp-content/a.jpg",
        "https://jiri.one.evil/files/wp-content/a.jpg",
        "https://user@jiri.one/wp-content/a.jpg",
        "https://jiri.one:123/wp-content/a.jpg",
        "javascript:/files/wp-content/a.jpg",
        "data:image/png,/files/wp-content/a.jpg",
        "/files/wp-content/%2e%2e/secret",
        "/files/wp-content/../secret",
        "/files/wp-content/a%00.jpg",
        "/files/wp-content/a%5cb.jpg",
        "https://[",
        "/files/a.jpg?url=/wp-content/a.jpg",
        "/files/wp-content-other/a.jpg",
        "https:/files/wp-content/a.jpg",
        "/files/wp-content/%ff.jpg",
    ],
)
def test_unrelated_or_unsafe_urls_are_unchanged(url):
    assert canonical_media_url(url) == url


def test_previews_and_encoded_paths():
    assert (
        canonical_media_url("/files/nahledy/wp-content/a.jpg-200x100.jpg")
        == "/files/nahledy/a.jpg-200x100.jpg"
    )
    assert canonical_media_url("/files/%77p-content/a%23b.jpg") == "/files/a%23b.jpg"
    assert canonical_media_url("/wp-content/") == "/files/"


def test_html_preserves_prose_markup_and_other_sites():
    html = (
        '<!-- /files/wp-content/comment.jpg -->\n<p title="src=/files/wp-content/title.jpg">Text</p>'
        "<A HREF='/files/wp-content/a.jpg?x=1&amp;y=2'><IMG SRC=/files/wp-content/b.jpg width='10'></A>"
        '<video poster="/files/wp-content/c.jpg"><source src="/files/wp-content/d.mp4" /></video>'
        '<object data="/files/wp-content/a.pdf"></object><img src="https://other.test/wp-content/b.jpg">'
        '<script>const url="/files/wp-content/script.jpg";</script>'
    )
    expected = html.replace(
        "HREF='/files/wp-content/a.jpg?x=1&amp;y=2'", 'HREF="/files/a.jpg?x=1&amp;y=2"'
    )
    expected = expected.replace("SRC=/files/wp-content/b.jpg", 'SRC="/files/b.jpg"')
    for filename in ("c.jpg", "d.mp4", "a.pdf"):
        expected = expected.replace(
            "/files/wp-content/" + filename, "/files/" + filename
        )
    assert rewrite_media_html(html) == expected
    assert rewrite_media_html(expected) == expected


def test_srcset_keeps_descriptors_data_urls_and_commas():
    html = (
        '<picture><source srcset="/files/wp-content/a.jpg 320w, /files/wp-content/b.jpg 640w">'
        '<img srcset="data:image/svg+xml,%3Csvg%3E 1x, //jiri.one/wp-content/c.jpg?crop=1,2 2x" '
        'src="/files/wp-content/a.jpg"></picture>'
        '<link imagesrcset="/files/wp-content/a.jpg, /files/wp-content/b.jpg 2x">'
    )
    expected = html.replace("/files/wp-content/", "/files/").replace(
        "//jiri.one/wp-content/", "/files/"
    )
    assert rewrite_media_html(html) == expected


def test_trix_urls_and_nested_html_but_not_filename():
    attachment = {
        "url": "http://jiri.one/files/wp-content/a.jpg",
        "href": "/files/wp-content/a.jpg?download=1",
        "filename": "/files/wp-content/a.jpg",
        "content": '<a href="/wp-content/a.jpg"><img src="/files/wp-content/a.jpg"></a>',
        "width": 1600,
    }
    html = (
        '<figure data-trix-attachment="'
        + escape(json.dumps(attachment))
        + '"></figure>'
    )
    result = rewrite_media_html(html)
    updated = json.loads(
        unescape(result.split('data-trix-attachment="')[1].split('"')[0])
    )
    assert updated == {
        **attachment,
        "url": "/files/a.jpg",
        "href": "/files/a.jpg?download=1",
        "content": '<a href="/files/a.jpg"><img src="/files/a.jpg"></a>',
    }
    assert rewrite_media_html(result) == result
    broken = '<figure data-trix-attachment="{broken /wp-content/a.jpg}"></figure>'
    assert rewrite_media_html(broken) == broken


def test_css_backgrounds():
    html = (
        '<style>.cover {background: url("/files/wp-content/a.jpg")}</style>'
        "<p style=\"background: url('/files/wp-content/a.jpg'); color: red\">Hi</p>"
    )
    assert rewrite_media_html(html) == (
        '<style>.cover {background: url("/files/a.jpg")}</style>'
        '<p style="background: url(&#x27;/files/a.jpg&#x27;); color: red">Hi</p>'
    )


def test_css_comments_and_strings_are_unchanged():
    html = '<style>/* url(/files/wp-content/a.jpg) */ p::after {content: "url(/files/wp-content/a.jpg)"}</style>'
    assert rewrite_media_html(html) == html


@pytest.mark.parametrize(
    "path",
    [
        "/wp-content/a%20b.jpg",
        "/files/wp-content/a%20b.jpg",
        "/soubory/wp-content/a%20b.jpg",
        "/files/nahledy/wp-content/a%20b.jpg",
    ],
)
def test_legacy_redirect(client, path):
    response = client.get(path + "?x=1&size=2")
    assert response.status_code == 301
    prefix = "/files/nahledy/" if "nahledy" in path else "/files/"
    assert response["Location"] == prefix + "a%20b.jpg?x=1&size=2"


def test_unsafe_redirect(client):
    assert client.get("/files/wp-content/%2e%2e/secret").status_code == 404


@pytest.fixture
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.MEDIA_URL = "/files/"
    return tmp_path


def put(media, path, data=b"public media"):
    file = media / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(data)
    return file


def post_with_html(html, english=None, title="Test"):
    author, _ = Author.objects.get_or_create(nick="Test", first_name="A", last_name="B")
    post = Post.objects.create(title_cze=title, author=author, edit_as_html=True)
    Post.objects.filter(pk=post.pk).update(content_cze=html, content_eng=english)
    post.refresh_from_db()
    return post


def run(*args):
    out = io.StringIO()
    call_command("migrate_wordpress_media", *args, stdout=out)
    return out.getvalue()


@pytest.mark.django_db
def test_audit_stage_apply_and_repeat_preserve_content_and_metadata(media, monkeypatch):
    old = put(media, "wp-content/a.jpg")
    preview = put(media, "nahledy/wp-content/a.jpg-200x100.jpg", b"preview")
    html = '<p>Hello</p><a href="/files/wp-content/a.jpg"><img src="/files/nahledy/wp-content/a.jpg-200x100.jpg"></a>'
    post = post_with_html(html, '<img src="https://jiri.one/wp-content/a.jpg">')
    modified, published, slug = post.mod_time, post.pub_time, post.url_cze
    untouched = put(media, "christmas.jpg", b"Christmas")

    def unexpected_save(*args, **kwargs):
        raise AssertionError("Migration must bypass model.save()")

    monkeypatch.setattr(Post, "save", unexpected_save)
    assert "Audit only" in run()
    assert old.exists() and preview.exists() and not (media / "a.jpg").exists()
    assert "Targets staged" in run("--stage")
    post.refresh_from_db()
    assert post.content_cze == html and old.exists()
    assert (media / "a.jpg").read_bytes() == b"public media"
    assert "Migration complete" in run("--apply")
    post.refresh_from_db()
    assert post.content_cze == html.replace("wp-content/", "")
    assert post.content_eng == '<img src="/files/a.jpg">'
    assert (post.mod_time, post.pub_time, post.url_cze) == (modified, published, slug)
    assert (
        not (media / "wp-content").exists()
        and not (media / "nahledy/wp-content").exists()
    )
    assert untouched.read_bytes() == b"Christmas"
    assert "0 files, 0 posts" in run("--apply")


@pytest.mark.django_db
def test_collision_preflight_leaves_everything_untouched(media):
    put(media, "wp-content/a.jpg")
    put(media, "wp-content/z.jpg")
    put(media, "z.jpg", b"different")
    post = post_with_html('<img src="/files/wp-content/a.jpg">')
    with pytest.raises(CommandError, match="collide"):
        run("--apply")
    post.refresh_from_db()
    assert "wp-content" in post.content_cze
    assert not (media / "a.jpg").exists()
    assert (media / "z.jpg").read_bytes() == b"different"


@pytest.mark.django_db
def test_identical_collision_is_reused_and_empty_directories_removed(media):
    put(media, "wp-content/a.jpg")
    target = put(media, "a.jpg")
    (media / "wp-content/empty/nested").mkdir(parents=True)
    assert "(reuse)" in run("--apply")
    assert target.read_bytes() == b"public media"
    assert not (media / "wp-content").exists()


@pytest.mark.parametrize("kind", ["source", "target", "parent"])
@pytest.mark.django_db
def test_symlinks_are_refused(media, kind):
    put(media, "wp-content/sub/a.jpg")
    other = put(media, "other.jpg")
    if kind == "source":
        (media / "wp-content/link.jpg").symlink_to(other)
    elif kind == "target":
        (media / "sub").mkdir()
        (media / "sub/a.jpg").symlink_to(other)
    else:
        (media / "sub").symlink_to(media / "wp-content/sub", target_is_directory=True)
    with pytest.raises(CommandError, match="Symlink"):
        run("--apply")
    assert (media / "wp-content/sub/a.jpg").exists()


@pytest.mark.django_db
def test_two_sources_cannot_map_to_different_bytes(media):
    put(media, "wp-content/a.jpg")
    put(media, "wp-content/wp-content/a.jpg", b"different")
    with pytest.raises(CommandError, match="collide"):
        run("--apply")


@pytest.mark.django_db
def test_file_directory_collision(media):
    put(media, "wp-content/a")
    put(media, "a/wp-content/b.jpg")
    with pytest.raises(CommandError, match="regular file|collision"):
        run("--apply")


@pytest.mark.django_db
def test_missing_reference_needs_explicit_acknowledgement(media):
    old = put(media, "wp-content/a.jpg")
    post = post_with_html('<img src="/files/wp-content/missing.jpg">')
    assert "MISSING /files/wp-content/missing.jpg" in run()
    with pytest.raises(CommandError, match="Missing files"):
        run("--apply")
    assert old.exists() and not (media / "a.jpg").exists()
    run("--apply", "--allow-missing")
    post.refresh_from_db()
    assert post.content_cze == '<img src="/files/missing.jpg">'
    assert not (media / "missing.jpg").exists()


@pytest.mark.django_db
def test_excluded_post_stays_byte_for_byte(media):
    put(media, "wp-content/a.jpg")
    html = '<img src="/files/wp-content/a.jpg">'
    post = post_with_html(html, title="Vánoce")
    run("--apply", "--exclude-post", str(post.pk))
    post.refresh_from_db()
    assert post.content_cze == html
    assert (media / "a.jpg").exists()


@pytest.mark.django_db
def test_database_failure_keeps_old_names_and_posts(media, monkeypatch):
    old = put(media, "wp-content/a.jpg")
    post = post_with_html('<img src="/files/wp-content/a.jpg">')

    def fail(*args, **kwargs):
        raise DatabaseError("test failure")

    with monkeypatch.context() as patch:
        patch.setattr(QuerySet, "update", fail)
        with pytest.raises(DatabaseError, match="test failure"):
            run("--apply")
    post.refresh_from_db()
    assert "wp-content" in post.content_cze and old.exists()
    assert (media / "a.jpg").read_bytes() == old.read_bytes()
    run("--apply")


@pytest.mark.django_db
def test_partial_staging_can_be_retried(media, monkeypatch):
    put(media, "wp-content/a.jpg")
    put(media, "wp-content/b.jpg")
    real_link = os.link

    def fail_second(source, target, **kwargs):
        if source.name == "b.jpg":
            raise OSError("test failure")
        return real_link(source, target, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "link", fail_second)
        with pytest.raises(CommandError, match="interrupted"):
            run("--apply")
    assert (media / "wp-content/a.jpg").exists() and (
        media / "wp-content/b.jpg"
    ).exists()
    run("--apply")
    assert (media / "a.jpg").exists() and (media / "b.jpg").exists()


def test_requires_canonical_media_setting(media, settings):
    settings.MEDIA_URL = "/media/"
    with pytest.raises(CommandError, match="MEDIA_URL"):
        run()


def test_unreadable_source_directory_stops_before_writes(media, monkeypatch):
    put(media, "wp-content/a.jpg")
    real_scandir = os.scandir

    def fail(path):
        if str(path) == str(media / "wp-content"):
            raise PermissionError("test failure")
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", fail)
    with pytest.raises(CommandError, match="interrupted"):
        run("--apply")
    assert not (media / "a.jpg").exists()
