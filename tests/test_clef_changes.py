import unittest
from xml.etree import ElementTree as ET

from scorelanes import FormatError, read_lanes, read_xml, write_lanes, write_xml
from scorelanes_image import read_target, write_target


EXAMPLE = """scorelanes 0.6
time=4/4
P1 "P1" key=0 clefs=G2-1,F4
P1 s1 v1 m1: C4=1/1
P1 s2 v1 m1: C3=1/1
P1 s1 m2: clef=C4
P1 s1 v1 m2: C4=1/1
P1 s2 v1 m2: C3=1/1
P1 s1 v1 m3: D4=1/1
P1 s2 v1 m3: D3=1/1
"""


class ClefChangeTests(unittest.TestCase):
    def test_effective_clef_per_staff_and_measure(self):
        score = read_lanes(EXAMPLE)
        self.assertEqual(write_lanes(read_xml(ET.tostring(write_xml(score)))), EXAMPLE)
        text = write_target(score)
        self.assertIn("s1 v1 m1: C5", text)
        self.assertIn("s1 v1 m2: C4", text)
        self.assertIn("s2 v1 m2: C3", text)
        self.assertIn("s1 v1 m3: D4", text)
        self.assertEqual(read_target(text), score)

    def test_reject_unsupported_scope(self):
        for src in (EXAMPLE.replace("0.6", "0.5"), EXAMPLE.replace("m2: clef", "m1: clef"),
                    EXAMPLE.replace("s1 m2: clef", "s3 m2: clef"), EXAMPLE.replace("clef=C4","clef=G2-1")):
            with self.assertRaises(FormatError):
                read_lanes(src)
        xml = write_xml(read_lanes(EXAMPLE))
        bar = xml.findall("part/measure")[1]
        attr = bar.find("attributes")
        bar.remove(attr)
        bar.append(attr)
        with self.assertRaises(FormatError):
            read_xml(ET.tostring(xml))
