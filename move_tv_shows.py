#!/usr/bin/env python3
"""Move finished TV downloads into per-show directories.

Every entry in the completed-downloads directory whose name contains an
SxxEyy marker is moved under <tv-dir>/<Show Name>/:

  * files are moved as-is;
  * directories have their non-excluded files moved (flattened) into the
    show directory, and the rest of the directory is deleted.

Entries without an SxxEyy marker are left alone. Uses only the Python
standard library. Exits non-zero if any entry fails to move.
"""

from __future__ import annotations

import argparse
import fnmatch
import logging
import re
import shutil
import sys
from pathlib import Path

DEFAULT_EXCLUSIONS = [
    "*.ass", "*.css", "*.divx", "*.DS_Store", "*.html", "*.jpg", "*.js",
    "*.nfo", "*.sfv", "*.srr", "*.srt", "*.txt", "*sample.*",
    "._*", "*~",  # macOS resource forks and editor backups
]

# Everything before the SxxEyy marker is the show name, e.g. "Show.Name.2024.S01E02.720p.mkv"
SHOW_PATTERN = re.compile(r"^(.*?)S\d{1,2}E\d{1,2}", re.IGNORECASE)

# Release-site tags in front of the show name, e.g. "www.UIndex.org    -    NCIS S01E01"
# or "[eztv.re] Show.S01E01"; repeated, since some releases stack them.
SITE_PREFIX = re.compile(
    r"^\s*(?:\[[^\]]*\]|\(?www[.\s]+[\w-]+[.\s]+[a-z]{2,4}\b\)?|[\w-]+\.(?:com|org|net)\s*-)\s*[-_.:\s]*",
    re.IGNORECASE,
)

log = logging.getLogger("move_tv_shows")


def show_name_for(name: str) -> str | None:
    while (stripped := SITE_PREFIX.sub("", name, count=1)) != name:
        name = stripped
    match = SHOW_PATTERN.match(name)
    if not match:
        return None
    show = match.group(1).replace(".", " ")
    show = re.sub(r"[\s\-_]+$", "", show)  # drop trailing separators, e.g. "Show - S01E01"
    show = re.sub(r"\s+", " ", show).strip()
    return show or None


def folder_key(name: str) -> str:
    """Show names compared ignoring case and separators: "Spongebob_Squarepants" == "SpongeBob SquarePants"."""
    return re.sub(r"[\W_]+", "", name).lower()


def show_dir_for(tv_dir: Path, show: str, existing: dict[str, str]) -> Path:
    """Reuse an existing show folder spelled differently, so a show isn't split across two folders."""
    return tv_dir / existing.setdefault(folder_key(show), show)


def is_excluded(path: Path, exclusions: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(path.name, pattern) for pattern in exclusions)


def move_file(src: Path, show_dir: Path, dry_run: bool) -> None:
    target = show_dir / src.name
    log.info("  %s -> %s", src, target)
    if dry_run:
        return
    show_dir.mkdir(parents=True, exist_ok=True)
    if target.is_file():
        target.unlink()  # replace an earlier copy of the same episode
    shutil.move(str(src), str(target))  # works across filesystems


def move_directory(src: Path, show_dir: Path, exclusions: list[str], dry_run: bool) -> None:
    for path in sorted(src.rglob("*")):
        if path.is_file() and not path.is_symlink() and not is_excluded(path, exclusions):
            move_file(path, show_dir, dry_run)
    log.info("  deleting %s", src)
    if not dry_run:
        shutil.rmtree(src)


def run(tv_dir: Path, completed_dir: Path, exclusions: list[str], dry_run: bool) -> int:
    for name, directory in (("--tv-dir", tv_dir), ("--completed-dir", completed_dir)):
        if not directory.is_dir():
            log.error("%s is not an existing directory: %s", name, directory)
            return 2

    existing: dict[str, str] = {}
    for d in sorted(p.name for p in tv_dir.iterdir() if p.is_dir()):
        existing.setdefault(folder_key(d), d)

    moved, skipped, failures = 0, 0, []
    for entry in sorted(completed_dir.iterdir()):
        show = show_name_for(entry.name)
        if show is None:
            log.debug("Skipping (no SxxEyy marker): %s", entry.name)
            skipped += 1
            continue

        show_dir = show_dir_for(tv_dir, show, existing)
        log.info("%s%s -> %s", "[dry run] " if dry_run else "", entry.name, show_dir)
        try:
            if entry.is_dir():
                move_directory(entry, show_dir, exclusions, dry_run)
            elif entry.is_file():
                move_file(entry, show_dir, dry_run)
            moved += 1
        except OSError as e:
            log.error("Failed to move %s: %s", entry.name, e)
            failures.append(entry.name)

    log.info("%s %d download(s), skipped %d without an SxxEyy marker, %d failed (%s)",
             "Would move" if dry_run else "Moved", moved, skipped, len(failures), completed_dir)
    if failures:
        log.error("Failed to move %d download(s): %s", len(failures), ", ".join(failures))
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--tv-dir", type=Path, required=True,
                        help="root directory containing one directory per show")
    parser.add_argument("--completed-dir", type=Path, required=True,
                        help="directory where finished downloads land")
    parser.add_argument("--exclude", action="append", metavar="GLOB",
                        help="filename pattern to discard from download directories "
                             f"(repeatable; replaces the defaults: {' '.join(DEFAULT_EXCLUSIONS)})")
    parser.add_argument("-n", "--dry-run", action="store_true",
                        help="show what would be moved without changing anything")
    parser.add_argument("-v", "--verbose", action="store_true", help="also log skipped entries")
    args = parser.parse_args(argv)

    # Progress goes to stdout and problems to stderr, so cron can discard the former and mail the latter
    stdout = logging.StreamHandler(sys.stdout)
    stdout.addFilter(lambda record: record.levelno < logging.WARNING)
    stderr = logging.StreamHandler(sys.stderr)
    stderr.setLevel(logging.WARNING)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(levelname)s %(message)s", handlers=[stdout, stderr], force=True)

    # Accept old Gradle/Ant-style patterns such as "**/*.nfo" as well as "*.nfo"
    exclusions = [p.strip().removeprefix("**/") for p in (args.exclude or DEFAULT_EXCLUSIONS) if p.strip()]
    return run(args.tv_dir, args.completed_dir, exclusions, args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
