from time import time

import pytest
from django.conf import settings
from django.core.cache import cache
from django.test import Client
from test_turnstile import configured_turnstile as configured_turnstile
from test_turnstile import siteverify as siteverify
from test_views import create_post

from jiri_one.models import Comment
from jiri_one.schema import get_expected_signature

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def comment_configuration(settings):
    settings.TURNSTILE_SITE_KEY = ""
    settings.TURNSTILE_SECRET_KEY = ""
    settings.TURNSTILE_SECRET_KEY_FILE = ""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def post():
    return create_post("Antispam test", "Článek s komentáři.")


@pytest.fixture
def draft():
    return {
        "comment_header": " Nadpis ",
        "comment_nick": " Čtenář ",
        "comment_content": " Rozepsaný komentář. ",
        "antispam": "5",
        "cf-turnstile-response": "visitor-token",
    }


def test_unconfigured_form_keeps_question_and_accepts_comment(
    client, post, draft, siteverify
):
    page = client.get(f"/{post.url_cze}/")
    assert b'name="antispam"' in page.content
    assert b"comments.js" not in page.content
    assert b"site-key-for-tests" not in page.content
    result = client.post(f"/{post.url_cze}/", draft)
    assert result.status_code == 302
    assert result["Location"] == f"/{post.url_cze}/#komentare"
    comment = Comment.objects.get()
    assert (comment.title, comment.nick, comment.content) == (
        "Nadpis",
        "Čtenář",
        "Rozepsaný komentář.",
    )
    assert not siteverify.requests


@pytest.mark.parametrize("answer", [None, "", "4", "bot"])
def test_unconfigured_protection_cannot_be_skipped(client, post, draft, answer):
    if answer is None:
        del draft["antispam"]
    else:
        draft["antispam"] = answer
    result = client.post(f"/{post.url_cze}/", draft)
    assert result.status_code == 400
    assert not Comment.objects.exists()
    assert (
        result.context["comment_form"]["comment_content"].value()
        == draft["comment_content"]
    )


def test_incomplete_configuration_still_has_working_fallback(
    client, post, draft, settings
):
    settings.TURNSTILE_SITE_KEY = "site-key-for-tests"
    result = client.post(f"/{post.url_cze}/", draft)
    assert result.status_code == 302
    assert Comment.objects.count() == 1


def test_enabled_form_and_valid_submission(
    client, post, draft, configured_turnstile, siteverify
):
    page = client.get(f"/{post.url_cze}/")
    assert b'name="antispam"' not in page.content
    assert b'data-sitekey="site-key-for-tests"' in page.content
    assert b'data-action="comment"' in page.content
    assert b"server-key-for-tests" not in page.content
    assert b"comments.js" in page.content
    assert b"<noscript>" in page.content
    del draft["antispam"]
    result = client.post(f"/{post.url_cze}/", draft)
    assert result.status_code == 302
    assert Comment.objects.count() == 1
    assert len(siteverify.requests) == 1


def test_missing_token_cannot_fall_back_to_question(
    client, post, draft, configured_turnstile, siteverify
):
    del draft["cf-turnstile-response"]
    result = client.post(f"/{post.url_cze}/", draft)
    assert result.status_code == 400
    assert not Comment.objects.exists()
    assert not siteverify.requests
    assert "ověření" in result.content.decode()


@pytest.mark.parametrize(
    "failure, status", [("invalid", 400), ("expired", 400), ("outage", 503)]
)
def test_failed_verification_preserves_draft_and_escapes_it(
    client, post, draft, configured_turnstile, siteverify, failure, status
):
    draft["comment_content"] = '<script>alert("draft")</script>'
    if failure == "outage":
        siteverify.status = 502
    else:
        code = (
            "timeout-or-duplicate" if failure == "expired" else "invalid-input-response"
        )
        siteverify.payload = {"success": False, "error-codes": [code]}
    result = client.post(f"/{post.url_cze}/", draft)
    assert result.status_code == status
    assert not Comment.objects.exists()
    assert (
        result.context["comment_form"]["comment_content"].value()
        == draft["comment_content"]
    )
    assert b"&lt;script&gt;alert(&quot;draft&quot;)&lt;/script&gt;" in result.content
    assert b"visitor-token" not in result.content
    assert result["Cache-Control"] == "no-store"


