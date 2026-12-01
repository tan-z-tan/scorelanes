import unittest
from xml.etree import ElementTree as ET

from scorelanes import FormatError, read_lanes, read_xml, write_lanes, write_xml
from scorelanes_image import read_target, write_target


HEADER = 'scorelanes 0.14\ntime=3/4\nP1 "P1" key=0 clefs=G2\n'
PART = HEADER + "P1 s1 v1 m1: C4=3/4\nP1 m2: R4\nP1 s1 v1 m6: D4=3/4\n"


class MultipleRests(unittest.TestCase):
    def test_span_and_following_measure(self):
        score = read_lanes(PART)
        xml = write_xml(score)
        bars = xml.findall("part/measure")
        self.assertEqual([m.get("number") for m in bars], [str(m) for m in range(1, 7)])
        self.assertEqual([m.findtext(".//multiple-rest") for m in bars], [None, "4", None, None, None, None])
        self.assertEqual([m.findtext("note/duration") for m in bars[1:5]], ["3"] * 4)
        self.assertEqual(bars[5].findtext("note/pitch/step"), "D")
        self.assertEqual(write_lanes(read_xml(ET.tostring(xml))), PART)
        target = write_target(score)
        self.assertTrue(target.startswith("scorelanes-image 11\n"))
        self.assertEqual(read_target(target), score)

    def test_part_wide_and_staff_specific(self):
        header = HEADER.replace("G2\n", "G2,F4\n")
        score = read_lanes(header + "P1 m1: R2\n")
        xml = write_xml(score)
        self.assertIsNone(xml.find(".//measure-style").get("number"))
        self.assertEqual(len(xml.findall(".//rest")), 4)
        self.assertEqual(read_xml(ET.tostring(xml)), score)

        score = read_lanes(header + "P1 s2 m1: R2\nP1 s1 v1 m1: C4=3/4\nP1 s1 v1 m2: C4=3/4\n")
        xml = write_xml(score)
        self.assertEqual(xml.find(".//measure-style").get("number"), "2")
        self.assertEqual([n.findtext("staff") for n in xml.findall(".//note") if n.find("pitch") is not None], ["1", "1"])
        self.assertEqual(read_xml(ET.tostring(xml)), score)

    def test_malformed_span_cannot_hide_notes_or_overlap(self):
        for text in (PART.replace("R4", "R1"), PART + "P1 m4: R2\n",
                     PART + "P1 s1 v2 m4: R\n", PART + "P1 m4: length=1/2\n",
                     PART.replace("m6", "m7"), PART.replace("0.14", "0.13")):
            with self.subTest(text=text), self.assertRaises(FormatError):
                read_lanes(text)
        xml = write_xml(read_lanes(PART))
        view = xml.findall("part/measure")[2].find("note")
        view.remove(view.find("rest"))
        pitch = ET.SubElement(view, "pitch")
        ET.SubElement(pitch, "step").text = "C"
        ET.SubElement(pitch, "octave").text = "4"
        ET.SubElement(view, "type").text = "half"
        ET.SubElement(view, "dot")
        with self.assertRaisesRegex(FormatError, "covers music"):
            read_xml(ET.tostring(xml))

    def test_independent_rests_keep_original_profile(self):
        score = read_lanes(HEADER.replace("0.14", "0.1") + "P1 s1 v1 m1: R\nP1 s1 v1 m2: R\n")
        self.assertTrue(write_target(score).startswith("scorelanes-image 1\n"))
        self.assertIsNone(write_xml(score).find(".//multiple-rest"))
