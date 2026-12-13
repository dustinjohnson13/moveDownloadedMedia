"""Tests for move_downloaded_media.py. Run with: python3 -m unittest"""

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path

import move_downloaded_media
from move_downloaded_media import is_movie, is_ufc, show_name_for, strip_site_prefix


class ShowNameTest(unittest.TestCase):
    def test_dots_become_spaces(self):
        self.assertEqual(show_name_for("The.Show.2024.S01E02.1080p.mkv"), "The Show 2024")

    def test_case_insensitive_marker(self):
        self.assertEqual(show_name_for("the.show.s1e2.mkv"), "the show")

    def test_trailing_separators_removed(self):
        self.assertEqual(show_name_for("Show - S10E03.mkv"), "Show")
        self.assertEqual(show_name_for("Show_S01E01.mkv"), "Show")

    def test_underscores_inside_name_kept(self):
        self.assertEqual(show_name_for("show_name_s1e1"), "show_name")

    def test_site_prefixes_removed(self):
        self.assertEqual(show_name_for("www.UIndex.org    -    NCIS S23E05 1080p.mkv"), "NCIS")
        self.assertEqual(show_name_for("www.UIndex.org - Chicago.Fire.S14E01.mkv"), "Chicago Fire")
        self.assertEqual(show_name_for("[eztv.re] Show.Name.S01E01.mkv"), "Show Name")
        self.assertEqual(show_name_for("[TGx] [eztv.re] Show S01E01.mkv"), "Show")
        self.assertEqual(show_name_for("Torrenting.com - Show S01E02.mkv"), "Show")
        self.assertEqual(show_name_for("www UIndex org    -    Castle Rock S01E01.mkv"), "Castle Rock")
        self.assertEqual(show_name_for("(www.Site.org) Show S01E01.mkv"), "Show")

    def test_words_that_look_like_domains_kept(self):
        self.assertEqual(show_name_for("Welcome.to.Plathville.S01E01.mkv"), "Welcome to Plathville")
        self.assertEqual(show_name_for("9-1-1.Nashville.S01E01.mkv"), "9-1-1 Nashville")

    def test_no_marker_or_no_name(self):
        self.assertIsNone(show_name_for("movie.2024.mkv"))
        self.assertIsNone(show_name_for("S01E01.mkv"))


class DirsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tv = self.root / "tv"
        self.done = self.root / "done"
        self.movies = self.root / "movies"
        self.ufc = self.root / "ufc"
        for d in (self.tv, self.done, self.movies, self.ufc):
            d.mkdir()

    def touch(self, rel, content="x"):
        path = self.done / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def run_script(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = move_downloaded_media.main([
                "--tv-dir", str(self.tv), "--completed-dir", str(self.done),
                "--movies-dir", str(self.movies), "--ufc-dir", str(self.ufc), *extra])
        return code, out.getvalue(), err.getvalue()

    def tv_files(self):
        return sorted(str(p.relative_to(self.tv)) for p in self.tv.rglob("*") if p.is_file())


class MoveTest(DirsTest):
    def test_moves_single_file(self):
        self.touch("Other.Show - s02e10.mkv")
        code, _, err = self.run_script()
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(self.tv_files(), ["Other Show/Other.Show - s02e10.mkv"])
        self.assertEqual(list(self.done.iterdir()), [])

    def test_flattens_directory_and_discards_exclusions(self):
        self.touch("The.Show.S01E02/ep.mkv")
        self.touch("The.Show.S01E02/Sub/ep.srt")
        self.touch("The.Show.S01E02/Sub/ep-sample.mkv")
        self.touch("The.Show.S01E02/info.nfo")
        self.touch("The.Show.S01E02/._ep.mkv")
        code, _, _ = self.run_script()
        self.assertEqual(code, 0)
        self.assertEqual(self.tv_files(), ["The Show/ep.mkv"])
        self.assertFalse((self.done / "The.Show.S01E02").exists())

    def test_custom_exclusions_replace_defaults(self):
        self.touch("Show.S01E01/ep.mkv")
        self.touch("Show.S01E01/ep.srt")
        self.run_script("--exclude", "**/*.mkv")
        self.assertEqual(self.tv_files(), ["Show/ep.srt"])

    def test_leaves_entries_without_marker(self):
        self.touch("random.iso")
        code, out, _ = self.run_script()
        self.assertEqual(code, 0)
        self.assertTrue((self.done / "random.iso").exists())
        self.assertIn("Moved 0 TV, 0 UFC and 0 movie download(s); skipped 1", out)

    def test_reuses_existing_folder_spelled_differently(self):
        (self.tv / "Spongebob_Squarepants").mkdir()
        (self.tv / "Star_Trek:_The_Next_Generation").mkdir()
        self.touch("SpongeBob.SquarePants.S13E01.mkv")
        self.touch("www.UIndex.org - Star Trek The Next Generation S01E01.mkv")
        self.touch("New.Show.S01E01.mkv")
        self.touch("new show S01E02.mkv")
        self.run_script()
        self.assertEqual(self.tv_files(), [
            "New Show/New.Show.S01E01.mkv",
            "New Show/new show S01E02.mkv",
            "Spongebob_Squarepants/SpongeBob.SquarePants.S13E01.mkv",
            "Star_Trek:_The_Next_Generation/www.UIndex.org - Star Trek The Next Generation S01E01.mkv",
        ])

    def test_replaces_existing_file(self):
        (self.tv / "Show").mkdir()
        (self.tv / "Show" / "Show.S01E01.mkv").write_text("old")
        self.touch("Show.S01E01.mkv", "new")
        self.run_script()
        self.assertEqual((self.tv / "Show" / "Show.S01E01.mkv").read_text(), "new")

    def test_dry_run_changes_nothing(self):
        self.touch("Show.S01E01.mkv")
        self.touch("Show.S01E02/ep.mkv")
        code, out, _ = self.run_script("--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(self.tv_files(), [])
        self.assertTrue((self.done / "Show.S01E01.mkv").exists())
        self.assertTrue((self.done / "Show.S01E02" / "ep.mkv").exists())
        self.assertIn("Would move 2 TV, 0 UFC and 0 movie download(s)", out)

    def test_failure_continues_and_exits_1(self):
        self.touch("A.S01E01.mkv")
        self.touch("B.S01E01.mkv")
        (self.tv / "A").write_text("a file where the show directory should be")
        code, _, err = self.run_script()
        self.assertEqual(code, 1)
        self.assertIn("Failed to move A.S01E01.mkv", err)
        self.assertEqual(self.tv_files(), ["A", "B/B.S01E01.mkv"])

    def test_missing_directory_exits_2(self):
        self.tv.rmdir()
        code, _, err = self.run_script()
        self.assertEqual(code, 2)
        self.assertIn("--tv-dir is not an existing directory", err)


GB = 1024 ** 3


class CategoryTest(unittest.TestCase):
    MOVIES = [
        "A.Vigilante.2018.1080p.BluRay.1400MB.DD5.1.x264-GalaxyRG[TGx]",
        "Evil Dead Rise (2023) [1080p] [WEBRip] [5.1] [YTS.MX]",
        "Hell or High Water 2016 1080p BluRay x264 DTS-JYK",
        "Star Wars Episode IV A New Hope (1977) [1080p]",
        "Avatar - Versão Estendida (2009)",
        "The.Hunger.Games.Sunrise.on.the.Reaping.2026.camrip.1080p.mkv",
        "www.Torrenting.com   -    Labyrinth.1986.REMASTERED.1080p.BluRay.x265",
    ]
    NOT_MOVIES = [
        "Yellowstone.2018.S01.MULTi.1080p.WEB.H265-FW",
        "NCIS Los Angeles 2009 Season 12 Complete 720p AMZN WEBRip x264 [i_c]",
        "Suits (2011) Season 1-9 S01-S09 (1080p BluRay x265 HEVC 10bit AAC 5.1 ImE)",
        "Os Simpsons (2014) - 26ª Temporada",
        "Breaking.Bad.iNTEGRALE.FRENCH.BRRip.x264-DUFF",
        "The.Good.Place.2016.s01.s02.1080p.h264.Multi.Audio.YG",
        "Udemy - AWS Certified Data Engineer Associate 2025 - Hands On! (12.2024)",
        "GetFreeCourses.Co-Udemy-HashiCorp Certified Vault Operations Professional 2022",
        "UFC.301.Pantoja.Vs.Erceg.2024-05-04.1080p.HDTV.AAC.H264-Ali[TGx]",
        "Dragon Ball Z",
    ]

    def test_movie_names(self):
        for name in self.MOVIES:
            with self.subTest(name):
                self.assertTrue(is_movie(name, [("movie.mkv", 2 * GB)]))

    def test_not_movie_names(self):
        for name in self.NOT_MOVIES:
            with self.subTest(name):
                self.assertFalse(is_movie(name, [("movie.mkv", 2 * GB)]))

    def test_movie_needs_one_main_video(self):
        name = "Some Movie (2020) [1080p]"
        self.assertTrue(is_movie(name, [("m.mkv", 2 * GB), ("bonus.mkv", GB // 4)]))
        self.assertFalse(is_movie(name, []))  # an audiobook or ebook with a year
        self.assertFalse(is_movie(name, [("a.mkv", GB), ("b.mkv", GB)]))  # a pack
        self.assertFalse(is_movie(name, [(f"{i}.mp4", GB) for i in range(10)]))  # a course

    def test_ufc(self):
        video = [("event.mkv", GB)]
        self.assertTrue(is_ufc("UFC.330.Makhachev.vs.Machado.Garry.Main.Card.1080p.WEB-DL.H264-nVa.mkv", video))
        self.assertTrue(is_ufc("UFC 311", video))
        self.assertTrue(is_ufc("www.UIndex.org    -    ufc 318 holloway vs poirier 3 ppv 720p WEB H264-JFF", video))
        self.assertFalse(is_ufc("UFC 311", []))
        self.assertFalse(is_ufc("UFCrazy.2020.mkv", video))

    def test_site_prefixes_stripped(self):
        self.assertEqual(strip_site_prefix("www.Torrenting.com   -    Labyrinth.1986.mkv"), "Labyrinth.1986.mkv")
        self.assertEqual(strip_site_prefix("[ Torrent911.cc ] How I Met Your Mother"), "How I Met Your Mother")
        self.assertEqual(strip_site_prefix("[TGx] [eztv.re] Show"), "Show")
        self.assertEqual(strip_site_prefix("YTS.MX - Movie (2020)"), "Movie (2020)")
        self.assertEqual(strip_site_prefix("Movie (2020) [YTS.MX]"), "Movie (2020) [YTS.MX]")


class MoveAndLinkTest(DirsTest):
    def test_moves_movie_directory_and_links_back(self):
        self.touch("Some Movie (2020) [1080p]/Some.Movie.mkv", "x" * 1000)
        self.touch("Some Movie (2020) [1080p]/Some.Movie.srt")
        code, out, err = self.run_script()
        self.assertEqual((code, err), (0, ""))
        moved = self.movies / "Some Movie (2020) [1080p]"
        self.assertTrue((moved / "Some.Movie.srt").is_file())  # movies keep subtitles
        link = self.done / "Some Movie (2020) [1080p]"
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.readlink(link), str(moved.absolute()))
        self.assertIn("Moved 0 TV, 0 UFC and 1 movie download(s)", out)

    def test_moves_ufc_file_without_site_prefix(self):
        self.touch("www.UIndex.org    -    ufc 318 holloway vs poirier 3 ppv 720p.mkv")
        code, _, _ = self.run_script()
        self.assertEqual(code, 0)
        self.assertTrue((self.ufc / "ufc 318 holloway vs poirier 3 ppv 720p.mkv").is_file())
        self.assertTrue((self.done / "www.UIndex.org    -    ufc 318 holloway vs poirier 3 ppv 720p.mkv").is_symlink())

    def test_skips_symlinks(self):
        (self.movies / "Old Movie (1999)").mkdir()
        os.symlink(self.movies / "Old Movie (1999)", self.done / "Old Movie (1999)")
        code, out, _ = self.run_script()
        self.assertEqual(code, 0)
        self.assertIn("skipped 1", out)

    def test_never_overwrites_destination(self):
        (self.movies / "Some.Movie.2020.mkv").write_text("keep")
        self.touch("Some.Movie.2020.mkv", "new")
        code, _, err = self.run_script()
        self.assertEqual(code, 1)
        self.assertIn("destination exists", err)
        self.assertEqual((self.movies / "Some.Movie.2020.mkv").read_text(), "keep")
        self.assertFalse((self.done / "Some.Movie.2020.mkv").is_symlink())

    def test_leaves_series_packs_and_courses(self):
        self.touch("Show.2018.S01.1080p/e1.mkv")
        self.touch("Udemy - Course 2025/1.mp4")
        code, out, _ = self.run_script()
        self.assertEqual(code, 0)
        self.assertEqual(list(self.movies.iterdir()), [])
        self.assertIn("skipped 2", out)

    def test_dry_run_moves_nothing(self):
        self.touch("Some.Movie.2020.mkv")
        code, out, _ = self.run_script("--dry-run")
        self.assertEqual(code, 0)
        self.assertFalse((self.done / "Some.Movie.2020.mkv").is_symlink())
        self.assertIn("Would move 0 TV, 0 UFC and 1 movie download(s)", out)


if __name__ == "__main__":
    unittest.main()
