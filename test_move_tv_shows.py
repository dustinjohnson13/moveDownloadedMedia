"""Tests for move_tv_shows.py. Run with: python3 -m unittest"""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import move_tv_shows
from move_tv_shows import show_name_for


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


class MoveTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tv = self.root / "tv"
        self.done = self.root / "done"
        self.tv.mkdir()
        self.done.mkdir()

    def touch(self, rel, content="x"):
        path = self.done / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def run_script(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = move_tv_shows.main(["--tv-dir", str(self.tv), "--completed-dir", str(self.done), *extra])
        return code, out.getvalue(), err.getvalue()

    def tv_files(self):
        return sorted(str(p.relative_to(self.tv)) for p in self.tv.rglob("*") if p.is_file())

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
        self.assertIn("Moved 0 download(s), skipped 1", out)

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
        self.assertIn("Would move 2 download(s)", out)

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


if __name__ == "__main__":
    unittest.main()
