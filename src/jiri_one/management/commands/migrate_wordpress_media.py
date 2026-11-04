import hashlib
import os
import stat
from contextlib import suppress
from pathlib import Path
from urllib.parse import unquote, urlsplit

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from jiri_one.media_urls import (
    canonical_media_url,
    rewrite_media_html,
    without_wordpress,
)
from jiri_one.models import Post


def digest(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise CommandError(f"Not a regular file: {path}")
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def safe_target(root, relative):
    target = root
    for part in Path(relative).parts:
        target /= part
        if target.is_symlink():
            raise CommandError(f"Symlink: {target}")
        if target != root / relative and target.exists() and not target.is_dir():
            raise CommandError(f"Not a directory: {target}")
    return target


def plan_files(root):
    def walk_error(error):
        raise error

    moves, directories, destinations = [], [], {}
    for directory, dirs, files in os.walk(root, followlinks=False, onerror=walk_error):
        folder = Path(directory)
        for name in dirs + files:
            source = folder / name
            relative = source.relative_to(root).as_posix()
            if "wp-content" not in relative.split("/"):
                continue
            if source.is_symlink():
                raise CommandError(f"Symlink: {source}")
            if source.is_dir():
                directories.append(source)
                continue
            target_name = without_wordpress(relative)
            if not target_name:
                raise CommandError(
                    f"Expected a wp-content directory, found a file: {source}"
                )
            target = safe_target(root, target_name)
            checksum = digest(source)
            if target.exists() and digest(target) != checksum:
                raise CommandError(
                    f"Different files would collide: {source} -> {target}"
                )
            if target_name in destinations and destinations[target_name] != checksum:
                raise CommandError(f"Different sources would collide at: {target}")
            destinations[target_name] = checksum
            moves.append((source, target, checksum))
    for name in destinations:
        if any(parent.as_posix() in destinations for parent in Path(name).parents):
            raise CommandError(f"File/directory collision: {name}")
    return sorted(moves), sorted(
        directories, key=lambda path: len(path.parts), reverse=True
    )


class Command(BaseCommand):
    help = "Audit wp-content media migration to /files/; writes require --stage or --apply."

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument(
            "--stage",
            action="store_true",
            help="Create target hard links; keep posts and sources.",
        )
        mode.add_argument(
            "--apply",
            action="store_true",
            help="Stage files, update URLs, then remove old names.",
        )
        parser.add_argument(
            "--allow-missing",
            action="store_true",
            help="Acknowledge reported missing files; URLs still change.",
        )
        parser.add_argument(
            "--exclude-post",
            type=int,
            action="append",
            default=[],
            help="Keep this post unchanged (repeatable).",
        )

    def handle(self, *args, **options):
        if settings.MEDIA_URL != "/files/":
            raise CommandError("Set MEDIA_URL=/files/ before migrating.")
        root = Path(settings.MEDIA_ROOT).resolve()
        if not root.is_dir():
            raise CommandError(f"MEDIA_ROOT is not a directory: {root}")
        try:
            self.migrate(root, options)
        except OSError as error:
            raise CommandError(
                f"Migration interrupted; keep the backup and rerun the audit: {error}"
            ) from error

    def migrate(self, root, options):
        moves, directories = plan_files(root)
        planned = {target for _, target, _ in moves}
        missing = set()

        def rewrite(url):
            updated = canonical_media_url(url)
            if updated != url:
                relative = unquote(urlsplit(updated).path)[len("/files/") :]
                target = safe_target(root, relative)
                if target not in planned and not target.exists():
                    missing.add(url)
            return updated

        for source, target, _ in moves:
            action = "reuse" if target.exists() else "link"
            self.stdout.write(
                f"FILE {source.relative_to(root)} -> {target.relative_to(root)} ({action})"
            )

        with transaction.atomic():
            posts = Post.objects.order_by("pk")
            if options["apply"]:
                posts = posts.select_for_update()
            updates = []
            for post in posts:
                if post.pk in options["exclude_post"]:
                    self.stdout.write(f"EXCLUDED post {post.pk}: {post.title_cze}")
                    continue
                fields = {}
                for field in ("content_cze", "content_eng"):
                    original = getattr(post, field)
                    updated = rewrite_media_html(original, rewrite)
                    if updated != original:
                        fields[field] = updated
                        self.stdout.write(f"POST {post.pk} {field}: {post.title_cze}")
                    if updated and "wp-content" in updated:
                        self.stdout.write(
                            f"REMAINS post {post.pk} {field}: inspect unchanged references/text."
                        )
                if fields:
                    updates.append((post.pk, fields))
            for url in sorted(missing):
                self.stdout.write(f"MISSING {url}")
            self.stdout.write(
                f"{len(moves)} files, {len(updates)} posts, {len(missing)} missing URLs."
            )
            if not (options["stage"] or options["apply"]):
                self.stdout.write("Audit only; nothing changed.")
                return
            if missing and not options["allow_missing"]:
                raise CommandError(
                    "Missing files: restore them or explicitly acknowledge with --allow-missing."
                )

            # Keep every old name until both targets and the database are ready.
            for source, target, checksum in moves:
                safe_target(root, target.relative_to(root))
                if digest(source) != checksum:
                    raise CommandError(f"Source changed during migration: {source}")
                target.parent.mkdir(parents=True, exist_ok=True)
                with suppress(FileExistsError):
                    os.link(source, target, follow_symlinks=False)
                if digest(target) != checksum:
                    raise CommandError(f"Target changed during migration: {target}")
            if options["stage"]:
                self.stdout.write("Targets staged; posts and source names unchanged.")
                return
            for pk, fields in updates:
                # Model/field saves would sanitize HTML, generate previews and change timestamps.
                Post.objects.filter(pk=pk).update(**fields)

        for source, target, checksum in moves:
            safe_target(root, target.relative_to(root))
            if digest(source) != checksum or digest(target) != checksum:
                raise CommandError(f"File changed; source kept: {source}")
            source.unlink()
        for directory in directories:
            directory.rmdir()
        self.stdout.write(
            self.style.SUCCESS("Migration complete; old directories removed.")
        )
