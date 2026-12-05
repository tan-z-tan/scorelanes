import unittest
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET

from scorelanes import FormatError, __version__, read_lanes, read_xml, write_lanes, write_xml

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
PIANO = (EXAMPLES / "two-voices.scorelanes").read_text(encoding="utf-8")
XML = (EXAMPLES / "two-voices.musicxml").read_text(encoding="utf-8")


class ScoreLanesTests(unittest.TestCase):
    def test_paired_examples_in_both_directions(self):
        for path in sorted(EXAMPLES.glob("*.scorelanes")):
            with self.subTest(path=path):
                text = path.read_text(encoding="utf-8")
                xml_score = read_xml(path.with_suffix(".musicxml").read_bytes())
                self.assertEqual(write_lanes(xml_score), text)
                self.assertEqual(read_xml(ET.tostring(write_xml(read_lanes(text)))), xml_score)

    def test_chord_tie_belongs_to_one_pitch(self):
        xml = write_xml(read_lanes(PIANO))
        notes = xml.findall("part/measure")[0].findall("note")
        for n, kind in zip(notes[:4], ["start", None, "stop", None]):
            for path in ["tie", "notations/tied"]:
                self.assertEqual([t.get("type") for t in n.findall(path)], [kind] if kind else [])
        self.assertEqual([n.findtext("stem") for n in notes[:4]], ["up"] * 4)

    def test_rests_stems_offsets_and_barline(self):
        part = read_xml(XML).parts["P1"]
        self.assertTrue(part.lanes[1, 2, 5][0].full_rest)
        self.assertFalse(part.lanes[2, 2, 5][0].full_rest)
        note, = part.lanes[2, 1, 2]
        self.assertEqual((note.onset, note.duration, note.stem), (Fraction(1, 4), Fraction(1, 2), "down"))
        self.assertEqual(part.bars, {2: "final"})

    def test_open_tie_and_stem_absence(self):
        text = 'scorelanes 0.1\ntime=4/4\nP1 "Voice" key=0 clefs=G2\nP1 s1 v1 m1: ~C5=1/2 Bb4=1/2{stem=none}~\n'
        score = read_lanes(text)
        xml = write_xml(score)
        first, last = xml.findall("part/measure/note")
        self.assertIsNone(first.find("stem"))
        self.assertEqual(last.findtext("stem"), "none")
        self.assertEqual(write_lanes(read_xml(ET.tostring(xml))), text)

    def test_musicxml_31_beams_and_chord(self):
        xml = (EXAMPLES / "beam-study.musicxml").read_text().replace('version="4.0"', 'version="3.1"')
        score = read_xml(xml)
        events = score.parts["P1"].lanes[1, 1, 1]
        self.assertEqual([e.beams for e in events[:5]], ["bb", "ce", "e", "b", "e<"])
        self.assertEqual(score.parts["P1"].lanes[2, 1, 1][0].beams, "b>")
        root = write_xml(score)
        self.assertEqual(root.get("version"), "4.0")
        head, tail = root.findall("part/measure/note")[:2]
        self.assertEqual([b.text for b in head.findall("beam")], ["begin", "begin"])
        self.assertEqual(tail.findall("beam"), [])

    def test_beam_group_validation(self):
        example = (EXAMPLES / "beam-study.scorelanes").read_text()
        for a, b in [("scorelanes 0.2", "scorelanes 0.1"), ("beam=ce", "beam=cb"),
                     ("beam=e<", "beam=e<<"), ("beam=bb", "beam=ce")]:
            with self.subTest(b=b), self.assertRaises(FormatError):
                read_lanes(example.replace(a, b, 1))

    def test_divisions_and_part_ids_normalize(self):
        root = ET.fromstring(XML)
        for n in root.iter("duration"):
            n.text = str(3 * int(n.text))
        for n in root.iter("divisions"):
            n.text = str(3 * int(n.text))
        for path in ("part-list/score-part", "part"):
            root.find(path).set("id", "Keyboard")
        self.assertEqual(write_lanes(read_xml(ET.tostring(root))), PIANO)

    def test_xml_reports_unrepresentable_input(self):
        for old, new in [("<note>", '<note print-object="no">'),
                         ("<type>quarter</type>", "<type>half</type>"),
                         ("<stem>up</stem>", '<beam number="1" fan="accel">begin</beam>'),
                         ('<rest measure="yes"', '<rest measure="maybe"'),
                         ('<tied type="start"', '<tied type="stop"')]:
            with self.subTest(new=new), self.assertRaisesRegex(FormatError, "P1: m[12]:"):
                read_xml(XML.replace(old, new, 1))

    def test_transposition_and_octave_clef_are_independent(self):
        base = PIANO.replace("0.1", "0.3").replace("G2,F4", "G2-1,F4+1 transpose=_,-2,-1")
        score = read_lanes(base)
        part = score.parts["P1"]
        self.assertEqual(part.transpose.semitones, -14)
        root = write_xml(score)
        self.assertEqual([n.text for n in root.findall(".//clef-octave-change")], ["-1", "1"])
        self.assertIsNone(root.find(".//diatonic"))
        self.assertEqual(write_lanes(read_xml(ET.tostring(root))), base)
        for old, new in [("0.3", "0.2"), ("G2-1", "G2-2"), ("F4+1", "C4+1")]:
            with self.subTest(new=new), self.assertRaises(FormatError):
                read_lanes(base.replace(old, new))
        xml = ET.tostring(root, encoding="unicode")
        for old, new in [("<transpose>", '<transpose number="2">'), ("</transpose>", "<double/></transpose>"),
                         ("<chromatic>-2", "<chromatic>1.5")]:
            with self.subTest(new=new), self.assertRaises(FormatError):
                read_xml(xml.replace(old, new))

    def test_invalid_lane_has_no_partial_result(self):
        for old, new in [("@1/4", "@1/0"), ("A4=1/2", "A4=1/1"),
                         ("s2 v5 m1: R", "s2 v5 m1: r=1/4 R"),
                         ("s1 v2 m1:", "s1 v1 m1:"),
                         ("bar=final", "bar=unknown")]:
            with self.subTest(new=new), self.assertRaises(FormatError):
                read_lanes(PIANO.replace(old, new))

    def test_a_newer_version_than_the_converter_is_refused_by_name(self):
        newer = f"scorelanes 0.{int(__version__.split('.')[1]) + 1}"
        with self.assertRaisesRegex(FormatError, "newer than this converter"):
            read_lanes(PIANO.replace("scorelanes 0.1", newer, 1))


if __name__ == "__main__":
    unittest.main()
