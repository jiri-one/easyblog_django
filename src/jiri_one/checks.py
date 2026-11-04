from django.conf import settings
from django.core.checks import Tags, Warning, register

from jiri_one.antispam import turnstile_enabled, uses_test_keys


@register(Tags.security)
def check_turnstile_configuration(app_configs, **kwargs):
    if not settings.DEBUG and uses_test_keys():
        return [
            Warning(
                "Turnstile test keys cannot protect production comments; the legacy question remains active.",
                id="jiri_one.W002",
            )
        ]
    if (
        settings.TURNSTILE_SITE_KEY
        or settings.TURNSTILE_SECRET_KEY
        or settings.TURNSTILE_SECRET_KEY_FILE
    ) and not turnstile_enabled():
        return [
            Warning(
                "Turnstile configuration is incomplete; the legacy question remains active.",
                hint="Set TURNSTILE_SITE_KEY, TURNSTILE_SECRET_KEY (or a readable *_FILE) and TURNSTILE_HOSTNAMES.",
                id="jiri_one.W001",
            )
        ]
    return []


@register(Tags.security, deploy=True)
def check_turnstile_deployment(app_configs, **kwargs):
    if not turnstile_enabled():
        return [
            Warning(
                "Turnstile is inactive; comments use the legacy question, honeypot and rate limit.",
                id="jiri_one.W003",
            )
        ]
    return []