def test_same_token_is_verified_again_and_replay_is_refused(
    client, post, draft, configured_turnstile, siteverify
):
    assert client.post(f"/{post.url_cze}/", draft).status_code == 302
    siteverify.payload = {"success": False, "error-codes": ["timeout-or-duplicate"]}
    assert client.post(f"/{post.url_cze}/", draft).status_code == 400
    assert Comment.objects.count() == 1
    assert len(siteverify.requests) == 2


@pytest.mark.parametrize(
    "field, value",
    [
        ("website", "https://spam.example"),
        ("comment_header", " "),
        ("comment_header", "x" * 101),
        ("comment_nick", ""),
        ("comment_nick", "x" * 21),
        ("comment_content", " "),
        ("comment_content", "x" * 2001),
    ],
)
def test_invalid_fields_and_honeypot_reject_before_provider(
    client, post, draft, configured_turnstile, siteverify, field, value
):
    draft[field] = value
    result = client.post(f"/{post.url_cze}/", draft)
    assert result.status_code == 400
    assert not Comment.objects.exists()
    assert not siteverify.requests


def test_web_rate_limit_rejects_attempts_without_calling_provider(
    client, post, draft, configured_turnstile, siteverify
):
    draft["cf-turnstile-response"] = ""
    for _ in range(12):
        assert client.post(f"/{post.url_cze}/", draft).status_code == 400
    result = client.post(f"/{post.url_cze}/", draft, HTTP_X_FORWARDED_FOR="another-ip")
    assert result.status_code == 429
    assert result["Retry-After"] == "3600"
    assert not siteverify.requests
    assert not Comment.objects.exists()


def test_csrf_is_required_even_with_valid_token(
    post, draft, configured_turnstile, siteverify
):
    client = Client(enforce_csrf_checks=True)
    assert client.post(f"/{post.url_cze}/", draft).status_code == 403
    assert not siteverify.requests
    client.get(f"/{post.url_cze}/")
    draft["csrfmiddlewaretoken"] = client.cookies["csrftoken"].value
    assert client.post(f"/{post.url_cze}/", draft).status_code == 302
    assert Comment.objects.count() == 1


def test_missing_post_returns_404_without_verifying_token(
    client, draft, configured_turnstile, siteverify
):
    assert client.get("/neexistuje/").status_code == 404
    assert client.post("/neexistuje/", draft).status_code == 404
    assert not siteverify.requests


def graphql_comment(client, post, token=None, *, signature_valid=True):
    timestamp = str(int(time()))
    signature = get_expected_signature(
        settings.FLUTTER_API_SECRET, post.id, "Title", "Content", "Nick", timestamp
    )
    return client.post(
        "/graphql",
        data={
            "query": """mutation($id: Int!, $key: String!, $timestamp: String!, $signature: String!, $token: String) {
                createComment(postId: $id, title: "Title", content: "Content", nick: "Nick",
                    apiKey: $key, timestamp: $timestamp, signature: $signature, turnstileToken: $token) {
                    success
                }
            }""",
            "variables": {
                "id": post.id,
                "key": settings.FLUTTER_API_KEY,
                "timestamp": timestamp,
                "signature": signature if signature_valid else "wrong-signature",
                "token": token,
            },
        },
        content_type="application/json",
    ).json()


@pytest.fixture
def api_credentials(settings):
    settings.FLUTTER_API_KEY = "test-api-key"
    settings.FLUTTER_API_SECRET = "test-api-secret"


def test_graphql_cannot_bypass_turnstile(
    client, post, api_credentials, configured_turnstile, siteverify
):
    result = graphql_comment(client, post)
    assert "errors" in result
    assert not Comment.objects.exists()
    assert not siteverify.requests


def test_graphql_requires_signature_and_verification(
    client, post, api_credentials, configured_turnstile, siteverify
):
    rejected = graphql_comment(client, post, "visitor-token", signature_valid=False)
    assert rejected["errors"][0]["message"] == "Invalid request signature."
    assert not siteverify.requests
    accepted = graphql_comment(client, post, "visitor-token")
    assert accepted["data"]["createComment"]["success"] is True
    assert Comment.objects.count() == 1
    assert len(siteverify.requests) == 1


def test_graphql_and_web_share_rate_limit(
    client, post, draft, api_credentials, configured_turnstile, siteverify
):
    for _ in range(12):
        assert "errors" in graphql_comment(client, post)
    result = client.post(f"/{post.url_cze}/", draft)
    assert result.status_code == 429
    assert not siteverify.requests
