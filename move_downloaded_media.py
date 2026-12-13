#!/usr/bin/env python3
"""Sort finished downloads into the media archive.

Each entry in the completed-downloads directory is put in one category, checked in order:

  tv     name has an SxxEyy marker. Moved under <tv-dir>/<Show Name>/: files as-is,
         directories flattened (excluded files discarded) and then deleted.
  ufc    name starts with "UFC" and it contains a video. Moved to <ufc-dir>/, with a
         symlink left behind.
  movie  name has a release year, no season/series markers, isn't a course, and it
         holds a single main video (samples and extras aside). Moved to
         <movies-dir>/, with a symlink left behind.

Release-site tags in front of a name ("www.UIndex.org - ", "[eztv.re] ") are ignored
when categorizing and dropped from the destination name. Movies and UFC events leave
a symlink in the completed directory, so Transmission keeps seeding from the new
location. Symlinks (already sorted) and anything else are left alone. Uses only the
Python standard library. Exits non-zero if any entry fails to move.
"""

from __future__ import annotations

import argparse
import fnmatch
import logging
import os
import re
import shutil
import sys
from pathlib import Path

DEFAULT_EXCLUSIONS = [
    "*.ass", "*.css", "*.divx", "*.DS_Store", "*.html", "*.jpg", "*.js",
    "*.nfo", "*.sfv", "*.srr", "*.srt", "*.txt", "*sample.*",
    "._*", "*~",  # macOS resource forks and editor backups
]

VIDEO_EXTENSIONS = (".avi", ".m4v", ".mkv", ".mov", ".mp4", ".mpeg", ".mpg", ".ts", ".wmv")

# Everything before the SxxEyy marker is the show name, e.g. "Show.Name.2024.S01E02.720p.mkv"
SHOW_PATTERN = re.compile(r"^(.*?)S\d{1,2}E\d{1,2}", re.IGNORECASE)

# Release-site tags in front of the name, e.g. "www.UIndex.org    -    NCIS S01E01",
# "[eztv.re] Show.S01E01", "[ Torrent911.cc ] Show" or "Torrenting.com - Show";
# repeated, since some releases stack them.
SITE_PREFIX = re.compile(
    r"^\s*(?:\[[^\]]*\]|\(?www[.\s]+[\w-]+[.\s]+[a-z]{2,4}\b\)?"
    r"|[\w-]+\.(?:com|org|net|cc|co|to|me|re|io|tv|ws|se|ru|lt|mx|bz|gg|nz)\s*-)\s*[-_.:\s]*",
    re.IGNORECASE,
)

UFC_PATTERN = re.compile(r"^UFC(?![a-z])", re.IGNORECASE)

# Season packs and complete series in several languages: "S01", "Season 3", "Saison",
# "Temporada", "1ª", "COMPLETE", "INTEGRALE"
SERIES_PATTERN = re.compile(
    r"(?<![a-z0-9])(?:S\d{1,2}|Seasons?|Saisons?|Temporadas?|Complete|INTEGRALE?)(?![a-z0-9])|\d+ª",
    re.IGNORECASE,
)

# Courses and other things that carry a year but aren't movies
NOT_MOVIE_PATTERN = re.compile(
    r"(?<![a-z])(?:UFC|Udemy|Coursera|LinkedIn|Pluralsight|GetFreeCourses|MasterClass|Cert Prep|Practice Exams?)(?![a-z])",
    re.IGNORECASE,
)

YEAR_PATTERN = re.compile(r"(?<!\d)(?:19[2-9]\d|20[0-3]\d)(?!\d)")

# Videos that don't count when deciding whether an entry is a single movie
EXTRA_VIDEO_PATTERN = re.compile(r"sample|trailer|featurette|(?:^|/)extras?/", re.IGNORECASE)

log = logging.getLogger("move_downloaded_media")


def strip_site_prefix(name: str) -> str:
    while (stripped := SITE_PREFIX.sub("", name, count=1)) != name:
        name = stripped
    return name


def show_name_for(name: str) -> str | None:
    match = SHOW_PATTERN.match(strip_site_prefix(name))
    if not match:
        return None
    show = match.group(1).replace(".", " ")
    show = re.sub(r"[\s\-_]+$", "", show)  # drop trailing separators, e.g. "Show - S01E01"
    show = re.sub(r"\s+", " ", show).strip()
    return show or None


