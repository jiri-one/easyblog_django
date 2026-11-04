import asyncio
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import RequestFactory

from jiri_one.antispam import (
    SITEVERIFY_URL,
    TurnstileUnavailableError,
    comment_rate_limited,
    get_client_ip,
    turnstile_enabled,
    verify_turnstile,
)
from jiri_one.checks import check_turnstile_configuration, check_turnstile_deployment


@pytest.fixture
def configured_turnstile(settings):
    settings.DEBUG = False
    settings.TURNSTILE_SITE_KEY = "site-key-for-tests"
    settings.TURNSTILE_SECRET_KEY = "server-key-for-tests"
    settings.TURNSTILE_SECRET_KEY_FILE = ""
    settings.TURNSTILE_HOSTNAMES = ["jiri.one", "www.jiri.one"]


@pytest.fixture
def siteverify(monkeypatch):
    state = SimpleNamespace(
        payload={"success": True, "hostname": "jiri.one", "action": "comment"},
        status=200,
        error=None,
        content=None,
        requests=[],
        timeouts=[],
    )
    client_type = httpx.AsyncClient

    def handler(request):
        state.requests.append(request)
        if state.error:
            raise state.error
        if state.content is not None:
            return httpx.Response(state.status, content=state.content)
        return httpx.Response(state.status, json=state.payload)

    def client(**kwargs):
        state.timeouts.append(kwargs["timeout"])
        return client_type(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr("jiri_one.antispam.httpx.AsyncClient", client)
    return state


def test_siteverify_success(configured_turnstile, siteverify):
    asyncio.run(verify_turnstile("visitor-token"))
    request = siteverify.requests[0]
    assert str(request.url) == SITEVERIFY_URL
    assert request.method == "POST"
    assert parse_qs(request.content.decode()) == {
        "secret": ["server-key-for-tests"],
        "response": ["visitor-token"],
    }
    assert siteverify.timeouts == [5.0]


@pytest.mark.parametrize("token", ["", "x" * 2049])
def test_missing_or_oversized_token_never_calls_provider(
    configured_turnstile, siteverify, token
):
    with pytest.raises(ValidationError):
        asyncio.run(verify_turnstile(token))
    assert not siteverify.requests


@pytest.mark.parametrize(
    "payload",
    [
        {"success": False, "error-codes": ["invalid-input-response"]},
        {"success": False, "error-codes": ["timeout-or-duplicate"]},
        {"success": True, "hostname": "jiri.one.evil.example", "action": "comment"},
        {"success": True, "hostname": "jiri.one", "action": "login"},
        {"success": True},
    ],
)
def test_rejected_token_or_wrong_context(configured_turnstile, siteverify, payload):
    siteverify.payload = payload
    with pytest.raises(ValidationError) as caught:
        asyncio.run(verify_turnstile("visitor-token"))
    assert not isinstance(caught.value, TurnstileUnavailableError)
    if "timeout-or-duplicate" in payload.get("error-codes", []):
        assert "vypršelo" in str(caught.value)


@pytest.mark.parametrize(
    "failure",
    [
        "http",
        "timeout",
        "connect",
        "json",
        "list",
        "success-type",
        "internal",
        "secret",
        "codes-type",
    ],
)
def test_provider_failure_is_closed_and_redacted(
    configured_turnstile, siteverify, failure, caplog
):
    if failure == "http":
        siteverify.status = 503
    elif failure == "timeout":
        siteverify.error = httpx.ReadTimeout("visitor-token server-key-for-tests")
    elif failure == "connect":
        siteverify.error = httpx.ConnectError("visitor-token server-key-for-tests")
    elif failure == "json":
        siteverify.content = b"not JSON"
    elif failure == "list":
        siteverify.payload = []
    elif failure == "success-type":
        siteverify.payload = {"success": "true"}
    else:
        codes = {
            "internal": ["internal-error"],
            "secret": ["invalid-input-secret"],
            "codes-type": "bad",
        }
        siteverify.payload = {"success": False, "error-codes": codes[failure]}
    with pytest.raises(TurnstileUnavailableError):
        asyncio.run(verify_turnstile("visitor-token"))
    assert "visitor-token" not in caplog.text
    assert "server-key-for-tests" not in caplog.text


def test_complete_configuration_enables_protection(configured_turnstile):
    assert turnstile_enabled()
    assert check_turnstile_configuration(None) == []
    assert check_turnstile_deployment(None) == []


@pytest.mark.parametrize(
    "missing", ["TURNSTILE_SITE_KEY", "TURNSTILE_SECRET_KEY", "TURNSTILE_HOSTNAMES"]
)
def test_partial_configuration_warns_and_preserves_fallback(
    configured_turnstile, settings, missing
):
    setattr(settings, missing, [] if missing == "TURNSTILE_HOSTNAMES" else "")
    assert not turnstile_enabled()
    assert check_turnstile_configuration(None)[0].id == "jiri_one.W001"
    assert check_turnstile_deployment(None)[0].id == "jiri_one.W003"


@pytest.mark.parametrize(
    "key_name, key",
    [
        ("TURNSTILE_SITE_KEY", "1x00000000000000000000AA"),
        ("TURNSTILE_SECRET_KEY", "1x0000000000000000000000000000000AA"),
    ],
)
def test_dummy_keys_cannot_activate_in_production(
    configured_turnstile, settings, key_name, key
):
    setattr(settings, key_name, key)
    assert not turnstile_enabled()
    assert check_turnstile_configuration(None)[0].id == "jiri_one.W002"
    settings.DEBUG = True
    assert turnstile_enabled()


def test_rate_limit_has_fixed_expiry_and_separates_clients(monkeypatch):
    now = [1_000_000_000.0]
    monkeypatch.setattr("django.core.cache.backends.locmem.time.time", lambda: now[0])
    cache.clear()
    try:
        assert [comment_rate_limited("192.0.2.1") for _ in range(12)] == [False] * 12
        now[0] += 3599
        assert comment_rate_limited("192.0.2.1")
        assert not comment_rate_limited("192.0.2.2")
        now[0] += 2
        assert not comment_rate_limited("192.0.2.1")
    finally:
        cache.clear()


def test_concurrent_attempts_cannot_overrun_rate_limit():
    from concurrent.futures import ThreadPoolExecutor

    cache.clear()
    try:
        with ThreadPoolExecutor(max_workers=16) as pool:
            results = list(
                pool.map(lambda _: comment_rate_limited("192.0.2.1"), range(48))
            )
        assert results.count(False) == 12
        assert results.count(True) == 36
    finally:
        cache.clear()


def test_raw_forwarded_headers_cannot_choose_rate_limit_identity():
    request = RequestFactory().get(
        "/", REMOTE_ADDR="192.0.2.1", HTTP_X_FORWARDED_FOR="fake"
    )
    assert get_client_ip(request) == "192.0.2.1"
