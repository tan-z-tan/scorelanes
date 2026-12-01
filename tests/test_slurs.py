import unittest
from xml.etree import ElementTree as ET

from scorelanes import FormatError, read_lanes, read_xml, write_lanes, write_xml
from scorelanes_image import read_target, write_target


SCORE = """scorelanes 0.5
time=4/4
P1 "P1" key=0 clefs=G2
P1 s1 v1 m1: (A4~ C5)=1/4 (~A4 D5)=1/4 r=1/4 B4=1/4
P1 s1 v1 m2: A4=1/4 C5=1/4 B4=1/2
P1 s1 v1 slur=1.1-2.1 above
P1 s1 v1 slur=1.2-1.4 below
P1 s1 v1 slur=2.1-2.3 below
"""


class SlurTests(unittest.TestCase):
    def test_nested_cross_bar_shared_note_and_chord_tie(self):
        score = read_lanes(SCORE)
        xml = write_xml(score)
        self.assertEqual(len(xml.findall(".//slur")), 6)
        self.assertEqual(len(xml.findall(".//tied")), 2)
        for mark in xml.iter("slur"):
            mark.set("number", str(16 - int(mark.get("number"))))
        self.assertEqual(write_lanes(read_xml(ET.tostring(xml))), SCORE)
        target = write_target(score)
        self.assertTrue(target.startswith("scorelanes-image 2\n"))
        self.assertEqual(read_target(target), score)
        with self.assertRaises(FormatError):
            read_target(target.replace("image 2", "image 1"))

    def test_exchange_can_leave_side_for_engraver(self):
        score = read_lanes(SCORE.replace(" above", ""))
        self.assertEqual(read_xml(ET.tostring(write_xml(score))), score)
        with self.assertRaisesRegex(FormatError, "engraved side"):
            write_target(score)

    def test_reject_open_rest_backwards_and_old_version(self):
        for bad in (SCORE.replace("1.1-2.1", "1.1-1.3"), SCORE.replace("1.1-2.1", "2.1-1.1"),
                    SCORE.replace("0.5", "0.4")):
            with self.assertRaises(FormatError):
                read_lanes(bad)
        root = write_xml(read_lanes(SCORE))
        notation = root.find(".//note/notations")
        notation.remove(notation.find("slur"))
        with self.assertRaises(FormatError):
            read_xml(ET.tostring(root))

    def test_reject_cross_voice_and_chord_tail(self):
        for move in ("voice", "chord"):
            root = write_xml(read_lanes(SCORE))
            marks = root.findall(".//note/notations/slur")
            for note in root.iter("note"):
                notation = note.find("notations")
                if notation is not None:
                    for m in list(notation.findall("slur")):
                        notation.remove(m)
            notes = root.findall(".//note")
            notes[0].find("notations").append(marks[0])
            target = notes[1] if move == "chord" else notes[-1]
            if move == "voice":
                target.find("voice").text = "2"
            dest = ET.SubElement(target, "notations") if target.find("notations") is None else target.find("notations")
            ET.SubElement(dest, "slur", type="stop", number=marks[0].get("number"))
            with self.assertRaises(FormatError):
                read_xml(ET.tostring(root))