def videos_in(entry: Path) -> list[tuple[str, int]]:
    """(relative path, size) of every video in a file or directory, ignoring samples and extras."""
    if entry.is_file():
        files = [(entry.name, entry)]
    else:
        files = [(p.relative_to(entry).as_posix(), p) for p in entry.rglob("*") if p.is_file()]
    return [(rel, p.stat().st_size) for rel, p in files
            if rel.lower().endswith(VIDEO_EXTENSIONS) and not EXTRA_VIDEO_PATTERN.search(rel)]


def is_ufc(name: str, videos: list[tuple[str, int]]) -> bool:
    return bool(UFC_PATTERN.match(strip_site_prefix(name))) and bool(videos)


def is_movie(name: str, videos: list[tuple[str, int]]) -> bool:
    name = strip_site_prefix(name)
    if SERIES_PATTERN.search(name) or NOT_MOVIE_PATTERN.search(name) or not YEAR_PATTERN.search(name):
        return False
    if not videos or len(videos) > 3:
        return False
    sizes = [size for _, size in videos]
    return max(sizes) >= 0.7 * sum(sizes)  # one main video; a pack of similar files is a series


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


def move_and_link(src: Path, dest_dir: Path, dry_run: bool) -> None:
    """Move a whole download into dest_dir, without its site prefix, and leave an absolute symlink in its place."""
    target = (dest_dir / (strip_site_prefix(src.name).strip() or src.name)).absolute()
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"destination exists: {target}")
    log.info("  %s -> %s (symlinked back)", src, target)
    if dry_run:
        return
    shutil.move(str(src), str(target))
    os.symlink(target, src)


def run(completed_dir: Path, tv_dir: Path, movies_dir: Path, ufc_dir: Path,
        exclusions: list[str], dry_run: bool) -> int:
    for name, directory in (("--completed-dir", completed_dir), ("--tv-dir", tv_dir),
                            ("--movies-dir", movies_dir), ("--ufc-dir", ufc_dir)):
        if not directory.is_dir():
            log.error("%s is not an existing directory: %s", name, directory)
            return 2

    existing: dict[str, str] = {}
    for d in sorted(p.name for p in tv_dir.iterdir() if p.is_dir()):
        existing.setdefault(folder_key(d), d)

    moved = {"TV": 0, "UFC": 0, "Movie": 0}
    skipped, failures = 0, []
    prefix = "[dry run] " if dry_run else ""
    for entry in sorted(completed_dir.iterdir()):
        if entry.is_symlink():
            log.debug("Skipping (already sorted): %s", entry.name)
            skipped += 1
            continue
        try:
            show = show_name_for(entry.name)
            if show is not None:
                show_dir = show_dir_for(tv_dir, show, existing)
                log.info("%sTV: %s -> %s", prefix, entry.name, show_dir)
                if entry.is_dir():
                    move_directory(entry, show_dir, exclusions, dry_run)
                else:
                    move_file(entry, show_dir, dry_run)
                moved["TV"] += 1
                continue

            videos = videos_in(entry)
            if is_ufc(entry.name, videos):
                category, dest_dir = "UFC", ufc_dir
            elif is_movie(entry.name, videos):
                category, dest_dir = "Movie", movies_dir
            else:
                log.debug("Skipping (not TV, UFC or a movie): %s", entry.name)
                skipped += 1
                continue
            log.info("%s%s: %s -> %s", prefix, category, entry.name, dest_dir)
            move_and_link(entry, dest_dir, dry_run)
            moved[category] += 1
        except OSError as e:
            log.error("Failed to move %s: %s", entry.name, e)
            failures.append(entry.name)

    log.info("%s %d TV, %d UFC and %d movie download(s); skipped %d, %d failed (%s)",
             "Would move" if dry_run else "Moved", moved["TV"], moved["UFC"], moved["Movie"],
             skipped, len(failures), completed_dir)
    if failures:
        log.error("Failed to move %d download(s): %s", len(failures), ", ".join(failures))
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--completed-dir", type=Path, required=True,
                        help="directory where finished downloads land")
    parser.add_argument("--tv-dir", type=Path, required=True,
                        help="root directory containing one directory per show")
    parser.add_argument("--movies-dir", type=Path, required=True,
                        help="directory new movies are moved into")
    parser.add_argument("--ufc-dir", type=Path, required=True,
                        help="directory UFC events are moved into")
    parser.add_argument("--exclude", action="append", metavar="GLOB",
                        help="filename pattern to discard from TV download directories "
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
    return run(args.completed_dir, args.tv_dir, args.movies_dir, args.ufc_dir, exclusions, args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
