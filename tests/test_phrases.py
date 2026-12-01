import unittest
from fractions import Fraction
from xml.etree import ElementTree as ET

from scorelanes import FormatError, read_lanes, read_xml, write_lanes, write_xml
from scorelanes_image import read_target, write_target


EXAMPLE = """scorelanes 0.11
time=4/4
P1 "P1" key=0 clefs=G2
P1 m1: length=1/4
P1 s1 m1: hairpin@0/1="crescendo" below
P1 s1 m1: lyric@0/1="音" v1.1 below extend=start syllabic=begin
P1 s1 m1: lyric@0/1="Sing" v1.1 below verse=2
P1 s1 v1 m1: C4=1/4
P1 s1 m2: lyric@0/1="" v1.1 below extend=stop
P1 s1 m2: hairpin@3/8="stop" below
P1 s1 v1 m2: D4=1/4 E4=1/4 G4=1/2
"""


class PhraseTests(unittest.TestCase):
    def test_exchange_and_image(self):
        for slope in ("crescendo", "diminuendo"):
            score = read_lanes(EXAMPLE.replace("crescendo", slope))
            root = write_xml(score)
            self.assertEqual(read_xml(ET.tostring(root)), score)
            self.assertEqual(read_lanes(write_lanes(score)), score)
            self.assertEqual(read_target(write_target(score)), score)
            self.assertEqual(root.find("part/measure").get("implicit"), "yes")
            self.assertEqual(root.findtext(".//time/beats"), "4")
            self.assertEqual(root.find(".//lyric[@number='2']/text").text, "Sing")

    def test_partial_extent_uses_all_voices_and_forwards(self):
        s = read_lanes(EXAMPLE + "P1 s1 v2 m1: E4=1/8\n")
        s.parts["P1"].lengths[1] = Fraction(3, 8)
        self.assertEqual(read_xml(ET.tostring(write_xml(s))), s)
        with self.assertRaises(FormatError):
            read_lanes(EXAMPLE.replace("length=1/4", "length=1/8"))
        # Ordinary sparse measures retain their nominal meter.
        self.assertFalse(read_lanes(EXAMPLE.replace("P1 m1: length=1/4\n", "")).parts["P1"].lengths)

    def test_hairpin_pair_and_verse_contract(self):
        for line in ('P1 s1 m1: hairpin@0/1="crescendo" below\n', 'P1 s1 m2: hairpin@3/8="stop" below\n'):
            with self.assertRaises(FormatError):
                read_lanes(EXAMPLE.replace(line, ""))
        for bad in (EXAMPLE.replace("verse=2", "verse=1"), EXAMPLE.replace("0.11", "0.10"),
                    EXAMPLE.replace('v1.1 below verse=2', 'v1.3 below verse=2')):
            with self.assertRaises(FormatError):
                read_lanes(bad)
        root = write_xml(read_lanes(EXAMPLE))
        root.find(".//wedge[@type='stop']").set("number", "3")
        with self.assertRaises(FormatError):
            read_xml(ET.tostring(root))

    def test_adjacent_hairpins_at_an_offbeat_close_first(self):
        more = 'P1 s1 m2: hairpin@3/8="diminuendo" below\nP1 s1 m2: hairpin@1/2="stop" below\n'
        s = read_lanes(EXAMPLE + more)
        xml = write_xml(s)
        self.assertEqual(read_xml(ET.tostring(xml)), s)
        stops = xml.findall("part/measure")[1].findall("direction[offset]/direction-type/wedge")
        self.assertEqual([w.get("type") for w in stops], ["stop", "diminuendo"])

    def test_normalized_verse_and_xml_pair_numbers(self):
        a = write_xml(read_lanes(EXAMPLE))
        for wedge in a.iter("wedge"):
            wedge.set("number", "4")
        first = a.find(".//lyric[@number='2']")
        ET.SubElement(first, "elision").text = "‿"
        with self.assertRaises(FormatError):
            read_xml(ET.tostring(a))
        first.remove(first.find("elision"))
        self.assertEqual(read_xml(ET.tostring(a)), read_lanes(EXAMPLE))


if __name__ == "__main__":
    unittest.main()
