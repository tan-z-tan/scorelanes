import unittest
from xml.etree import ElementTree as ET

from scorelanes import FormatError, read_lanes, read_xml, write_lanes, write_xml
from scorelanes_image import read_target, write_target

EXAMPLE = """scorelanes 0.9
time=4/4
P1 "P1" key=0 clefs=G2
P1 s1 m1: rehearsal@0/1="B" above
P1 s1 m1: metronome@0/1="quarter.=72" above caption="Allegretto"
P1 s1 m1: words@1/8="dolce" below font-style=italic
P1 s1 m1: articulation@1/4="staccato" v1.2 below
P1 s1 m1: dynamic@1/4="mf" below
P1 s1 m1: clef@1/2="F4"
P1 s1 m1: fermata@3/4="square" v1.1 below
P1 s1 v1 m1: C5=1/4 (D5 F5)=1/4 C3=1/4 r=1/4
P1 s1 v1 m2: C3=1/1
"""


class PrintedTests(unittest.TestCase):
    def test_both_round_trips(self):
        score = read_lanes(EXAMPLE)
        xml = write_xml(score)
        self.assertEqual(read_xml(ET.tostring(xml)), score)
        self.assertEqual(read_lanes(write_lanes(score)), score)
        target = write_target(score)
        self.assertEqual(target.splitlines()[0], "scorelanes-image 6")
        self.assertEqual(read_target(target), score)
        self.assertEqual(write_target(read_target(target)), target)
        self.assertEqual(xml.findtext(".//direction[offset]/offset"), "1")
        self.assertIsNotNone(xml.find(".//note[chord]/notations/articulations/staccato"))
        self.assertEqual(xml.find(".//note[rest]/notations/fermata").get("type"), "inverted")
        combined = next(d for d in xml.iter("direction") if d.find("direction-type/metronome") is not None)
        self.assertEqual(combined.findtext("direction-type/words"), "Allegretto")

    def test_marks_use_one_visible_spelling(self):
        unresolved = EXAMPLE.replace('words@1/8="dolce" below', 'words@1/8="dolce"')
        with self.assertRaises(FormatError):
            write_target(read_lanes(unresolved))
        explicit = EXAMPLE.replace('rehearsal@0/1="B" above', 'rehearsal@0/1="B" above enclosure=rectangle')
        self.assertEqual(write_target(read_lanes(explicit)), write_target(read_lanes(EXAMPLE)))
        for a, b in (
            ("v1.2 below", "v1.3 below"),
            ('clef@1/2="F4"', 'clef@1/8="F4"'),
            ('clef@1/2="F4"', 'clef@1/2="G2"'),
            ("quarter.=72", "quarter.=fast"),
        ):
            with self.assertRaises(FormatError):
                read_lanes(EXAMPLE.replace(a, b))

    def test_unicode_and_quotes(self):
        value = '呼吸を置く “B”\\n"rit."\u2028dolce'
        root = write_xml(read_lanes(EXAMPLE))
        root.find(".//words[.='dolce']").text = value
        result = read_xml(ET.tostring(root, encoding="utf-8"))
        self.assertEqual(read_target(write_target(result)), result)

    def test_unsupported_printed_or_playback_options_fail_closed(self):
        for path, attribute in (
            (".//rehearsal", "print-object"),
            (".//metronome", "color"),
            (".//fermata", "print-object"),
        ):
            root = write_xml(read_lanes(EXAMPLE))
            root.find(path).set(attribute, "no")
            with self.assertRaises(FormatError):
                read_xml(ET.tostring(root))
