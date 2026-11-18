import unittest
from pathlib import Path

from scorelanes import FormatError, read_lanes, write_lanes
from scorelanes_image import read_target, write_target


class ImageTargetTests(unittest.TestCase):
    def test_invisible_context_has_one_target(self):
        path = Path(__file__).resolve().parents[1] / "examples/tenor-and-clarinet.scorelanes"
        full = read_lanes(path.read_text())
        text = write_target(full)
        self.assertIn("P1 s1 v1 m1: C5=1/4 D5=1/4", text)
        self.assertIn("P2 s1 v1 m1: D4=1/4 E4=1/4", text)
        self.assertNotIn("transpose=", text)
        restored = read_target(text, transpositions={"P2": "-1,-2"},
                               part_names={"P1": "Tenor", "P2": "Clarinet in Bb"})
        self.assertEqual(restored, full)
        for interval in ("0,0", "_,-2,-1", "1,2"):
            self.assertEqual(write_target(read_target(text, transpositions={"P2": interval})), text)

    def test_staff_specific_octaves_chords_ties_rests_and_limits(self):
        full = read_lanes('scorelanes 0.3\ntime=4/4\nP1 "P1" key=0 clefs=G2-1,F4+1\n'
                          'P1 s1 v1 m1: (~Db9 F#9~)=1/4 r=1/4\nP1 s2 v1 m1: C0=1/4\n')
        text = write_target(full)
        self.assertIn("(~Db10 F#10~)=1/4 r=1/4", text)
        self.assertIn("C-1=1/4", text)
        self.assertEqual(read_target(text), full)

    def test_reject_exchange_text_transposition_and_noncanonical_spelling(self):
        full = read_lanes('scorelanes 0.1\ntime=4/4\nP1 "P1" key=0 clefs=G2\nP1 s1 v1 m1: C4=1/4\n')
        text = write_target(full)
        for bad in (write_lanes(full), text.replace("clefs=G2", "clefs=G2 transpose=-1,-2"),
                    text.replace("1/4", "2/8"), text + "\n"):
            with self.subTest(target=bad), self.assertRaises(FormatError):
                read_target(bad)
        with self.assertRaises(FormatError):
            read_lanes(text)
