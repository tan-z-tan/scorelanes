import unittest
from xml.etree import ElementTree as ET

from scorelanes import FormatError, read_lanes, read_xml, write_lanes, write_xml
from scorelanes_image import read_target, write_target


class Ornaments(unittest.TestCase):
    label = ('scorelanes 0.7\ntime=4/4\nP1 "P1" key=0 clefs=G2-1\n'
             'P1 s1 v1 m1: (C4 E4~)=1/4{o=trill-mark,above}{o=tremolo3@2,below} '
             'D4=1/4{o=inverted-turn,above} r=1/2\n')

    def test_chord_ownership_strokes_tie_and_image_octave(self):
        score = read_lanes(self.label)
        xml = write_xml(score)
        notes = xml.findall("part/measure/note")
        self.assertEqual(notes[0].find(".//trill-mark").get("placement"), "above")
        mark = notes[1].find(".//tremolo")
        self.assertEqual((mark.text, mark.get("type"), mark.get("placement")), ("3", "single", "below"))
        self.assertEqual(notes[1].find("tie").get("type"), "start")
        self.assertEqual(write_lanes(read_xml(ET.tostring(xml))), self.label)
        image = write_target(score)
        self.assertIn("scorelanes-image 4", image)
        self.assertIn("(C5 E5~)", image)
        self.assertEqual(read_target(image), score)

    def test_kind_placement_and_scope(self):
        for kind in ("turn", "inverted-turn", "mordent", "inverted-mordent", "trill-mark",
                     "tremolo1", "tremolo2", "tremolo3", "tremolo4"):
            score = read_lanes(self.label.replace("inverted-turn,above", kind))
            self.assertEqual(read_xml(ET.tostring(write_xml(score))), score)
            with self.assertRaises(FormatError):
                write_target(score)
        for bad in (self.label.replace("0.7", "0.6"), self.label.replace("@2", "@3"),
                    self.label.replace("tremolo3", "tremolo5"), self.label.replace("r=1/2", "r=1/2{o=turn}")):
            with self.assertRaises(FormatError):
                read_lanes(bad)
        xml = write_xml(read_lanes(self.label))
        xml.find(".//tremolo").set("type", "start")
        with self.assertRaises(FormatError):
            read_xml(ET.tostring(xml))
        xml = write_xml(read_lanes(self.label))
        xml.find(".//trill-mark").set("trill-step", "whole")
        with self.assertRaises(FormatError):
            read_xml(ET.tostring(xml))
