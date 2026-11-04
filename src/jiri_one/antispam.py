from logging import getLogger

import httpx
from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.utils.crypto import salted_hmac

logger = getLogger("jiri_one")
TURNSTILE_ACTION = "comment"
SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TEST_SITE_KEYS = {
    "1x00000000000000000000AA",
    "2x00000000000000000000AB",
    "1x00000000000000000000BB",
    "2x00000000000000000000BB",
    "3x00000000000000000000FF",
}
TEST_SECRET_KEYS = {
    "1x0000000000000000000000000000000AA",
    "2x0000000000000000000000000000000AA",
    "3x0000000000000000000000000000000AA",
}


def uses_test_keys() -> bool:
    return (
        settings.TURNSTILE_SITE_KEY in TEST_SITE_KEYS
        or settings.TURNSTILE_SECRET_KEY in TEST_SECRET_KEYS
    )


def turnstile_enabled() -> bool:
    return bool(
        settings.TURNSTILE_SITE_KEY
        and settings.TURNSTILE_SECRET_KEY
        and settings.TURNSTILE_HOSTNAMES
        and (settings.DEBUG or not uses_test_keys())
    )


def get_client_ip(request) -> str:
    # Daphne receives the address normalized by the trusted reverse proxy.
    return request.META.get("REMOTE_ADDR", "unknown")


def comment_rate_limited(ip_address: str) -> bool:
    key = (
        "comment_rate_"
        + salted_hmac("comment-rate", ip_address, algorithm="sha256").hexdigest()
    )
    for _ in range(2):
        if cache.add(key, 1, 3600):
            return False
        try:
            return cache.incr(key) > 12
        except ValueError:
            # The window can expire between add and incr.
            continue
    return True


class TurnstileUnavailableError(ValidationError):
    def __init__(self):
        super().__init__(
            "Ověření proti spamu je dočasně nedostupné. "
            "Zkuste komentář odeslat za chvíli. Vyplněný text zůstal ve formuláři."
        )


async def verify_turnstile(token: str) -> None:
    if not token or len(token) > 2048:
        raise ValidationError(
            "Dokončete prosím ověření proti spamu a odešlete komentář znovu."
        )

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(
                SITEVERIFY_URL,
                data={"secret": settings.TURNSTILE_SECRET_KEY, "response": token},
            )
            response.raise_for_status()
            result = response.json()
    except (httpx.HTTPError, ValueError):
        logger.warning("Turnstile verification service unavailable.")
        raise TurnstileUnavailableError() from None

    if not isinstance(result, dict) or not isinstance(result.get("success"), bool):
        logger.warning("Turnstile verification returned an unexpected response.")
        raise TurnstileUnavailableError()

    if not result["success"]:
        codes = result.get("error-codes", [])
        if not isinstance(codes, list) or any(
            code in codes
            for code in (
                "internal-error",
                "missing-input-secret",
                "invalid-input-secret",
                "bad-request",
            )
        ):
            logger.warning("Turnstile verification service or configuration error.")
            raise TurnstileUnavailableError()
        if "timeout-or-duplicate" in codes:
            raise ValidationError(
                "Ověření proti spamu vypršelo nebo již bylo použito. "
                "Dokončete nové ověření a odešlete komentář znovu."
            )
        raise ValidationError("Ověření proti spamu se nezdařilo. Zkuste nové ověření.")

    if (
        result.get("hostname") not in settings.TURNSTILE_HOSTNAMES
        or result.get("action") != TURNSTILE_ACTION
    ):
        logger.warning("Turnstile verification hostname or action mismatch.")
        raise ValidationError(
            "Ověření proti spamu neplatí pro tento formulář. Zkuste nové ověření."
        )
