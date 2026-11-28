"""The panel's stylesheets, checked for what is easy to break without noticing."""

import re
import unittest
from pathlib import Path

STYLESHEETS = sorted((Path(__file__).resolve().parent.parent / "dendrite" / "web" / "css").glob("*.css"))


def animations(css: str) -> list[str]:
    """Every animation a stylesheet starts, one string per animation."""
    found = []
    for declaration in re.findall(r"\banimation:\s*([^;}]+)", css):
        # Commas separate animations, but also the arguments of a function.
        found += [part.strip() for part in re.split(r",(?![^(]*\))", declaration)]
    return found


class Animations(unittest.TestCase):
    def test_finds_the_stylesheets(self):
        self.assertTrue(STYLESHEETS)
        self.assertTrue(any("infinite" in a for sheet in STYLESHEETS
                            for a in animations(sheet.read_text())))

    def test_splits_a_list_of_animations(self):
        self.assertEqual(
            animations("a { animation: fade 4s steps(8, end) infinite, hue 24s steps(6) infinite; }"),
            ["fade 4s steps(8, end) infinite", "hue 24s steps(6) infinite"])

    def test_nothing_animates_smoothly_without_end(self):
        # An endless smooth animation is redrawn at the screen's refresh
        # rate for as long as the page is open. On a 180 Hz screen the
        # lighting preview cost a quarter to half of a processor core that
        # way. Endless animations move in steps instead.
        for sheet in STYLESHEETS:
            for animation in animations(sheet.read_text()):
                if "infinite" in animation:
                    with self.subTest(sheet=sheet.name, animation=animation):
                        self.assertRegex(animation, r"\bsteps\(\d+")

    def test_the_lighting_preview_rests_in_the_background(self):
        widgets = next(sheet for sheet in STYLESHEETS if sheet.name == "widgets.css").read_text()
        self.assertRegex(
            widgets, r":root\[data-resting\] \.stage \.ring \{\s*animation-play-state: paused;")


if __name__ == "__main__":
    unittest.main()
