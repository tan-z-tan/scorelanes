import unittest
from fractions import Fraction
from xml.etree import ElementTree as ET

from scorelanes import FormatError, read_lanes, read_xml, write_lanes, write_xml
from scorelanes_image import read_target, write_target

EXAMPLE = """scorelanes 0.12
time=4/4
P1 "P1" key=0 clefs=G2
P2 "P2" key=0 clefs=F4
P1 s1 v1 m1: R
P2 s1 v1 m1: R
m2: time=3/4
P1 s1 m2: clef=F4
P1 s1 v1 m2: R
P2 s1 v1 m2: R
m3: time=6/8
P1 m3: length=1/4
P1 s1 v1 m3: R
P2 m3: length=1/4
P2 s1 v1 m3: R
m4: time=4/4
P1 s1 v1 m4: R
P2 s1 v1 m4: R
"""


class MeterChanges(unittest.TestCase):
    def test_canonical_exchange_xml_and_image(self):
        s = read_lanes(EXAMPLE)
        root = write_xml(s)
        self.assertEqual(write_lanes(read_xml(ET.tostring(root))), EXAMPLE)
        label = write_target(s)
        self.assertTrue(label.startswith("scorelanes-image 9\n"))
        self.assertEqual(read_target(label), s)
        for p in s.parts.values():
            self.assertEqual([v[0].duration for v in p.lanes.values()],
                             [1, Fraction(3,4), Fraction(1,4), 1])
        self.assertEqual(s.meter_at(3), "6/8")
        self.assertEqual(len(root.findall("part/measure/attributes/time")), 8)

    def test_mismatched_parts_or_musically_ambiguous_inputs(self):
        for text in (EXAMPLE.replace("0.12", "0.11"), EXAMPLE.replace("m2: time=3/4", "m2: time=4/4"),
                     EXAMPLE.replace("m3: time=6/8", "m2: time=6/8"),
                     EXAMPLE.replace("length=1/4", "length=7/8")):
            with self.assertRaises(FormatError):
                read_lanes(text)
        for edit in ("midbar", "missing"):
            root = write_xml(read_lanes(EXAMPLE))
            m = root.findall("part")[1].findall("measure")[1]
            a = m.find("attributes")
            m.remove(a)
            if edit == "midbar":
                m.append(a)
            with self.assertRaises(FormatError):
                read_xml(ET.tostring(root))
