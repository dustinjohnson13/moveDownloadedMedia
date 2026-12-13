# moveDownloadedMedia

Sorts finished downloads into the media archive. Needs only Python 3.9+ (standard library).

```
./move_downloaded_media.py --completed-dir /path/to/completed --tv-dir /path/to/TV \
    --movies-dir /path/to/movies/new --ufc-dir /path/to/movies/ufc [--dry-run] [-v]
```

Each entry in the completed directory is put in the first category it matches:

| Category | Matches | Goes to |
|---|---|---|
| TV | an `SxxEyy` marker in the name | `<tv-dir>/<Show Name>/`, flattened |
| UFC | a name starting with `UFC`, containing a video | `<ufc-dir>/`, symlinked back |
| Movie | a release year, a single main video, and not a series or course | `<movies-dir>/`, symlinked back |

Anything else (season packs, courses, audiobooks, ebooks) is left alone, as are symlinks,
which are entries already sorted.

**TV.** The show name is everything before the marker with dots turned into spaces
(`The.Show.2024.S01E02.mkv` → `The Show 2024/`). An existing show folder spelled differently
(`Spongebob_Squarepants` for `SpongeBob SquarePants`) is reused. Files are moved as-is,
replacing any existing file of the same name. Directories have their files moved (flattened)
into the show directory, then are deleted. Files matching the exclusions (subtitles, `.nfo`,
samples, etc.) are discarded; override them with repeated `--exclude GLOB`.

**Movies and UFC.** The whole download is moved and an absolute symlink is left in the
completed directory, so the torrent client keeps seeding from the new location. A movie is a
name with a year (`(2010)`, `.2018.`) and no season markers (`S01`, `Season`, `Temporada`,
`Saison`, `1ª`, `COMPLETE`, `INTEGRALE`) or course names (`Udemy`, `LinkedIn`,
`GetFreeCourses`, ...), whose largest video is at least 70% of its video size (samples,
trailers and extras aside). A destination that already exists is never overwritten; the
entry is reported as a failure and left in place.

Release-site tags in front of a name (`www.UIndex.org - `, `[eztv.re]`, `[ Torrent911.cc ]`)
are ignored when categorizing and dropped from movie and UFC destination names.

Progress is written to stdout and errors to stderr. Exits 1 if any download failed to move
(the rest are still moved) and 2 if a directory argument is invalid.

Runs hourly from cron on the home server (see the `homelabs` repo).

## Tests

```
python3 -m unittest
```
