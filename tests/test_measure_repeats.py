import unittest
from xml.etree import ElementTree as ET

from scorelanes import FormatError, read_lanes, read_xml, write_lanes, write_xml
from scorelanes_image import read_target, write_target


PIANO = """scorelanes 0.13
time=4/4
P1 "P1" key=0 clefs=G2,F4
P1 s1 v1 m1: E5=1/1
P1 s2 v1 m1: C3=1/2 G3=1/2
P1 s2 v2 m1: E3=1/1
P1 s2 m2: %
P1 s1 v1 m2: G5=1/1
P1 s2 m3: %
P1 s1 v1 m3: G5=1/1
P1 s1 v1 m4: G5=1/1
P1 s2 v1 m4: C3=1/2 G3=1/2
P1 s2 v2 m4: E3=1/1
"""
HEADER = 'scorelanes 0.13\ntime=4/4\nP1 "P1" key=0 clefs=G2\n'


class MeasureRepeats(unittest.TestCase):
    def test_piano_staff_voices_run_and_literal_repetition(self):
        score = read_lanes(PIANO)
        root = write_xml(score)
        bars = root.findall('part/measure')
        self.assertEqual([[n.get("type") for n in m.iter("measure-repeat")] for m in bars],
                         [[], ["start"], [], ["stop"]])
        self.assertEqual([n.get("number") for n in root.iter("measure-style")], ["2", "2"])
        self.assertEqual([m.findall("note")[0].findtext("pitch/step") for m in bars], list("EGGG"))
        for m in bars:
            self.assertEqual([n.findtext("voice") for n in m.findall("note") if n.findtext("staff") == "2"],
                             ["1", "1", "2"])
        self.assertEqual(write_lanes(read_xml(ET.tostring(root))), PIANO)
        target = write_target(score)
        self.assertTrue(target.startswith("scorelanes-image 10\n"))
        self.assertEqual(read_target(target), score)
        self.assertEqual(write_lanes(score), PIANO)

    def test_excerpt_start_and_context_ending_in_a_repeat(self):
        crop = read_lanes(HEADER + "P1 s1 m1: %\n")
        self.assertEqual(read_target(write_target(crop)), crop)
        with self.assertRaisesRegex(FormatError, "context"):
            write_xml(crop)
        prev = read_lanes(HEADER + "P1 s1 v1 m1: D4=1/1\nP1 s1 m2: %\n")
        xml = write_xml(crop, previous_score=prev)
        self.assertEqual(xml.findtext("part/measure/note/pitch/step"), "D")
        self.assertEqual(read_xml(ET.tostring(xml)), crop)

    def test_part_wide_repeat_and_implicit_end(self):
        score = read_lanes(PIANO.split("P1 s2 m2:")[0] + "P1 s1 m2: %\nP1 s2 m2: %\n")
        root = write_xml(score)
        attrs = root.findall("part/measure")[1].find("attributes")
        attrs.remove(attrs.findall("measure-style")[1])
        del attrs.find("measure-style").attrib["number"]
        self.assertEqual(read_xml(ET.tostring(root)), score)

    def test_malformed_or_conflicting_inputs(self):
        for text in (PIANO.replace("0.13", "0.12"), PIANO + "P1 s2 m2: %\n",
                     PIANO + "P1 s2 v2 m2: R\n", PIANO.replace("s2 m2: %", "s3 m2: %"),
                     PIANO + "P1 m2: length=1/2\n"):
            with self.subTest(text=text), self.assertRaises(FormatError):
                read_lanes(text)
        for key, value in (("slashes", "2"), ("text", "2"), ("type", "stop"), ("pitch", "A")):
            root = write_xml(read_lanes(PIANO))
            sign = root.find(".//measure-repeat")
            if key == "text":
                sign.text = value
            elif key == "pitch":
                root.findall("part/measure")[1].findall("note")[1].find("pitch/step").text = value
            else:
                sign.set(key, value)
            with self.subTest(key=key), self.assertRaises(FormatError):
                read_xml(ET.tostring(root))
