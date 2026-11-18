import unittest
from fractions import Fraction
from xml.etree import ElementTree as ET

from scorelanes import FormatError, read_lanes, read_xml, write_lanes, write_xml
from scorelanes_image import read_target, write_target


HEADER = 'scorelanes 0.4\ntime=4/4\nP1 "P1" key=0 clefs=G2-1\n'


class TupletTests(unittest.TestCase):
    def test_count_is_open_ended_and_exact(self):
        for n, m in [(2, 3), (3, 2), (5, 4), (6, 4), (7, 6), (11, 8), (13, 8), (17, 16)]:
            with self.subTest(ratio=(n, m)):
                notes = [f'C4=1/16*{n}:{m}' for _ in range(n)]
                notes[0] += '{t+1,show-number=both}'
                notes[-1] += '{t-1}'
                text = HEADER + 'P1 s1 v1 m1: ' + ' '.join(notes) + '\n'
                score = read_lanes(text)
                events = score.parts['P1'].lanes[1, 1, 1]
                self.assertEqual(events[-1].onset + events[-1].duration, Fraction(m, 16))
                self.assertEqual(write_lanes(read_xml(ET.tostring(write_xml(score)))), text)
                self.assertEqual(read_target(write_target(score)), score)

    def test_nested_mixed_written_units_and_cross_bar_spans(self):
        text = (HEADER + 'P1 s1 v1 m1: @3/4 (C4~ E4)=3/16*3:2{t+1} r=3/16*3:2\n'
                'P1 s1 v1 m2: ~C4=1/16*15:8@3/16{beam=b}{t+2,bracket=yes,actual=5@1/16,normal=4@3/16} '
                'E4=1/16*15:8@3/16{beam=e}{t-2}{t-1}\n')
        score = read_lanes(text)
        xml = write_xml(score)
        self.assertEqual(xml.findtext('.//tuplet-normal/tuplet-number'), '4')
        self.assertIsNotNone(xml.find('.//tuplet-normal/tuplet-dot'))
        self.assertIsNotNone(xml.find('.//normal-dot'))
        self.assertEqual(write_lanes(read_xml(ET.tostring(xml))), text)
        self.assertEqual(read_target(write_target(score)), score)

    def test_xml_ids_defaults_and_redundant_units_canonicalize(self):
        txt = HEADER + 'P1 s1 v1 m1: C4=1/8*6:4{t+1} D4=1/8*6:4{t-1}\n'
        root = write_xml(read_lanes(txt))
        for node in root.iter('tuplet'):
            node.set('number', '5')
            node.set('show-number', 'actual')
        for node in root.iter('time-modification'):
            ET.SubElement(node, 'normal-type').text = 'eighth'
        self.assertEqual(write_lanes(read_xml(ET.tostring(root))), txt)

    def test_mismatched_duration_and_malformed_spans_rejected(self):
        txt = HEADER + 'P1 s1 v1 m1: C4=1/8*5:4{t+1} D4=1/8*5:4{t-1}\n'
        root = write_xml(read_lanes(txt))
        root.find('.//duration').text = '1'
        with self.assertRaisesRegex(FormatError, 'duration must agree'):
            read_xml(ET.tostring(root))
        for before, after in [('0.4', '0.3'), ('{t-1}', ''), ('t-1', 't-2'), ('t+1', 't+'),
                              ('5:4', '0:4'), ('5:4', '5:0'), ('t+1', 't+1,bracket=maybe')]:
            with self.subTest(after=after), self.assertRaises(FormatError):
                read_lanes(txt.replace(before, after))
