# moveTVShows

Moves finished TV downloads into per-show directories. Needs only Python 3.9+ (standard library).

```
./move_tv_shows.py --tv-dir /path/to/TV --completed-dir /path/to/completed [--dry-run] [-v]
```

Every entry in the completed directory whose name contains an `SxxEyy` marker goes to
`<tv-dir>/<Show Name>/`, where the show name is everything before the marker with dots turned
into spaces (`The.Show.2024.S01E02.mkv` → `The Show 2024/`).

- Files are moved as-is, replacing any existing file of the same name.
- Directories have their files moved (flattened) into the show directory, then are deleted.
  Files matching the exclusions (subtitles, `.nfo`, samples, etc.) are discarded. Override
  them with repeated `--exclude GLOB`; see `--help` for the defaults.
- Entries without an `SxxEyy` marker are left alone.

Progress is written to stdout and errors to stderr. Exits 1 if any download failed to move
(the rest are still moved) and 2 if a directory argument is invalid.

Runs hourly from cron on the home server (see the `homelabs` repo).

## Tests

```
python3 -m unittest
```
