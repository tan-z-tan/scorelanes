import unittest
from fractions import Fraction
from xml.etree import ElementTree as ET

from scorelanes import FormatError, measure_positions, read_lanes, read_xml, write_lanes, write_xml
from scorelanes_image import read_target, write_target


KEYS = """scorelanes 0.15
time=4/4
P1 "P1" key=2 clefs=G2,F4
P2 "P2" key=0 clefs=G2
P1 m1: key@1/2=-2
P1 s1 v1 m1: F#4=1/2 Bb4=1/2
P1 s2 v1 m1: D3=1/1
P2 s1 v1 m1: D4=1/1
m2: time=2/4
P1 m2: key=0
P1 s1 v1 m2: B4=1/2
P1 s2 v1 m2: D3=1/2
P2 m2: key=3
P2 s1 v1 m2: C#4=1/2
"""

BEAM = """scorelanes 0.15
time=3/8
P1 "P1" key=0 clefs=G2
P1 s1 v1 m1: C4=1/8{beam=b} r=1/8{beam=c} D4=1/8{beam=e}
"""


class KeyChangesAndBeamedRests(unittest.TestCase):
    def round_trip(self, text):
        score = read_lanes(text)
        root = write_xml(score)
        self.assertEqual(write_lanes(read_xml(ET.tostring(root))), text)
        label = write_target(score)
        self.assertTrue(label.startswith("scorelanes-image 12\n"))
        self.assertEqual(read_target(label), score)
        return score, root

    def test_key_changes_follow_position_and_part(self):
        _, root = self.round_trip(KEYS)
        first, second = root.findall("part")
        changes = [
            (onset, int(node.findtext("key/fifths")))
            for node, onset, _, _ in measure_positions(first[0], 1)
            if node.find("key") is not None
        ]
        self.assertEqual(changes, [(0, 2), (Fraction(1, 2), -2)])
        self.assertEqual([node.tag for node in first[1].find("attributes")], ["key", "time"])
        self.assertEqual(second.findtext("measure[2]/attributes/key/fifths"), "3")

    def test_key_changes_during_a_gap_and_after_a_sustained_note(self):
        self.round_trip(KEYS.replace("F#4=1/2 Bb4=1/2", "F#4=1/4 @3/4 Bb4=1/4"))
        self.round_trip(KEYS.replace("F#4=1/2 Bb4=1/2", "F#4=1/1"))

    def test_key_change_rejects_bad_positions_and_redundancy(self):
        for bad in (KEYS.replace("0.15", "0.14"), KEYS.replace("key@1/2=-2", "key=-2"),
                    KEYS.replace("key@1/2=-2", "key@1/1=-2"), KEYS.replace("key@1/2=-2", "key@1/2=2"),
                    KEYS.replace("key@1/2=-2", "key@1/2=8"),
                    KEYS.replace("P1 m2: key=0", "P1 m2: key=0\nP1 m2: key=1")):
            with self.subTest(bad=bad), self.assertRaises(FormatError):
                read_lanes(bad)

    def test_explicit_and_omitted_rest_beams_survive(self):
        score, root = self.round_trip(BEAM)
        note = root.find("part/measure/note[2]")
        self.assertEqual(note.findtext("beam"), "continue")
        self.assertIsNotNone(note.find("rest"))
        note.remove(note.find("beam"))
        self.assertEqual(read_xml(ET.tostring(root)), score)
        self.assertEqual(read_lanes(BEAM.replace("r=1/8{beam=c}", "r=1/8")), score)

    def test_rest_can_bridge_multiple_levels(self):
        text = BEAM.replace("3/8", "3/16").replace("1/8", "1/16")
        text = text.replace("beam=b", "beam=bb").replace("beam=e", "beam=ee").replace("beam=c", "beam=cc")
        self.round_trip(text)
        self.assertEqual(write_lanes(read_lanes(text.replace("r=1/16{beam=cc}", "r=1/16"))), text)

    def test_invalid_beam_endpoints_and_old_header(self):
        for bad in (BEAM.replace("0.15", "0.14"), BEAM.replace("{beam=e}", ""),
                    BEAM.replace("r=1/8{beam=c}", "r=1/8{beam=cc}")):
            with self.subTest(bad=bad), self.assertRaises(FormatError):
                read_lanes(bad)
