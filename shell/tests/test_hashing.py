import unittest

from zoomies_shell import hashing


class Hashing(unittest.TestCase):
    def test_a_new_hash_matches_only_its_secret(self):
        stored = hashing.new("1234")
        self.assertTrue(stored.startswith("$y$"))
        self.assertTrue(hashing.matches("1234", stored))
        self.assertFalse(hashing.matches("1235", stored))
        self.assertFalse(hashing.matches("", stored))

    def test_each_hash_has_its_own_salt(self):
        self.assertNotEqual(hashing.new("1234"), hashing.new("1234"))

    def test_locked_hashes_match_nothing(self):
        for stored in ("", "!", "*", "!" + hashing.new("1234")):
            self.assertFalse(hashing.usable(stored))
            self.assertFalse(hashing.matches("1234", stored))
