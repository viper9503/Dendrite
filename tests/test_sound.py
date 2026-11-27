"""PipeWire config generation."""

import os
import tempfile
import unittest

from dendrite import sound

FLAT = [0] * len(sound.EQ_BAND_HZ)


class Quoting(unittest.TestCase):
    """Names and paths must not be able to add config of their own."""

    def test_quotes_and_backslashes_are_escaped(self):
        conf = sound.eq_config('odd "name" \\ here', FLAT)
        self.assertIn('target.object = "odd \\"name\\" \\\\ here"', conf)

    def test_control_characters_are_refused(self):
        hostile = 'x"\n}\ncontext.exec = [ { path = "/usr/bin/touch" } ]'
        for build in (lambda: sound.eq_config(hostile, FLAT),
                      lambda: sound.surround_config(hostile, __file__),
                      lambda: sound._quote("tab\there")):
            with self.assertRaises(ValueError):
                build()

    def test_hostile_file_name_stays_inside_its_string(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'a" } context.exec = [ ] { x = "b.wav')
            open(path, "w").close()
            conf = sound.surround_config("sink", path)
        self.assertIn('filename = "' + folder.replace("\\", "\\\\") + '/a\\" } context.exec', conf)
        self.assertFalse(any(line.lstrip().startswith("context.exec")
                             for line in conf.splitlines()))


if __name__ == "__main__":
    unittest.main()
