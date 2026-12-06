import os
import tempfile
import unittest

from zoomies_shell import kid_pin


class KidPin(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.pins = os.path.join(self.dir.name, "kid-pins.json")
        self.addCleanup(setattr, kid_pin, "PINS", kid_pin.PINS)
        kid_pin.PINS = self.pins

    def test_digits_and_pictures_are_four_long(self):
        self.assertTrue(kid_pin.valid("digits", "0123"))
        self.assertTrue(kid_pin.valid("pictures", "9137"))
        # No picture sits at 0.
        self.assertFalse(kid_pin.valid("pictures", "9130"))
        for pin in ("123", "12345", "12a4", ""):
            self.assertFalse(kid_pin.valid("digits", pin))
        self.assertFalse(kid_pin.valid("words", "1234"))

    def test_a_saved_pin_opens_only_its_kid(self):
        kid_pin.save("ana", "pictures", "9137")
        self.assertTrue(kid_pin.matches("ana", "9137"))
        self.assertFalse(kid_pin.matches("ana", "9138"))
        self.assertFalse(kid_pin.matches("ben", "9137"))
        self.assertEqual(kid_pin.kinds(), {"ana": "pictures"})
        self.assertEqual(os.stat(self.pins).st_mode & 0o777, 0o600)
        with open(self.pins) as f:
            self.assertNotIn("9137", f.read())
        kid_pin.remove("ana")
        self.assertEqual(kid_pin.kinds(), {})

    def test_no_file_means_no_pins(self):
        self.assertEqual(kid_pin.load(), {})

    def test_a_broken_file_keeps_kids_out(self):
        for broken in ("{broken", "[]"):
            with open(self.pins, "w") as f:
                f.write(broken)
            with self.assertRaises(ValueError):
                kid_pin.load()

    def test_changes_nest_under_one_lock(self):
        # A kid's own change holds the lock while PAM checks the old PIN,
        # then saves under it; taking the lock again must not deadlock.
        with kid_pin.changing():
            kid_pin.save("ana", "digits", "1234")
        self.assertTrue(kid_pin.matches("ana", "1234"))
