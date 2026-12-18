# easyblog_django

The Django application behind [jiri.one](https://jiri.one), with PostgreSQL,
posts, tags, comments, search and a GraphQL API. Posts are managed in Django admin
using Trix or a raw HTML field.

[![Django Tests (PyTest)](https://github.com/jiri-one/easyblog_django/actions/workflows/tests.yml/badge.svg)](https://github.com/jiri-one/easyblog_django/actions/workflows/tests.yml)

## Local development

Use Python 3.13 or 3.14 and run commands from the repository root. Leave
`SYSTEM_ENV` unset to use local settings.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
```

For a new checkout, generate `secret_key.txt` once. This command overwrites an
existing key:

```sh
python src/utils/new_secret_key.py
```

Set the database credentials in the same shell. To run PostgreSQL 18 with Podman
Compose, keep local port 5432 available. To keep data from a different PostgreSQL
major version, export it before changing the service image and restore it into
the PostgreSQL 18 database.

```sh
export DB_NAME=easyblog_django
export DB_USER=easyblog
export DB_PASS='choose-a-local-password'
podman-compose -f compose.yaml up -d db
```

Once PostgreSQL accepts connections at `127.0.0.1:5432`:

```sh
python src/manage.py migrate
python src/manage.py createsuperuser
python src/manage.py runserver 127.0.0.1:8000
```

Open <http://127.0.0.1:8000/> or `/admin/`. Create an Author and a Tag in admin
before adding the first post. Uploads default to `files/` in the repository root;
`MEDIA_ROOT` can override that location.

## Checks

With the virtualenv active and the local database configured above:

```sh
python src/manage.py check
pytest -v
ruff check src
pyright
```

The database role must be allowed to create the test database. CI runs pytest,
Ruff and Pyright with Python 3.13 and PostgreSQL 18.

## RSS

Subscribe at `/rss/`, also linked above the post list. The RSS 2.0 feed uses
Django's built-in syndication framework and includes the latest 20 posts with
short excerpts and links to the full articles.

## Comment protection

Comments use CSRF protection, server-side field limits, a hidden spam trap and a
limit of 12 attempts per IP per hour. The signed GraphQL mutation retains its API
key, HMAC signature and five-minute timestamp window, and shares the comment rate
limit. The current cache is per process; use a shared Django cache before running
multiple application processes. The reverse proxy must overwrite forwarded IP
headers with the trusted client address, as configured in `m1s-hosting`.

For stronger bot protection, create a free Cloudflare Turnstile **Managed** widget
restricted to `jiri.one` (and `www.jiri.one` if used), then configure the application:

```sh
export TURNSTILE_SITE_KEY='your-widget-site-key'
export TURNSTILE_SECRET_KEY_FILE='/run/secrets/easyblog-turnstile'
export TURNSTILE_HOSTNAMES='jiri.one,www.jiri.one'
```

Mount the secret file so the application user can read it. `TURNSTILE_SECRET_KEY`
is an alternative to the file. Keep real keys outside Git, logs and image builds.
Configure production secrets and environment in `m1s-hosting`, then restart the
blog container. Run `manage.py check --deploy` to check activation. Both keys and
a nonempty hostname list are required; incomplete configuration keeps the legacy
question (“enter five”) active and emits a Django check warning. Public test keys
are refused when `DEBUG=False` and must never be used for production protection.

With Turnstile active, the question disappears. Verification runs in the background
and displays a widget only when interaction is needed. Every submission is checked
server-side for success, allowed hostname and action `comment`. Tokens expire in
five minutes and are single-use; expired widgets refresh automatically. Verification
errors keep the draft in the form, and service failures reject submission temporarily
instead of accepting unverified comments. JavaScript and access to
`challenges.cloudflare.com` are required.

When active, GraphQL `createComment` also requires the optional schema argument
`turnstileToken`, obtained from the same widget with action `comment`. API clients
must support this before production activation; API credentials alone do not bypass
the bot check. Existing API clients remain compatible while Turnstile is inactive.

See Cloudflare's [server validation](https://developers.cloudflare.com/turnstile/get-started/server-side-validation/),
[widget configuration](https://developers.cloudflare.com/turnstile/get-started/client-side-rendering/widget-configurations/)
and [local test keys](https://developers.cloudflare.com/turnstile/troubleshooting/testing/).

## Deployment

After successful tests on `main`, GitHub Actions builds the ARM64 image from
[`deploy/Containerfile`](deploy/Containerfile) and publishes it to
`ghcr.io/jiri-one/easyblog_django:latest`. The M1S runs it with rootless Podman and
Quadlet, updated nightly by `podman auto-update`.

The container runs migrations and `collectstatic` before starting Uvicorn.
PostgreSQL, mounted secrets, media/static volumes and proxy configuration are
maintained in the `m1s-hosting` repository. To build the production image locally:

```sh
podman build -f deploy/Containerfile -t localhost/easyblog:dev .
```

[#arch-everywhere](https://github.com/topics/arch-everywhere) [#iusearchbtw](https://github.com/topics/iusearchbtw)
