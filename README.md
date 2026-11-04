# easyblog_django

The Django application behind [jiri.one](https://jiri.one), with PostgreSQL,
posts, tags, comments, search and a GraphQL API. Posts are managed in Django admin
using Trix or a raw HTML field.

[![Django Tests (PyTest)](https://github.com/jiri-one/easyblog_django/actions/workflows/tests.yml/badge.svg)](https://github.com/jiri-one/easyblog_django/actions/workflows/tests.yml)

## Local development

Use Python 3.13 or newer and run commands from the repository root. Leave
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

Set the database credentials in the same shell. To run PostgreSQL with Podman
Compose, keep port 5432 available:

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

## Deployment

After successful tests on `main`, GitHub Actions builds the ARM64 image from
[`deploy/Containerfile`](deploy/Containerfile) and publishes it to
`ghcr.io/jiri-one/easyblog_django:latest`. The M1S runs it with rootless Podman and
Quadlet, updated nightly by `podman auto-update`.

The container runs migrations and `collectstatic` before starting Daphne.
PostgreSQL, mounted secrets, media/static volumes and proxy configuration are
maintained in the `m1s-hosting` repository. To build the production image locally:

```sh
podman build -f deploy/Containerfile -t localhost/easyblog:dev .
```

[#arch-everywhere](https://github.com/topics/arch-everywhere) [#iusearchbtw](https://github.com/topics/iusearchbtw)
