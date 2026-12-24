import os
import pathlib
import tempfile
import unittest

from zoomies_shell import reset_home


def fill(home, *files):
    for name in files:
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


def left(home):
    return sorted(str(p.relative_to(home)) for p in home.rglob("*") if not p.is_dir())


class ResetHome(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = pathlib.Path(folder.name, "home")
        self.outside = pathlib.Path(folder.name, "outside")
        self.home.mkdir()

    def test_only_the_listed_paths_survive(self):
        fill(self.home, ".config/game/save", ".config/other/junk", "junk", "Downloads/junk")
        reset_home.reset(self.home, [".config/game"])
        self.assertEqual(left(self.home), [".config/game/save"])
        self.assertFalse((self.home / "Downloads").exists())

    def test_projects_survive_in_any_folder(self):
        fill(self.home, "a.sb3", "Downloads/b.sb3", "Downloads/junk", "deep/er/c.sb3", "empty/junk")
        reset_home.reset(self.home, ["*.sb3", ".config/game"])
        self.assertEqual(left(self.home), ["Downloads/b.sb3", "a.sb3", "deep/er/c.sb3"])
        self.assertFalse((self.home / "empty").exists())

    def test_symlinks_are_removed_and_never_followed(self):
        fill(self.outside, "junk", "a.sb3")
        os.symlink(self.outside, self.home / "folder")
        os.symlink(self.outside / "a.sb3", self.home / "link.sb3")
        reset_home.reset(self.home, ["*.sb3"])
        self.assertEqual(os.listdir(self.home), [])
        self.assertEqual(left(self.outside), ["a.sb3", "junk"])

    def test_entries_that_would_keep_too_much_are_refused(self):
        fill(self.home, "junk")
        for keep in ("*", "../other"):
            with self.assertRaises(SystemExit):
                reset_home.reset(self.home, [keep])


if __name__ == "__main__":
    unittest.main()
