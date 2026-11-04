# easyblog_django
New main site for my blog with Django (Python) like a backend, PostgreSQL like a database and some pure JavaScript like a frontend. You can see results on [https://jiri.one](https://jiri.one).

Tests status (PyTest, PyRight, Ruff): [![Django Tests (PyTest)](https://github.com/jiri-one/easyblog_django/actions/workflows/tests.yml/badge.svg)](https://github.com/jiri-one/easyblog_django/actions/workflows/tests.yml)

Main features of blog:
- extensively tested (PyTest and PyTest Django)
- for code are used linters and checkers (PyRight and Ruff)
- automatic deploy: after every merge to main that passes the tests, GitHub Actions builds an arm64 container image (`ghcr.io/jiri-one/easyblog_django`), and the server (rootless Podman with Quadlet) picks it up overnight with `podman auto-update`

## How to run it
I use this blog in Podman containers, so you can run it with Podman or Docker too:
You can run whole blog with one command:
`podman-compose --podman-run-args='--replace' -f compose.yaml up -d`
Or you can run only database itself:
`podman-compose --podman-run-args='--replace' -f compose.yaml up db -d`

- copy the sql data to container
  
`podman cp easyblog_django_25-06-22.sql easyblog_django_db_1:/init.sql`

- inport sql data to PostgreSQL
  
`podman exec -it easyblog_django_db_1 psql -U jiri -d easyblog_django -f /init.sql`

[#arch-everywhere](https://github.com/topics/arch-everywhere) [#iusearchbtw](https://github.com/topics/iusearchbtw)

## Moving WordPress media to `/files/`

`python src/manage.py migrate_wordpress_media` audits files and both post languages without
writing. It removes `wp-content` directory components from media paths, including preview
paths, and changes local HTML URLs (attributes, srcset, CSS URLs and Trix attachments).
Other sites, article text and unrelated markup are preserved. Remaining occurrences are
reported for inspection. Set `MEDIA_URL=/files/` and point `MEDIA_ROOT` at the existing volume.

Before migration, back up the database and media volume and suspend article edits/uploads
until verification is complete. Review the audit, especially `MISSING` and `REMAINS` lines.
Identical collisions reuse the target after SHA-256 verification; different files,
file/directory conflicts and symlinks stop the command before writes. No originals are
resized or re-encoded. A missing file must be restored or acknowledged with `--allow-missing`
(its URL changes, but it remains missing). `--exclude-post ID` is repeatable and leaves that
post untouched; use the same exclusions in every phase.

On the M1S, deploy the new application first, then run these commands inside the existing
`blog` container using `podman exec blog /venv/bin/python manage.py`:

1. `migrate_wordpress_media` — review the plan against the actual database and volume.
2. `migrate_wordpress_media --stage` — create target hard links, retaining all old names
   and post content. The source and destination must be on the same filesystem.
3. In the hosting repository's `caddy/Caddyfile`, change the `(blog)` snippet's `@media`
   matcher to the following, validate the configuration and reload Caddy:

   ```caddyfile
   @media {
       path /files/* /soubory/*
       not path_regexp ^/(files|soubory)/(.*/)?wp-content(/|$)
   }
   ```

   The existing fallback proxy now sends legacy paths to Django's permanent redirect;
   ordinary media still goes to `web-files`. Bare `/wp-content/` paths also reach Django.
   Test old `/files/wp-content/`, `/soubory/wp-content/` and `/wp-content/` URLs, including
   queries and escaped filenames: each should redirect to `/files/` and return the same bytes.
   This proxy change is necessary: Django cannot redirect a request handled by `web-files`.
4. `migrate_wordpress_media --apply` — verify targets, update only the post content columns
   in a transaction, then unlink old names and remove empty directories. Slugs, timestamps,
   authors, tags and picture processing are unaffected.
5. Repeat the audit, verify post rendering and byte checksums, confirm there is no physical
   `wp-content` directory, then resume edits/uploads. Keep redirects for external links.

The command is repeatable. An interrupted stage leaves old names available; a database
failure also retains them. After the database commits, any cleanup failure leaves the new
files usable, and another run finishes cleanup. Keep writes paused while recovering.
To roll back, restore the backed-up database and media together before reverting the proxy
configuration/application. `--stage` alone needs no rollback for old URLs or posts.
