import unittest
from xml.etree import ElementTree as ET

from scorelanes import FormatError, read_lanes, read_xml, write_lanes, write_xml
from scorelanes_image import playback_context, read_target, write_target


EXCERPT = '''scorelanes 0.8
time=4/4
P1 "P1" key=0 clefs=G2-1
P1 m1: left=|: style=heavy-light ending=start/1,2
P1 m1: right=:| times=3 style=light-heavy ending=stop/1,2
P1 s1 m1: nav@0/1=segno above segno=mark2
P1 s1 m1: nav@1/2="D.S. al Coda" below dalsegno=mark2
P1 s1 v1 m1: @1/4 g:G4=1/16/{stem=up}{beam=bb} g:A4=1/16{stem=up}{beam=ee} (B4 D5)=1/4 C5=1/2
'''


class NavigationTests(unittest.TestCase):
    def test_interchange_and_visible_targets(self):
        score = read_lanes(EXCERPT)
        self.assertEqual(write_lanes(score), EXCERPT)
        root = write_xml(score)
        self.assertEqual(read_xml(ET.tostring(root)), score)
        self.assertEqual(root.find('.//repeat[@direction="backward"]').get("times"), "3")
        self.assertEqual(root.find('.//direction[sound]/sound').get("segno"), "mark2")
        self.assertEqual(len(root.findall(".//grace")), 2)
        self.assertEqual(sum(int(n.text) for n in root.findall(".//note/duration")), 4)
        label = write_target(score)
        self.assertIn("g:G5=", label)
        self.assertIn('"D.S. al Coda" below', label)
        self.assertNotIn("mark2", label)
        self.assertNotIn("times=", label)
        self.assertEqual(read_target(label, playback=playback_context(score)), score)
        self.assertEqual(write_target(read_target(label)), label)

    def test_engraving_resolves_image_fields(self):
        for field in (" above", " style=heavy-light", "{stem=up}"):
            with self.subTest(field=field):
                score = read_lanes(EXCERPT.replace(field, "", 1))
                with self.assertRaises(FormatError):
                    write_target(score)

    def test_fail_closed(self):
        for old, new in (("0.8", "0.7"), ("left=|:", "left=:|"), ("times=3", "times=0"),
                         ("segno=mark2", "foo=mark2"), ("(B4 D5)=1/4", "r=1/4"),
                         ("ending=stop/1,2", "ending=stop/x")):
            with self.assertRaises(FormatError):
                read_lanes(EXCERPT.replace(old, new))
        score = read_lanes(EXCERPT)
        root = write_xml(score)
        root.find(".//grace").set("steal-time-following", "10")
        with self.assertRaises(FormatError):
            read_xml(ET.tostring(root))
        with self.assertRaises(FormatError):
            read_target(write_target(score), playback={"P3 m1 nav1": {"fine": "yes"}})
