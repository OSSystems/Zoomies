import unittest

from zoomies_shell import volume, volume_keys


def event(code, value, kind=volume_keys.EV_KEY):
    return volume_keys.EVENT.pack(0, 0, kind, code, value)


def answer(level, mute="no"):
    return (
        f"Volume: front-left: 26214 /  {level}% / -23.88 dB,   front-right: 26214 /  {level}% / -23.88 dB\n"
        f"        balance 0.00\nMute: {mute}\n"
    )


class Volume(unittest.TestCase):
    def test_pactls_answer_becomes_bars(self):
        for given, shown in ((answer(40), 4), (answer(40, "yes"), 0), (answer(0), 0), (answer(130), 10)):
            self.assertEqual(volume.bars(volume.parse(given)), shown)

    def test_very_quiet_is_not_silent(self):
        self.assertEqual(volume.bars((2, False)), 1)

    def test_no_sound_has_no_level(self):
        for given in (None, "", "Volume: loud\n", "Mute: no\n"):
            self.assertIsNone(volume.bars(volume.parse(given)))

    def test_louder_also_unmutes_and_stops_at_full(self):
        louder = volume.change_commands((95, True), 2)
        self.assertEqual(louder[0][-1], "100%")
        self.assertEqual(louder[1][-2:], [volume.SINK, "0"])

    def test_quieter_stops_at_zero_and_stays_muted(self):
        self.assertEqual([c[-1] for c in volume.change_commands((5, True), -1)], ["0%"])


class VolumeKeys(unittest.TestCase):
    def test_held_keys_repeat_and_releases_do_not_count(self):
        up = volume_keys.KEY_VOLUMEUP
        self.assertEqual(volume_keys.presses(event(up, 1) + event(up, 2) + event(up, 0)), (2, False))

    def test_louder_and_quieter_cancel_out(self):
        data = event(volume_keys.KEY_VOLUMEUP, 1) + event(volume_keys.KEY_VOLUMEDOWN, 1)
        self.assertEqual(volume_keys.presses(data), (0, False))

    def test_holding_mute_mutes_once(self):
        mute = volume_keys.KEY_MUTE
        self.assertEqual(volume_keys.presses(event(mute, 1) + event(mute, 2)), (0, True))

    def test_masks_are_whole_longs(self):
        # The kernel refuses any other size.
        for count in (volume_keys.EV_CNT, volume_keys.KEY_CNT):
            self.assertEqual(len(volume_keys.bits((1,), count)) % 8, 0)
        self.assertEqual(volume_keys.bits((1, 9), 32)[:2], bytes([2, 2]))

    def test_other_events_are_ignored(self):
        self.assertEqual(volume_keys.presses(event(30, 1) + event(volume_keys.KEY_VOLUMEUP, 1, kind=4)), (0, False))


if __name__ == "__main__":
    unittest.main()
