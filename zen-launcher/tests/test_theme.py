import unittest

from zen.ui.theme import ACCENTS, avatar_palette, mix, shade


class ThemeTests(unittest.TestCase):
    def test_shade_and_mix(self):
        self.assertEqual(shade("#808080", 0.5), "#404040")
        self.assertEqual(shade("#000000", 2.0), "#ffffff")
        self.assertEqual(mix("#000000", "#ffffff", 0.5), "#7f7f7f")

    def test_avatar_is_stable_and_case_insensitive(self):
        self.assertEqual(avatar_palette("Steve"), avatar_palette("steve"))
        self.assertEqual(set(avatar_palette("x")), {"skin", "shirt", "pants", "hair"})

    def test_accents_are_valid_hex(self):
        for c in ACCENTS:
            self.assertRegex(c, r"^#[0-9a-f]{6}$")


if __name__ == "__main__":
    unittest.main()
