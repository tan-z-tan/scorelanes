import unittest
from xml.etree import ElementTree as ET

from scorelanes import FormatError, read_lanes, read_xml, write_lanes, write_xml
from scorelanes_image import read_target, write_target

EXCERPT = """scorelanes 0.10
time=4/4
P1 "P1" key=0 clefs=G2
P1 s1 m1: head@0/1="diamond" v1.2 filled=no
P1 s1 m1: size@0/1="small" v1.2
P1 s1 m1: size@1/2="small" v1.1
P1 s1 v1 m1: (C5 E5)=1/2 r=1/2
P1 m1: bar=dashed
"""


class AppearanceTests(unittest.TestCase):
    def test_xml_location_and_round_trip(self):
        score = read_lanes(EXCERPT)
        root = write_xml(score)
        chord = root.find(".//note[chord]")
        self.assertEqual(chord.findtext("notehead"), "diamond")
        self.assertEqual(chord.find("notehead").get("filled"), "no")
        self.assertEqual(chord.find("type").get("size"), "cue")
        self.assertEqual(root.find(".//note[rest]/type").get("size"), "cue")
        self.assertIsNone(root.find(".//cue"))
        self.assertEqual(root.findtext(".//bar-style"), "dashed")
        self.assertEqual(write_lanes(read_xml(ET.tostring(root))), EXCERPT)
        target = write_target(score)
        self.assertTrue(target.startswith("scorelanes-image 7\n"))
        self.assertEqual(read_target(target), score)

    def test_version_and_anchor(self):
        for old, new in (
            ("0.10", "0.9"),
            ("filled=no", "filled=purple"),
            ("v1.2", "v2.1"),
            ("v1.2 filled=no", "v1.2 above filled=no"),
            ("small", "grace"),
        ):
            with self.assertRaises(FormatError):
                read_lanes(EXCERPT.replace(old, new))
        for style in ("dotted", "none", "heavy-light"):
            score = read_lanes(
                "\n".join(
                    line
                    for line in EXCERPT.replace("dashed", style).splitlines()
                    if "head@" not in line and "size@" not in line
                )
            )
            self.assertEqual(read_target(write_target(score)), score)
