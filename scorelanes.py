"""ScoreLanes draft reference converter. Python 3.9+, standard library only."""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field, replace
from fractions import Fraction
from math import lcm
from pathlib import Path
from xml.etree import ElementTree as ET

#: The latest ScoreLanes version this converter reads and writes. It reads every earlier version too.
__version__ = "0.15"
LATEST_MINOR = int(__version__.split(".")[1])


class FormatError(ValueError):
    """Invalid score or unsupported notation."""


def require(ok, message):
    if not ok:
        raise FormatError(message)


BASE = {"whole": 1, "half": 2, "quarter": 4, "eighth": 8, "16th": 16,
        "32nd": 32, "64th": 64, "128th": 128}
DURATIONS = {Fraction(2 ** (dots + 1) - 1, denominator * 2 ** dots): (name, dots)
             for name, denominator in BASE.items() for dots in range(3)}
BEAMS = {"b": "begin", "c": "continue", "e": "end", ">": "forward hook", "<": "backward hook"}
SPECIAL_BARS = {"dashed", "dotted", "none", "heavy", "heavy-light", "heavy-heavy", "tick", "short"}
BAR = {"double": "light-light", "final": "light-heavy", "single": "regular", **{style: style for style in SPECIAL_BARS}}
PITCH = re.compile(r"(~?)([A-G])(bb|##|b|#)?([0-9])(~?)")
ORNAMENT_NAMES = ("trill-mark", "turn", "inverted-turn", "mordent", "inverted-mordent")
ORNAMENT_TYPE = "|".join((*ORNAMENT_NAMES, "tremolo[1-4]"))
ORNAMENT = re.compile(rf"\{{o=({ORNAMENT_TYPE})(?:@([1-9]\d*))?(?:,(above|below))?\}}")
EVENT = re.compile(r"(\([^()]+\)|~?[A-G][b#]{0,2}[0-9]|r)=(\d+/\d+)(?:\*([1-9]\d*):([1-9]\d*)(?:@([1-9]\d*/[1-9]\d*))?)?(?:\{stem=(up|down|none)\})?(?:\{beam=([bce<>]+)\})?((?:\{t[+-][1-9]\d*(?:,[^{} ]+)?\})*)((?:\{o=[^ {}]+\})*)(~?)")
LANE = re.compile(r"(P[1-9]\d*) s([1-9]\d*) v([1-9]\d*) m([1-9]\d*): (.+)")
CLEF = r"(?:[GF][1-5](?:[+-]1)?|C[1-5])"
CLEF_CHANGE = re.compile(rf"(P[1-9]\d*) s([1-9]\d*) m([1-9]\d*): clef=({CLEF})")
KEY_CHANGE = re.compile(r"(P[1-9]\d*) m([1-9]\d*): key(?:@([1-9]\d*/[1-9]\d*))?=(-?\d+)")
PART = re.compile(rf'(P[1-9]\d*) ("(?:[^"\\]|\\.)*") key=(-?\d+) clefs=({CLEF}(?:,{CLEF})*)'
                  r'(?: transpose=(_|-?\d+),(-?\d+)(?:,(-?\d+))?)?')


@dataclass(frozen=True)
class Transpose:
    diatonic: int | None
    chromatic: int
    octaves: int = 0

    @property
    def semitones(self):
        return self.chromatic + 12 * self.octaves

    def text(self):
        steps = "_" if self.diatonic is None else str(self.diatonic)
        return f"{steps},{self.chromatic}" + (f",{self.octaves}" if self.octaves else "")


@dataclass(frozen=True)
class TimeModification:
    actual: int
    normal: int
    unit: Fraction | None = None

    @property
    def scale(self):
        return Fraction(self.normal, self.actual)

    def text(self):
        unit = "@" + ratio(self.unit) if self.unit is not None else ""
        return f"*{self.actual}:{self.normal}{unit}"


# Canonical field order and MusicXML defaults for graphical group endpoints.
TUPLET_STYLE = {
    "bracket": ("yes", "no"), "placement": ("above", "below"),
    "show-number": ("actual", "both", "none"), "show-type": ("none", "actual", "both"),
    "line-shape": ("straight", "curved"),
}
TUPLET_DEFAULT = {"show-number": "actual", "show-type": "none", "line-shape": "straight"}


@dataclass(frozen=True)
class TupletMark:
    kind: str
    number: int
    fields: tuple = ()

    def text(self):
        sign = "+" if self.kind == "start" else "-"
        options = "".join(f",{k}={v}" for k, v in self.fields)
        return f"{{t{sign}{self.number}{options}}}"


def make_mark(kind, number, fields):
    require(kind in ("start", "stop") and number > 0, "invalid tuplet endpoint")
    for k, v in fields.items():
        if k in TUPLET_STYLE:
            require(v in TUPLET_STYLE[k], f"invalid tuplet {k}")
        else:
            require(k in ("actual", "normal"), "unknown tuplet field")
            match = re.fullmatch(r"([1-9]\d*|_)(?:@([1-9]\d*/[1-9]\d*))?", v)
            require(match and (match[1] != "_" or match[2]), "invalid tuplet display")
            if match[2]:
                unit = Fraction(match[2])
                require(unit in DURATIONS, "unsupported tuplet display unit")
                fields[k] = match[1] + "@" + ratio(unit)
    options = tuple((k, fields[k]) for k in (*TUPLET_STYLE, "actual", "normal")
                    if k in fields and fields[k] != TUPLET_DEFAULT.get(k))
    return TupletMark(kind, number, options)


def read_marks(tokens):
    marks = []
    for token in re.findall(r"\{t([+-])([^{}]+)\}", tokens):
        number, *options = token[1].split(",")
        fields = {}
        for option in options:
            key, sep, value = option.partition("=")
            require(sep and key not in fields, "invalid or duplicate tuplet option")
            fields[key] = value
        marks.append(make_mark("start" if token[0] == "+" else "stop", int(number), fields))
    return tuple(marks)


@dataclass(frozen=True)
class Ornament:
    member: int
    kind: str
    side: str = ""

    def text(self):
        member = f"@{self.member}" if self.member != 1 else ""
        side = "," + self.side if self.side else ""
        return "{o=" + self.kind + member + side + "}"


def read_ornaments(text):
    marks = []
    for token in re.findall(r"\{[^}]+\}", text):
        match = ORNAMENT.fullmatch(token)
        require(match, "unknown ornament or placement")
        kind, member, side = match.groups()
        require(member != "1", "omit the first chord member index")
        marks.append(Ornament(int(member or 1), kind, side or ""))
    return tuple(marks)


GRACE = re.compile(r"g:([A-G](?:bb|##|b|#)?[0-9])=(\d+/\d+)(/)?(?:\{stem=(up|down|none)\})?(?:\{beam=([bce<>]+)\})? ")
EDGE = re.compile(r"(left|right)=(\|:|:\||edge)(?: times=([1-9]\d*))?(?: style=([a-z-]+))?(?: ending=(start|stop|discontinue)/([1-9]\d*(?:,[1-9]\d*)*))?")
STYLES = set(BAR.values()) | {"heavy-light", "heavy-heavy", "dashed", "dotted", "none", "heavy", "tick", "short"}
NAV_WORDS = re.compile(r"(?:d\.?\s*[sc]\.?|dal segno|da capo)(?:\s+al(?:la)?\s+(?:fine|coda))?|fine|(?:to|al|alla) coda", re.I)
NAV_SOUND = {"dacapo", "dalsegno", "segno", "coda", "tocoda", "fine"}
NAV = re.compile(r'P([1-9]\d*) s([1-9]\d*) m([1-9]\d*): nav@(\d+/\d+)=(segno|coda|"(?:[^"\\]|\\.)*")(?: (above|below))?((?: [a-z]+=[\w.-]+)*)')


@dataclass(frozen=True)
class Grace:
    pitch: str
    written: Fraction
    slash: bool
    stem: str
    beams: str

    def text(self):
        stem = "{stem=" + self.stem + "}" if self.stem else ""
        beams = "{beam=" + self.beams + "}" if self.beams else ""
        return f"g:{self.pitch}={ratio(self.written)}{'/' if self.slash else ''}{stem}{beams}"


@dataclass(frozen=True)
class Boundary:
    repeat: str = ""
    times: str = ""
    style: str = ""
    ending: str = ""
    number: str = ""

    def text(self, side):
        tokens = [side + "=" + (self.repeat or "edge")]
        if self.times:
            tokens.append("times=" + self.times)
        if self.style:
            tokens.append("style=" + self.style)
        if self.ending:
            tokens.append("ending=" + self.ending + "/" + self.number)
        return " ".join(tokens)

    def validate(self, side):
        require(side in ("left", "right") and (self.repeat or self.ending), "empty boundary")
        require(not self.repeat or self.repeat == {"left": "|:", "right": ":|"}[side], "repeat on wrong side")
        require(not self.times or self.repeat == ":|" and re.fullmatch(r"[1-9]\d*", self.times), "invalid repeat count")
        require(not self.style or self.style in STYLES, "invalid boundary style")
        require((not self.ending and not self.number) or
                self.ending in ("start", "stop", "discontinue") and re.fullmatch(r"[1-9]\d*(?:,[1-9]\d*)*", self.number),
                "invalid ending")


@dataclass(frozen=True, order=True)
class Navigation:
    onset: Fraction
    staff: int
    kind: str
    words: str
    side: str
    sound: tuple

    def validate(self, part, length):
        require(0 <= self.onset <= length and 1 <= self.staff <= len(part.clefs), "navigation position outside bar")
        require(self.kind in ("segno", "coda") and not self.words or
                self.kind == "words" and NAV_WORDS.fullmatch(self.words.strip()), "unsupported navigation mark")
        require(self.side in ("", "above", "below"), "invalid navigation placement")
        require(all(k in NAV_SOUND and re.fullmatch(r"[\w.-]+", v) for k,v in self.sound) and
                len(dict(self.sound)) == len(self.sound), "unsupported navigation sound")


def quoted_mark(text):
    # Keep Unicode sheet text readable while preserving a single physical label line.
    quoted = json.dumps(text, ensure_ascii=False)
    for char in ("\x85", "\u2028", "\u2029"):
        quoted = quoted.replace(char, f"\\u{ord(char):04x}")
    return quoted


def valid_mark_text(text):
    return (
        isinstance(text, str)
        and text.strip()
        and all(
            char in "\n\t"
            or 32 <= ord(char) <= 0xD7FF
            or 0xE000 <= ord(char) <= 0xFFFD
            or 0x10000 <= ord(char) <= 0x10FFFF
            for char in text
        )
    )


@dataclass(frozen=True, order=True)
class PrintedMark:
    onset: Fraction
    staff: int
    kind: str
    value: str
    side: str = ""
    voice: int = 0
    member: int = 0
    style: tuple = ()
    caption: str = ""

    def text(self):
        anchor = f" v{self.voice}.{self.member}" if self.voice else ""
        side = " " + self.side if self.side else ""
        styling = "".join(f" {k}={v}" for k, v in self.style)
        if self.caption:
            styling += " caption=" + quoted_mark(self.caption)
        return f"{self.kind}@{ratio(self.onset)}={quoted_mark(self.value)}{anchor}{side}{styling}"

    def validate(self, part, measure, length):
        require(
            0 <= self.onset <= length and 1 <= self.staff <= len(part.clefs),
            "printed mark outside staff or measure",
        )
        require(self.side in ("", "above", "below"), "invalid printed placement")
        require(valid_mark_text(self.value) or self.kind == "lyric" and not self.value and "extend" in dict(self.style), "empty or invalid mark")
        require(self.kind in PRINT_KINDS, "unknown printed mark")
        allowed = {
            "lyric": {"verse", "syllabic", "extend"},
            "head": {"filled", "parentheses"},
            "words": {"font-style", "font-weight"},
            "rehearsal": {"enclosure", "font-style", "font-weight"},
            "metronome": {"parentheses"} | ({"font-style", "font-weight"} if self.caption else set()),
        }.get(self.kind, set())
        def valid_option(key, value):
            if key == "verse":
                return re.fullmatch(r"[1-9]\d*", value) and value != "1"
            return key in allowed and value in PRINT_STYLE[key]

        require(
            self.style == tuple(sorted(dict(self.style).items()))
            and all(k in allowed and valid_option(k, v) for k, v in self.style),
            "unsupported mark style",
        )
        require(
            not self.caption or self.kind == "metronome" and valid_mark_text(self.caption),
            "invalid metronome caption",
        )
        if self.kind == "hairpin":
            require(self.value in {"crescendo", "diminuendo", "stop"}, "unsupported hairpin")
        if self.kind == "lyric":
            require(self.value or "syllabic" not in dict(self.style), "missing lyric syllable")
        if self.kind == "clef":
            require(
                re.fullmatch(CLEF, self.value) and 0 < self.onset < length and not self.side,
                "invalid mid-measure clef",
            )
        if self.kind == "words":
            require(not NAV_WORDS.fullmatch(self.value.strip()), "use the navigation spelling for jumps")
        if self.kind == "metronome":
            require(TEMPO_MARK.fullmatch(self.value), "unsupported metronome mark")
        if self.kind == "dynamic":
            require(self.value in PRINT_DYNAMICS, "unsupported dynamic")
        if self.kind == "fermata":
            require(self.value in {"normal", "angled", "square"} and self.voice > 0, "unsupported fermata")
        if self.kind == "articulation":
            require(self.value in PRINT_ARTICS and self.voice > 0, "unsupported articulation")
        if self.kind in NOTE_APPEARANCE:
            require(not self.side and self.voice > 0, "invalid note appearance attachment")
            require(self.value == "small" if self.kind == "size" else self.value in HEAD_SHAPES,
                    "unsupported printed size or head shape")
            require(any(e.onset == self.onset and (self.kind != "head" or e.pitches)
                        and (self.kind != "size" or not e.full_rest)
                        for e in part.lanes.get((measure, self.staff, self.voice), ())), "invalid note appearance")
        if self.kind in {"fermata", "articulation", "lyric"} | NOTE_APPEARANCE:
            require(
                any(
                    e.onset == self.onset and 1 <= self.member <= max(1, len(e.pitches))
                    for e in part.lanes.get((measure, self.staff, self.voice), ())
                ),
                "missing printed note anchor",
            )
        else:
            require(self.voice == self.member == 0, "unexpected voice on direction")


NOTE_APPEARANCE = {"size", "head"}
HEAD_SHAPES = {"normal", "diamond", "triangle", "slash", "cross", "x", "circle-x", "square", "do", "re", "mi", "fa", "fa up", "so", "la", "ti"}
PRINT_KINDS = NOTE_APPEARANCE | {"lyric", "hairpin", "words", "rehearsal", "metronome", "dynamic", "fermata", "articulation", "clef"}
PRINT_DYNAMICS = set(
    "pppppp ppppp pppp ppp pp p mp mf f ff fff ffff fffff ffffff fp fz rf rfz sf sfp sfpp sfz sffz".split()
)
PRINT_ARTICS = set("staccato accent tenuto staccatissimo detached-legato strong-accent".split())
PRINT_STYLE = {
    "syllabic": {"begin", "middle", "end"},
    "extend": {"yes", "start", "continue", "stop"},
    "enclosure": {"rectangle", "square", "circle", "oval", "none"},
    "font-style": {"italic", "normal"},
    "font-weight": {"bold", "normal"},
    "parentheses": {"yes", "no"},
    "filled": {"yes", "no"},
}
TEMPO_MARK = re.compile(r"(whole|half|quarter|eighth|16th|32nd|64th)(\.{0,2})=([1-9]\d*(?:\.\d+)?)")
PRINT_LINE = re.compile(
    r'(P[1-9]\d*) s([1-9]\d*) m([1-9]\d*): (\w+)@(\d+/[1-9]\d*)=("(?:[^"\\]|\\.)*")(?: v([1-9]\d*)\.([1-9]\d*))?(?: (above|below))?((?: [a-z-]+=[a-z0-9]+)*)(?: caption=("(?:[^"\\]|\\.)*"))?'
)


def measure_positions(measure, divisions):
    cursor = previous = Fraction()
    member = 0
    for node in measure:
        if node.tag == "attributes" and node.find("divisions") is not None:
            divisions = int(required(node, "divisions"))
        onset = previous if node.tag == "note" and node.find("chord") is not None else cursor
        if node.tag == "note":
            member = member + 1 if node.find("chord") is not None else 1
            previous = onset
        yield node, onset, member, divisions
        if node.tag in ("backup", "forward") or (
            node.tag == "note" and node.find("chord") is None and node.find("grace") is None
        ):
            cursor += Fraction(int(required(node, "duration")), 4 * divisions) * (
                -1 if node.tag == "backup" else 1
            )


def printed_direction(node, onset, divisions):
    group = node.find("direction-type")
    if group is None or len(group) != 1:
        return None
    groups = node.findall("direction-type")
    caption = ""
    caption_style = {}
    if (
        len(groups) == 2
        and group[0].tag == "words"
        and len(groups[1]) == 1
        and groups[1][0].tag == "metronome"
    ):
        prefix = group[0]
        require(
            not len(prefix) and not group.attrib and not groups[1].attrib and (prefix.text or "").strip(),
            "invalid metronome caption",
        )
        caption = prefix.text
        caption_style = dict(prefix.attrib)
        require(set(caption_style) <= {"font-style", "font-weight"}, "unsupported caption style")
        group = groups[1]
    sign = group[0]
    if sign.tag not in {"words", "rehearsal", "metronome", "dynamics", "wedge"} or (
        sign.tag == "words" and NAV_WORDS.fullmatch((sign.text or "").strip())
    ):
        return None
    require(
        set(node.attrib) <= {"placement"}
        and not group.attrib
        and all(c.tag in {"direction-type", "staff", "offset"} for c in node)
        and all(len(node.findall(tag)) <= 1 for tag in ("staff", "offset"))
        and len(groups) == (2 if caption else 1)
        and all(not c.attrib and not len(c) for c in node if c.tag != "direction-type"),
        "unsupported printed direction options",
    )
    require(
        not (node.text or "").strip()
        and all(not (g.text or "").strip() for g in groups)
        and all(not (e.tail or "").strip() for e in node.iter()),
        "unexpected text in printed direction",
    )
    kind, value = sign.tag, sign.text or ""
    if kind == "wedge":
        require(set(sign.attrib) <= {"type", "number", "spread"} and not len(sign) and not sign.text,
                "unsupported hairpin options")
        return PrintedMark(onset + Fraction(int(node.findtext("offset", "0")), 4 * divisions),
                           int(node.findtext("staff", "1")), "hairpin", sign.get("type", ""), node.get("placement", ""))
    if kind == "metronome":
        require(not (sign.text or "").strip(), "unexpected text in metronome")
        tags = [c.tag for c in sign]
        require(
            tags in (["beat-unit"] + ["beat-unit-dot"] * n + ["per-minute"] for n in range(3))
            and all(not c.attrib and not len(c) for c in sign),
            "unsupported metronome relation",
        )
        value = required(sign, "beat-unit") + "." * (len(tags) - 2) + "=" + required(sign, "per-minute")
    elif kind == "dynamics":
        require(
            not (sign.text or "").strip()
            and len(sign) == 1
            and not sign[0].attrib
            and not len(sign[0])
            and not sign[0].text,
            "unsupported dynamics group",
        )
        kind, value = "dynamic", sign[0].tag
    else:
        require(not len(sign), "nested direction text")
    return PrintedMark(
        onset + Fraction(int(node.findtext("offset", "0")), 4 * divisions),
        int(node.findtext("staff", "1")),
        kind,
        value,
        node.get("placement", ""),
        style=tuple(sorted((caption_style | sign.attrib).items())),
        caption=caption,
    )


def read_lyric(node, onset, staff, voice, member):
    require(set(node.attrib) <= {"number", "placement"} and not (node.text or "").strip(), "unsupported lyric options")
    names = [child.tag for child in node]
    require(names in (["extend"], ["text"], ["text", "extend"], ["syllabic", "text"], ["syllabic", "text", "extend"])
            and all(not len(child) and not (child.tail or "").strip() for child in node), "unsupported lyric content")
    options = {}
    verse = node.get("number", "1")
    if verse != "1":
        options["verse"] = verse
    for child in node:
        if child.tag == "extend":
            require(set(child.attrib) <= {"type"} and not child.text, "unsupported lyric extension")
            options["extend"] = child.get("type", "yes")
        else:
            require(not child.attrib and child.text, "unsupported lyric text")
            if child.tag == "syllabic" and child.text != "single":
                options["syllabic"] = child.text
    return PrintedMark(onset, staff, "lyric", node.findtext("text", ""), node.get("placement", ""),
                       voice, member, tuple(sorted(options.items())))


def validate_hairpins(part):
    opened = {}
    for m, marks in sorted(part.printed.items()):
        for mark in sorted((x for x in marks if x.kind == "hairpin"), key=lambda x: (x.onset, x.value != "stop")):
            if mark.value == "stop":
                require(mark.staff in opened, "unmatched hairpin stop")
                start, side = opened.pop(mark.staff)
                require(start < (m, mark.onset) and (not side or not mark.side or side == mark.side),
                        "invalid hairpin endpoints")
            else:
                require(mark.staff not in opened, "overlapping hairpins on one staff")
                opened[mark.staff] = (m, mark.onset), mark.side
    require(not opened, "unclosed hairpin")


def extract_printed(measure, divisions):
    marks = []
    for node, onset, member, unit in list(measure_positions(measure, divisions)):
        if node.tag == "direction":
            mark = printed_direction(node, onset, unit)
            if mark:
                marks.append(mark)
                measure.remove(node)
        if node.tag != "note" or node.find("grace") is not None:
            continue
        staff = int(node.findtext("staff", "1"))
        voice = int(node.findtext("voice", "1"))
        for lyric in node.findall("lyric"):
            marks.append(read_lyric(lyric, onset, staff, voice, member))
            node.remove(lyric)
        note_type = node.find("type")
        if note_type is not None and note_type.get("size") == "cue":
            marks.append(PrintedMark(onset, staff, "size", "small", voice=voice, member=member))
            del note_type.attrib["size"]
        for head in node.findall("notehead"):
            require(not len(head) and not (head.tail or "").strip(), "invalid notehead")
            marks.append(PrintedMark(onset, staff, "head", head.text or "", voice=voice, member=member,
                                     style=tuple(sorted(head.attrib.items()))))
            node.remove(head)
        for notation in node.findall("notations"):
            for owner, elems, kind in [(notation, notation.findall("fermata"), "fermata")] + [
                (group, list(group), "articulation") for group in notation.findall("articulations")
            ]:
                for e in elems:
                    require(not (e.tail or "").strip(), "unexpected text after note marking")
                    if kind == "articulation" and e.tag not in PRINT_ARTICS:
                        continue
                    require(
                        not len(e) and set(e.attrib) <= ({"type"} if kind == "fermata" else {"placement"}),
                        "unsupported note marking",
                    )
                    if kind == "fermata":
                        require(e.get("type", "upright") in ("upright", "inverted"), "invalid fermata type")
                        side = {"upright": "above", "inverted": "below"}.get(e.get("type"), "")
                        value = e.text or "normal"
                    else:
                        require(not e.text, "unexpected articulation text")
                        side, value = e.get("placement", ""), e.tag
                    marks.append(
                        PrintedMark(
                            onset,
                            int(node.findtext("staff", "1")),
                            kind,
                            value,
                            side,
                            int(node.findtext("voice", "1")),
                            member,
                        )
                    )
                    owner.remove(e)
                if owner is not notation and not len(owner) and not owner.attrib:
                    notation.remove(owner)
    return marks


def ordered_marks(marks):
    # At a shared anchor the old wedge closes before the next one opens in MusicXML.
    return sorted(marks, key=lambda x: (x.onset, x.staff, x.kind, x.kind == "hairpin" and x.value != "stop", x))


def emit_printed(measure, marks, divisions):
    positions = list(measure_positions(measure, divisions))
    for mark in ordered_marks(marks):
        if mark.voice:
            note = next(
                (
                    n
                    for n, t, i, _ in positions
                    if n.tag == "note"
                    and n.find("grace") is None
                    and t == mark.onset
                    and int(n.findtext("staff", "1")) == mark.staff
                    and int(n.findtext("voice", "1")) == mark.voice
                    and i == mark.member
                ),
                None,
            )
            require(note is not None, "cannot attach printed symbol")
            if mark.kind == "lyric":
                options = dict(mark.style)
                lyric = add(note, "lyric", number=options.get("verse", "1"), **({"placement": mark.side} if mark.side else {}))
                if "syllabic" in options:
                    add(lyric, "syllabic", options["syllabic"])
                if mark.value:
                    add(lyric, "text", mark.value)
                if "extend" in options:
                    add(lyric, "extend", **({} if options["extend"] == "yes" else {"type": options["extend"]}))
                continue
            if mark.kind == "size":
                note.find("type").set("size", "cue")
                continue
            if mark.kind == "head":
                head = ET.Element("notehead", dict(mark.style))
                head.text = mark.value
                pos = next((j for j, field in enumerate(note) if field.tag in {"staff","beam","notations","lyric"}), len(note))
                note.insert(pos, head)
                continue
            notation = note.find("notations")
            if notation is None:
                notation = add(note, "notations")
            if mark.kind == "fermata":
                add(
                    notation,
                    "fermata",
                    None if mark.value == "normal" else mark.value,
                    **({"type": {"above": "upright", "below": "inverted"}[mark.side]} if mark.side else {}),
                )
            else:
                group = notation.find("articulations")
                if group is None:
                    group = add(notation, "articulations")
                add(group, mark.value, **({"placement": mark.side} if mark.side else {}))
            continue
        node = ET.Element("attributes" if mark.kind == "clef" else "direction")
        if mark.kind == "clef":
            add_clef(node, mark.staff, mark.value)
        else:
            if mark.side:
                node.set("placement", mark.side)
            if mark.caption:
                words_style = {k: v for k, v in mark.style if k.startswith("font-")}
                add(add(node, "direction-type"), "words", mark.caption, **words_style)
            group = add(node, "direction-type")
            if mark.kind == "hairpin":
                add(group, "wedge", type=mark.value)
            elif mark.kind == "dynamic":
                add(add(group, "dynamics"), mark.value)
            elif mark.kind == "metronome":
                beat, dots, rate = TEMPO_MARK.fullmatch(mark.value).groups()
                met = add(group, "metronome", **{k: v for k, v in mark.style if k == "parentheses"})
                add(met, "beat-unit", beat)
                for _ in dots:
                    add(met, "beat-unit-dot")
                add(met, "per-minute", rate)
            else:
                add(group, mark.kind, mark.value, **dict(mark.style))
            add(node, "staff", mark.staff)
        # Anchor ahead of the staff's first note at this time, including pre-note graces.
        anchor = next(
            (
                n
                for n, t, _, _ in positions
                if n.tag == "note"
                and n.find("chord") is None
                and t == mark.onset
                and int(n.findtext("staff", "1")) == mark.staff
            ),
            None,
        )
        if anchor is not None:
            measure.insert(list(measure).index(anchor), node)
        else:
            require(mark.kind != "clef", "mid-clef requires an event at its position")
            # Directions between notes are measured from the beginning of the bar.
            first = next(
                (n for n, _, _, _ in positions if n.tag in {"note", "forward", "backup", "direction"}), None
            )
            index = list(measure).index(first) if first is not None else len(measure)
            if mark.onset:
                offset = ET.Element("offset")
                offset.text = str(int(mark.onset * 4 * divisions))
                node.insert(1, offset)
            measure.insert(index, node)


@dataclass(frozen=True)
class Event:
    onset: Fraction
    duration: Fraction
    pitches: tuple[str, ...] = ()  # engraved order, with optional incoming/outgoing ties
    stem: str = ""
    full_rest: bool = False
    beams: str = ""  # one mark per beam level, primary first
    timing: TimeModification | None = None
    tuplets: tuple[TupletMark, ...] = ()

    ornaments: tuple[Ornament, ...] = ()
    graces: tuple[Grace, ...] = ()

    @property
    def written(self):
        return self.duration / self.timing.scale if self.timing else self.duration


@dataclass(frozen=True, order=True)
class Slur:
    staff: int
    voice: int
    start: tuple[int, int]  # measure and 1-based event within this lane
    end: tuple[int, int]
    placement: str = ""


def slur_endpoints(part):
    """Allocate XML numbers in emission order; stop before reusing a number on a shared note."""
    endpoints = defaultdict(list)
    for span in sorted(part.slurs):
        for kind, (m, n) in (("start", span.start), ("stop", span.end)):
            endpoints[m, span.staff, span.voice, n].append((kind, span))
    numbers = {}
    output = defaultdict(list)
    for key, marks in sorted(endpoints.items()):
        for kind, span in sorted(marks, key=lambda pair: (pair[0] != "stop", pair[1])):
            if kind == "stop":
                number = numbers.pop(span)
            else:
                number = 1
                while number in numbers.values():
                    number += 1
                require(number <= 16, "too many simultaneous XML slurs")
                numbers[span] = number
            attrs = {"type": kind, "number": str(number)}
            if kind == "start" and span.placement:
                attrs["placement"] = span.placement
            output[key].append(attrs)
    return output


@dataclass
class Part:
    name: str
    key: int
    clefs: tuple[str, ...]
    lanes: dict = field(default_factory=dict)  # (measure, staff, voice) -> list[Event]
    bars: dict = field(default_factory=dict)   # measure -> right bar style

    transpose: Transpose | None = None

    slurs: list[Slur] = field(default_factory=list)

    clef_changes: dict = field(default_factory=dict)  # (measure, staff) -> new entry clef

    boundaries: dict = field(default_factory=dict)  # (measure, side) -> Boundary
    navigation: dict = field(default_factory=dict)  # measure -> navigation marks

    printed: dict = field(default_factory=dict)  # measure -> visible marks, including timed clefs

    lengths: dict = field(default_factory=dict)  # explicit partial measure lengths, in whole notes

    measure_repeats: set[tuple[int, int]] = field(default_factory=set)  # (measure, staff)

    multiple_rests: dict[tuple[int, int], int] = field(default_factory=dict)  # (first measure, staff) -> count
    key_changes: dict[tuple[int, Fraction], int] = field(default_factory=dict)

    def keys_by_measure(self):
        grouped = defaultdict(list)
        for (measure, onset), key in sorted(self.key_changes.items()):
            grouped[measure].append((onset, key))
        return grouped

    def multiple_rest_starts(self, measure):
        rests = [(s, self.multiple_rests[measure, s]) for s in range(1, len(self.clefs) + 1)
                 if (measure, s) in self.multiple_rests]
        if len(rests) == len(self.clefs) and len({count for _, count in rests}) == 1:
            return [(None, rests[0][1])]
        return rests

    def multiple_rest_bars(self):
        covered = set()
        for (start, staff), count in self.multiple_rests.items():
            require(start >= 1 and count >= 2 and 1 <= staff <= len(self.clefs),
                    "invalid multiple-rest start, count or staff")
            span = {(m, staff) for m in range(start, start + count)}
            require(covered.isdisjoint(span), "overlapping multiple rests")
            covered.update(span)
        return covered

    def lanes_by_measure(self):
        grouped = defaultdict(list)
        for (measure, staff, voice), events in sorted(self.lanes.items()):
            grouped[measure].append((staff, voice, events))
        return grouped


METER_VALUE = r"[1-9]\d*/(?:1|2|4|8|16|32|64|128)"
METER_CHANGE = re.compile(rf"m([1-9]\d*): time=({METER_VALUE})")
MEASURE_REPEAT = re.compile(r"(P[1-9]\d*) s([1-9]\d*) m([1-9]\d*): %")
MULTIPLE_REST = re.compile(r"(P[1-9]\d*)(?: s([1-9]\d*))? m([1-9]\d*): R([1-9]\d*)")


def meter_length(value):
    require(re.fullmatch(METER_VALUE, value), "unsupported meter")
    return Fraction(value)


def xml_meter(attr):
    return required(attr, "time/beats") + "/" + required(attr, "time/beat-type")


def add_meter(attr, value):
    beats, denom = value.split("/")
    time = add(attr, "time")
    add(time, "beats", beats)
    add(time, "beat-type", denom)


@dataclass
class Score:
    time: str
    parts: dict[str, Part]

    meter_changes: dict[int, str] = field(default_factory=dict)

    @property
    def length(self):
        return meter_length(self.time)

    def meter_at(self, measure):
        if not self.meter_changes:
            return self.time
        last = max((m for m in self.meter_changes if m <= measure), default=0)
        return self.meter_changes.get(last, self.time)

    def measure_length(self, measure):
        return meter_length(self.meter_at(measure))

    def validate(self):
        require(self.parts, "missing parts")
        count = None
        for index, (pid, part) in enumerate(self.parts.items(), 1):
            require(pid == f"P{index}", "part declarations must be numbered from P1 in order")
            require(part.name and all(32 <= ord(c) <= 0xD7FF or
                                      0xE000 <= ord(c) <= 0xFFFD or 0x10000 <= ord(c) <= 0x10FFFF
                                      for c in part.name), f"{pid}: invalid part name")
            require(-7 <= part.key <= 7 and part.clefs, f"{pid}: invalid key or staff count")
            require(all(re.fullmatch(CLEF, c) for c in part.clefs), f"{pid}: unsupported clef")
            occupied = {(m, staff) for m, staff, _ in part.lanes}
            resting = part.multiple_rest_bars()
            require(resting.isdisjoint(occupied | part.measure_repeats),
                    "multiple rest conflicts with a voice lane or measure repeat")
            require(not any(m in part.lengths for m, _ in resting), "multiple rest includes a partial measure")
            require(occupied.isdisjoint(part.measure_repeats), "measure repeat conflicts with a voice lane")
            present = occupied | part.measure_repeats | resting
            for m, staff in part.measure_repeats:
                require(1 <= staff <= len(part.clefs), "measure repeat outside staff range")
                if m > 1:
                    require((m-1, staff) in present,
                            "measure repeat has no preceding staff content")
                    require(part.lengths.get(m, self.measure_length(m)) ==
                            part.lengths.get(m-1, self.measure_length(m-1)), "measure repeat lengths differ")
            measures = sorted({m for m, _ in present})
            require(measures and all(m == i for i, m in enumerate(measures, 1)), f"{pid}: missing measure")
            require(count in (None, len(measures)), "parts have different measure counts")
            if count is None:
                meter_length(self.time)
                previous = self.time
                for bar, value in sorted(self.meter_changes.items()):
                    require(2 <= bar <= len(measures) and value != previous, "redundant or misplaced meter change")
                    meter_length(value)
                    previous = value
            count = len(measures)
            require(all(m in measures and 0 < length < self.measure_length(m) for m, length in part.lengths.items()),
                    "invalid partial measure length")
            require(part.lengths == self.parts["P1"].lengths, "parts have different measure lengths")
            previous_key = part.key
            for (m, onset), key in sorted(part.key_changes.items()):
                require(m in measures and (m > 1 or onset > 0)
                        and 0 <= onset < part.lengths.get(m, self.measure_length(m)),
                        "key change outside measure")
                require(-7 <= key <= 7 and key != previous_key, "invalid or redundant key change")
                previous_key = key
            validate_hairpins(part)
            require(set(part.bars) <= set(measures) and all(style in BAR for style in part.bars.values()), f"{pid}: invalid barline")
            for (m, side), edge in part.boundaries.items():
                require(m in measures and (side != "right" or m not in part.bars), "invalid or duplicate boundary")
                edge.validate(side)
            for m, marks in part.navigation.items():
                require(m in measures, "navigation outside score")
                for mark in marks:
                    mark.validate(part, part.lengths.get(m, self.measure_length(m)))
            active_clefs = list(part.clefs)
            changes = []
            for (m, staff), value in part.clef_changes.items():
                require(2 <= m <= count, "entry clef outside measure")
                changes.append((m, Fraction(0), staff, value))
            for m, marks in part.printed.items():
                require(
                    m in measures and len(set(marks)) == len(marks), "duplicate or misplaced printed mark"
                )
                anchors = [(x.kind, x.staff, x.voice, x.onset, x.member) for x in marks if x.kind in NOTE_APPEARANCE]
                require(len(anchors) == len(set(anchors)), "conflicting note appearance")
                verses = [(x.staff, x.voice, x.member, x.onset, dict(x.style).get("verse", "1"))
                          for x in marks if x.kind == "lyric"]
                require(len(verses) == len(set(verses)), "duplicate lyric verse on note")
                for mark in marks:
                    mark.validate(part, m, part.lengths.get(m, self.measure_length(m)))
                    if mark.kind == "clef":
                        require(
                            any(
                                e.onset == mark.onset
                                for (mm, ss, _), lane in part.lanes.items()
                                if (mm, ss) == (m, mark.staff)
                                for e in lane
                            ),
                            "mid-clef requires an event at its position",
                        )
                        changes.append((m, mark.onset, mark.staff, mark.value))
            require(len({(m, t, s) for m, t, s, _ in changes}) == len(changes), "conflicting clefs")
            for m, t, staff, value in sorted(changes):
                require(
                    1 <= staff <= len(active_clefs)
                    and re.fullmatch(CLEF, value)
                    and active_clefs[staff - 1] != value,
                    "invalid or redundant clef change",
                )
                if t:
                    require(
                        active_clefs[staff - 1][2:] == value[2:],
                        "mid-measure octave suffix change outside profile",
                    )
                active_clefs[staff-1]=value
            seen_slurs = set()
            for span in part.slurs:
                key = (span.staff, span.voice, span.start, span.end)
                require(key not in seen_slurs and span.start < span.end, "duplicate or backwards slur")
                seen_slurs.add(key)
                require(span.placement in ("", "above", "below"), "invalid slur placement")
                for m, n in (span.start, span.end):
                    lane = part.lanes.get((m, span.staff, span.voice), ())
                    require(1 <= n <= len(lane) and lane[n-1].pitches, "slur endpoint needs a pitched event")
            if len(part.slurs) > 16:
                slur_endpoints(part)  # check simultaneous XML numbering capacity
            groups = defaultdict(set)
            for (m, staff, voice), events in sorted(part.lanes.items()):
                label = f"{pid} s{staff} v{voice} m{m}"
                require(1 <= staff <= len(part.clefs) and voice > 0, f"{label}: invalid lane")
                end = 0
                open_beams = set()
                for event in events:
                    require(not open_beams or event.onset == end, f"{label}: gap in beam")
                    require(event.onset >= end and event.duration > 0, f"{label}: overlapping or empty event")
                    end = event.onset + event.duration
                    require(end <= part.lengths.get(m, self.measure_length(m)), f"{label}: event beyond bar")
                    active = groups[staff, voice]
                    for mark in event.tuplets:
                        if mark.kind == "start":
                            require(mark.number not in active, f"{label}: duplicate tuplet start")
                            active.add(mark.number)
                        else:
                            require(mark.number in active, f"{label}: unmatched tuplet stop")
                            active.remove(mark.number)
                    for grace in event.graces:
                        require(event.pitches and PITCH.fullmatch(grace.pitch) and "~" not in grace.pitch and
                                grace.written in DURATIONS and grace.stem in ("", "up", "down", "none") and
                                all(mark in BEAMS for mark in grace.beams), "invalid grace or missing principal pitch")
                    last_member = 1
                    for ornament in event.ornaments:
                        require(last_member <= ornament.member <= len(event.pitches), "invalid ornament chord member")
                        require(re.fullmatch(ORNAMENT_TYPE, ornament.kind) and ornament.side in ("", "above", "below"),
                                "invalid ornament")
                        last_member = ornament.member
                    if event.timing:
                        require(event.timing.actual > 0 and event.timing.normal > 0 and
                                (event.timing.unit is None or event.timing.unit in DURATIONS),
                                f"{label}: invalid time modification")
                    if event.full_rest:
                        require(not event.timing and not event.tuplets, f"{label}: tuplet on measure rest")
                        require(event.duration == part.lengths.get(m, self.measure_length(m)) and not event.pitches, f"{label}: invalid measure rest")
                    else:
                        require(event.written in DURATIONS, f"{label}: unsupported written duration")
                    require(not event.stem or event.pitches, f"{label}: stem on rest")
                    if event.beams or open_beams:
                        require(not event.full_rest, f"{label}: beam on measure rest")
                        if not event.pitches and not event.beams:
                            continue  # Some exporters leave the enclosed rest unmarked.
                        denominator = BASE[DURATIONS[event.written][0]]
                        require(len(event.beams) <= denominator.bit_length() - 3, f"{label}: too many beam levels")
                        incoming = {i for i, mark in enumerate(event.beams) if mark in "ce"}
                        require(incoming == open_beams, f"{label}: unmatched beam endpoint")
                        require(not event.beams or event.beams[0] in "bce", f"{label}: isolated primary hook")
                        open_beams = {i for i, mark in enumerate(event.beams) if mark in "bc"}
                require(not open_beams, f"{label}: unclosed beam")
            require(not any(groups.values()), f"{pid}: unclosed tuplet")
        return count


def canonical_tuplets(score):
    """Assign graphical IDs by lane and lifespan; source XML number values are arbitrary."""
    for part in score.parts.values():
        lanes = defaultdict(dict)
        for (_, staff, voice), events in sorted(part.lanes.items()):
            active = lanes[staff, voice]
            for i, event in enumerate(events):
                timing = event.timing
                if timing and timing.unit == event.written:
                    timing = replace(timing, unit=None)
                if not event.tuplets and timing is event.timing:
                    continue
                marks = []
                for mark in event.tuplets:
                    if mark.kind == "start":
                        require(mark.number not in active, "duplicate tuplet start")
                        level = 1
                        while level in active.values():
                            level += 1
                        active[mark.number] = level
                    else:
                        require(mark.number in active, "unmatched tuplet stop")
                        level = active.pop(mark.number)
                    marks.append(replace(mark, number=level))
                events[i] = replace(event, timing=timing, tuplets=tuple(marks))
    return score


def ratio(value):
    return f"{value.numerator}/{value.denominator}"


def read_lanes(source):
    lines = [line.strip() for line in source.splitlines() if line.strip()]
    header = re.fullmatch(r"scorelanes 0\.([1-9][0-9]*)", lines[0]) if lines else None
    require(header and len(lines) >= 3 and lines[1].startswith("time="), "expected ScoreLanes version and time header")
    version = int(header[1])
    require(version <= LATEST_MINOR, f"ScoreLanes 0.{version} is newer than this converter ({__version__})")
    score = Score(lines[1][5:], {})
    # Resolve rests even when a noncanonical exchange file declares a change later.
    for line in lines[2:]:
        if change := METER_CHANGE.fullmatch(line):
            m = int(change[1])
            require(version >= 12 and m not in score.meter_changes, "duplicate meter change or unsupported profile")
            score.meter_changes[m] = change[2]
    for index, line in enumerate(lines[2:], 3):
        if METER_CHANGE.fullmatch(line):
            continue
        try:
            if match := PART.fullmatch(line):
                pid, name, key, clefs, steps, chromatic, octaves = match.groups()
                values = tuple(clefs.split(","))
                require(version >= 3 or (chromatic is None and all(len(c) == 2 for c in values)),
                        "octave clefs and transposition require ScoreLanes 0.3")
                transpose = None if chromatic is None else Transpose(
                    None if steps == "_" else int(steps), int(chromatic), int(octaves or 0))
                require(pid not in score.parts, "duplicate part")
                score.parts[pid] = Part(json.loads(name), int(key), values, transpose=transpose)
                continue
            if match := KEY_CHANGE.fullmatch(line):
                pid, measure, onset, value = match.groups()
                require(version >= 15 and pid in score.parts, "key changes require a declared part and ScoreLanes 0.15")
                position = int(measure), Fraction(onset or 0)
                require(position not in score.parts[pid].key_changes, "duplicate key change")
                score.parts[pid].key_changes[position] = int(value)
                continue
            if match := re.fullmatch(r"(P[1-9]\d*) m([1-9]\d*): ((?:left|right)=.+)", line):
                pid, m, body = match.groups()
                edge = EDGE.fullmatch(body)
                require(edge and pid in score.parts and version >= 8, "invalid boundary or profile")
                side, repeat, times, style, ending, number = edge.groups()
                key = (int(m), side)
                require(key not in score.parts[pid].boundaries, "duplicate boundary")
                score.parts[pid].boundaries[key] = Boundary("" if repeat == "edge" else repeat, times or "", style or "", ending or "", number or "")
                continue
            if match := re.fullmatch(r"(P[1-9]\d*) m([1-9]\d*): length=(\d+/[1-9]\d*)", line):
                pid, m, length = match.groups()
                require(version >= 11 and pid in score.parts, "invalid length profile")
                require(int(m) not in score.parts[pid].lengths, "duplicate measure length")
                score.parts[pid].lengths[int(m)] = Fraction(length)
                continue
            if match := PRINT_LINE.fullmatch(line):
                pid, staff, m, kind, onset, value, voice, member, side, style, caption = match.groups()
                if kind != "nav":
                    require(version >= 9 and pid in score.parts, "invalid printed profile")
                    require(kind not in NOTE_APPEARANCE or version >= 10, "note appearance requires 0.10")
                    require(kind not in {"lyric", "hairpin"} or version >= 11, "invalid lyric or hairpin profile")
                    mark = PrintedMark(
                        Fraction(onset),
                        int(staff),
                        kind,
                        json.loads(value),
                        side or "",
                        int(voice or 0),
                        int(member or 0),
                        tuple(sorted(tuple(pair.split("=")) for pair in style.split())),
                        json.loads(caption) if caption else "",
                    )
                    score.parts[pid].printed.setdefault(int(m), []).append(mark)
                    continue
            if match := NAV.fullmatch(line):
                pid, staff, m, onset, sign, side, options = match.groups()
                require("P" + pid in score.parts and version >= 8, "invalid navigation profile")
                words = sign.startswith('"')
                sound = tuple(sorted(tuple(item.split("=", 1)) for item in options.split()))
                mark = Navigation(Fraction(onset), int(staff), "words" if words else sign, json.loads(sign) if words else "", side or "", sound)
                score.parts["P" + pid].navigation.setdefault(int(m), []).append(mark)
                continue
            if match := MEASURE_REPEAT.fullmatch(line):
                pid, staff, m = match.groups()
                require(version >= 13 and pid in score.parts, "measure repeat requires a declared part and 0.13")
                key = (int(m), int(staff))
                require(key not in score.parts[pid].measure_repeats, "duplicate measure repeat")
                score.parts[pid].measure_repeats.add(key)
                continue
            if match := MULTIPLE_REST.fullmatch(line):
                pid, staff, m, count = match.groups()
                require(version >= 14 and pid in score.parts, "multiple rest requires a declared part and 0.14")
                part = score.parts[pid]
                staves = range(1, len(part.clefs) + 1) if staff is None else (int(staff),)
                for s in staves:
                    key = (int(m), s)
                    require(key not in part.multiple_rests, "duplicate multiple rest")
                    part.multiple_rests[key] = int(count)
                continue
            if match := CLEF_CHANGE.fullmatch(line):
                pid, staff, measure, value = match.groups()
                require(version >= 6 and pid in score.parts, "clef changes require a declared part and ScoreLanes 0.6")
                key = (int(measure), int(staff))
                require(key not in score.parts[pid].clef_changes, "duplicate clef change")
                score.parts[pid].clef_changes[key] = value
                continue
            if match := re.fullmatch(r"(P[1-9]\d*) m([1-9]\d*): bar=([a-z-]+)", line):
                pid, m, style = match.groups()
                require(style in BAR and (style not in SPECIAL_BARS or version >= 10), "unsupported bar style for this profile")
                require(pid in score.parts and int(m) not in score.parts[pid].bars, "unknown part or duplicate barline")
                score.parts[pid].bars[int(m)] = style
                continue
            if match := re.fullmatch(r"(P[1-9]\d*) s([1-9]\d*) v([1-9]\d*) slur=([1-9]\d*)\.([1-9]\d*)-([1-9]\d*)\.([1-9]\d*)(?: (above|below))?", line):
                pid, staff, voice, a, i, b, j, side = match.groups()
                require(version >= 5 and pid in score.parts, "slurs require a declared part and ScoreLanes 0.5")
                score.parts[pid].slurs.append(Slur(int(staff), int(voice), (int(a), int(i)), (int(b), int(j)), side or ""))
                continue
            match = LANE.fullmatch(line)
            require(match, "expected part, lane or barline")
            pid, staff, voice, m, body = match.groups()
            key = (int(m), int(staff), int(voice))
            require(pid in score.parts and key not in score.parts[pid].lanes, "unknown part or duplicate lane")
            events = []
            cursor = Fraction(0)
            pos = 0
            while pos < len(body):
                if match := re.compile(r"@(\d+/\d+) +").match(body, pos):
                    onset = Fraction(match[1])
                    require(onset >= cursor, "offset moves backwards")
                    pos = match.end()
                else:
                    onset = cursor
                graces = []
                while grace := GRACE.match(body, pos):
                    require(version >= 8, "grace requires 0.8")
                    pitch, dur, slash, stem, beams = grace.groups()
                    graces.append(Grace(pitch, Fraction(dur), bool(slash), stem or "", beams or ""))
                    pos = grace.end()
                if body[pos:pos + 1] == "R":
                    event = Event(onset, score.parts[pid].lengths.get(int(m), score.measure_length(int(m))), full_rest=True)
                    pos += 1
                else:
                    match = EVENT.match(body, pos)
                    require(match, f"invalid event near {body[pos:]!r}")
                    head, dur, actual, normal, unit, stem, beams, marks, ornaments, tie = match.groups()
                    require(not ornaments or version >= 7, "ornaments require ScoreLanes 0.7")
                    require(not (actual or marks) or version >= 4, "tuplets require ScoreLanes 0.4")
                    timing = TimeModification(int(actual), int(normal), Fraction(unit) if unit else None) if actual else None
                    duration = Fraction(dur) * (timing.scale if timing else 1)
                    require(not beams or lines[0] != "scorelanes 0.1", "beams require ScoreLanes 0.2")
                    if head.startswith("("):
                        pitches = head[1:-1].split()
                        require(len(pitches) >= 2 and not tie, "write chord ties on individual pitches")
                    elif head == "r":
                        require(not tie, "tie on rest")
                        pitches = []
                    else:
                        pitches = [head + tie]
                    require(all(PITCH.fullmatch(p) for p in pitches), "unsupported pitch")
                    event = Event(onset, duration, tuple(pitches), stem or "", beams=beams or "",
                                  timing=timing, tuplets=read_marks(marks), ornaments=read_ornaments(ornaments))
                    pos = match.end()
                events.append(replace(event, graces=tuple(graces)) if graces else event)
                cursor = onset + event.duration
                require(pos == len(body) or body[pos] == " ", "missing event separator")
                while pos < len(body) and body[pos] == " ":
                    pos += 1
            score.parts[pid].lanes[key] = events
        except (ValueError, ZeroDivisionError) as exc:
            raise FormatError(f"line {index}: {exc}") from exc
    for part in score.parts.values():
        part.slurs.sort()
        for marks in [*part.navigation.values(), *part.printed.values()]:
            marks.sort()
    canonical_tuplets(score)
    score.validate()
    require(version >= 15 or not requires_015(score), "beamed rests require ScoreLanes 0.15")
    canonical_rest_beams(score)
    return score


def has_beamed_rest(part):
    for lane in part.lanes.values():
        beamed = False
        for event in lane:
            if not event.pitches and (beamed or event.beams):
                return True
            beamed = bool(event.beams and event.beams[0] in "bc")
    return False


def requires_015(score):
    return any(part.key_changes or has_beamed_rest(part) for part in score.parts.values())


def canonical_rest_beams(score):
    """Spell a continuous beam over a rest explicitly when its duration permits."""
    for part in score.parts.values():
        for lane in part.lanes.values():
            current = set()
            for i, event in enumerate(lane):
                if not event.pitches and not event.beams and current:
                    denominator = BASE[DURATIONS[event.written][0]]
                    width = len(current)
                    if current == set(range(width)) and width <= denominator.bit_length() - 3:
                        lane[i] = replace(event, beams="c" * width)
                    continue
                current = {level for level, mark in enumerate(event.beams) if mark in "bc"}


def requires_011(score):
    return any(p.lengths or any(mark.kind in {"lyric", "hairpin"} for marks in p.printed.values() for mark in marks)
               for p in score.parts.values())


def requires_010(score):
    return any(style in SPECIAL_BARS for p in score.parts.values() for style in p.bars.values()) or any(
        mark.kind in NOTE_APPEARANCE for p in score.parts.values() for marks in p.printed.values() for mark in marks
    )


def has_navigation_or_grace(score):
    return any(p.boundaries or p.navigation or any(e.graces for lane in p.lanes.values() for e in lane)
               for p in score.parts.values())


def write_lanes(score):
    count = score.validate()
    beamed = any(e.beams for p in score.parts.values() for lane in p.lanes.values() for e in lane)
    extended = any(p.transpose is not None or any(len(c) > 2 for c in p.clefs) for p in score.parts.values())
    tuplets = any(e.timing or e.tuplets for p in score.parts.values() for lane in p.lanes.values() for e in lane)
    version = "0.5" if any(p.slurs for p in score.parts.values()) else "0.4" if tuplets else "0.3" if extended else "0.2" if beamed else "0.1"
    if any(p.clef_changes for p in score.parts.values()):
        version = "0.6"
    if any(e.ornaments for p in score.parts.values() for lane in p.lanes.values() for e in lane):
        version = "0.7"
    if has_navigation_or_grace(score):
        version = "0.8"
    if any(p.printed for p in score.parts.values()):
        version = "0.9"
    if requires_010(score):
        version = "0.10"
    if requires_011(score):
        version = "0.11"
    if score.meter_changes:
        version = "0.12"
    if any(p.measure_repeats for p in score.parts.values()):
        version = "0.13"
    if any(p.multiple_rests for p in score.parts.values()):
        version = "0.14"
    if requires_015(score):
        version = "0.15"
    lines = [f"scorelanes {version}", f"time={score.time}"]
    for pid, p in score.parts.items():
        interval = f" transpose={p.transpose.text()}" if p.transpose is not None else ""
        lines.append(f"{pid} {json.dumps(p.name, ensure_ascii=False)} key={p.key} clefs={','.join(p.clefs)}{interval}")
    grouped = {pid: p.lanes_by_measure() for pid, p in score.parts.items()}
    keys = {pid: part.keys_by_measure() for pid, part in score.parts.items()}
    for m in range(1, count + 1):
        if m in score.meter_changes:
            lines.append(f"m{m}: time={score.meter_changes[m]}")
        for pid, p in score.parts.items():
            if m in p.lengths:
                lines.append(f"{pid} m{m}: length={ratio(p.lengths[m])}")
            for onset, key in keys[pid].get(m, ()):
                where = "@" + ratio(onset) if onset else ""
                lines.append(f"{pid} m{m}: key{where}={key}")
            for staff in range(1, len(p.clefs) + 1):
                if (m, staff) in p.clef_changes:
                    lines.append(f"{pid} s{staff} m{m}: clef={p.clef_changes[m, staff]}")
            for side in ("left", "right"):
                if edge := p.boundaries.get((m, side)):
                    lines.append(f"{pid} m{m}: {edge.text(side)}")
            for mark in sorted(p.printed.get(m, ())):
                lines.append(f"{pid} s{mark.staff} m{m}: {mark.text()}")
            for mark in sorted(p.navigation.get(m, ())):
                sign = json.dumps(mark.words, ensure_ascii=False) if mark.kind == "words" else mark.kind
                opts = [mark.side] if mark.side else []
                opts.extend(k + "=" + v for k, v in mark.sound)
                lines.append(" ".join([f"{pid} s{mark.staff} m{m}: nav@{ratio(mark.onset)}={sign}", *opts]))
            for staff in range(1, len(p.clefs) + 1):
                if (m, staff) in p.measure_repeats:
                    lines.append(f"{pid} s{staff} m{m}: %")
            for staff, rest_count in p.multiple_rest_starts(m):
                scope = f" s{staff}" if staff is not None else ""
                lines.append(f"{pid}{scope} m{m}: R{rest_count}")
            for staff, voice, events in grouped[pid][m]:
                tokens = []
                cursor = 0
                for e in events:
                    if e.onset != cursor:
                        tokens.append("@" + ratio(e.onset))
                    tokens.extend(g.text() for g in e.graces)
                    if e.full_rest:
                        tokens.append("R")
                    else:
                        tail = ""
                        if len(e.pitches) == 1:
                            head = e.pitches[0]
                            if head.endswith("~"):
                                head, tail = head[:-1], "~"
                        else:
                            head = "(" + " ".join(e.pitches) + ")" if e.pitches else "r"
                        stem = "{stem=" + e.stem + "}" if e.stem else ""
                        beams = "{beam=" + e.beams + "}" if e.beams else ""
                        timing = e.timing.text() if e.timing else ""
                        groups = "".join(mark.text() for mark in e.tuplets)
                        ornaments = "".join(mark.text() for mark in e.ornaments)
                        tokens.append(f"{head}={ratio(e.written)}{timing}{stem}{beams}{groups}{ornaments}{tail}")
                    cursor = e.onset + e.duration
                lines.append(f"{pid} s{staff} v{voice} m{m}: {' '.join(tokens)}")
            if m in p.bars:
                lines.append(f"{pid} m{m}: bar={p.bars[m]}")
    for pid, part in score.parts.items():
        for span in sorted(part.slurs):
            a, i = span.start
            b, j = span.end
            side = " " + span.placement if span.placement else ""
            lines.append(f"{pid} s{span.staff} v{span.voice} slur={a}.{i}-{b}.{j}{side}")
    return "\n".join(lines) + "\n"


def add(parent, tag, value=None, **attrs):
    child = ET.SubElement(parent, tag, attrs)
    if value is not None:
        child.text = str(value)
    return child


def add_clef(attr, staff, value):
    node = add(attr, "clef", number=str(staff))
    add(node, "sign", value[0])
    add(node, "line", value[1])
    if len(value) > 2:
        add(node, "clef-octave-change", int(value[2:]))


def write_boundary(measure, side, edge):
    line = add(measure, "barline", location=side)
    if edge.style:
        add(line, "bar-style", edge.style)
    if edge.ending:
        add(line, "ending", type=edge.ending, number=edge.number)
    if edge.repeat:
        add(line, "repeat", direction="forward" if side == "left" else "backward",
            **({"times": edge.times} if edge.times else {}))


def expand_multiple_rest_lanes(score, part):
    if not part.multiple_rests:
        return part
    lanes = part.lanes.copy()
    for m, staff in part.multiple_rest_bars():
        lanes[m, staff, 1] = [Event(Fraction(), score.measure_length(m), full_rest=True)]
    return replace(part, lanes=lanes)


def expand_repeat_lanes(score, part, pid, previous_score):
    lanes = part.lanes.copy()
    grouped = part.lanes_by_measure()
    for m, staff in sorted(part.measure_repeats):
        if m == 1:
            require(previous_score is not None and pid in previous_score.parts,
                    f"{pid} s{staff}: opening measure repeat needs previous score context")
            last = previous_score.validate()
            previous = expand_multiple_rest_lanes(previous_score, previous_score.parts[pid])
            require(previous.lengths.get(last, previous_score.measure_length(last)) ==
                    part.lengths.get(1, score.measure_length(1)), "measure repeat lengths differ")
            while (last, staff) in previous.measure_repeats:
                last -= 1
            source = previous.lanes_by_measure()[last]
        else:
            source = grouped[m-1]
        voices = [(s, v, events) for s, v, events in source if s == staff and events]
        require(voices, f"{pid} s{staff} m{m}: missing music for measure repeat")
        for _, voice, events in voices:
            copied = [replace(e, tuplets=()) for e in events]
            lanes[m, staff, voice] = copied
            grouped[m].append((staff, voice, copied))
    return replace(part, lanes=lanes)


def write_timed_key(measure, divisions, cursor, onset, key):
    diff = onset - cursor
    if diff:
        add(add(measure, "forward" if diff > 0 else "backup"), "duration", int(abs(diff) * 4 * divisions))
    add(add(add(measure, "attributes"), "key"), "fifths", key)


def write_xml(score, *, previous_score=None):
    count = score.validate()
    root = ET.Element("score-partwise", version="4.0")
    listing = add(root, "part-list")
    for pid, p in score.parts.items():
        add(add(listing, "score-part", id=pid), "part-name", p.name)
    for pid, p in score.parts.items():
        part = add(root, "part", id=pid)
        p = expand_multiple_rest_lanes(score, p)
        if p.measure_repeats:
            p = expand_repeat_lanes(score, p, pid, previous_score)
        divisions = 1
        for events in p.lanes.values():
            for e in events:
                divisions = lcm(divisions, (4 * e.onset).denominator, (4 * e.duration).denominator)
        for marks in [*p.navigation.values(), *p.printed.values()]:
            for mark in marks:
                divisions = lcm(divisions, (4 * mark.onset).denominator)
        for length in p.lengths.values():
            divisions = lcm(divisions, (4 * length).denominator)
        for _, onset in p.key_changes:
            divisions = lcm(divisions, (4 * onset).denominator)
        endpoints = slur_endpoints(p)
        grouped = p.lanes_by_measure()
        keys = p.keys_by_measure()
        for m in range(1, count + 1):
            measure = add(part, "measure", number=str(m))
            if m in p.lengths:
                measure.set("implicit", "yes")
            if m == 1:
                attr = add(measure, "attributes")
                add(attr, "divisions", divisions)
                add(add(attr, "key"), "fifths", p.key)
                add_meter(attr, score.time)
                add(attr, "staves", len(p.clefs))
                for staff, clef in enumerate(p.clefs, 1):
                    add_clef(attr, staff, clef)
                if p.transpose is not None:
                    interval = add(attr, "transpose")
                    if p.transpose.diatonic is not None:
                        add(interval, "diatonic", p.transpose.diatonic)
                    add(interval, "chromatic", p.transpose.chromatic)
                    if p.transpose.octaves:
                        add(interval, "octave-change", p.transpose.octaves)
            else:
                changed = [(staff, p.clef_changes[m, staff]) for staff in range(1, len(p.clefs) + 1)
                           if (m, staff) in p.clef_changes]
                if changed or m in score.meter_changes or (m, 0) in p.key_changes:
                    attr = add(measure, "attributes")
                    if (m, 0) in p.key_changes:
                        add(add(attr, "key"), "fifths", p.key_changes[m, 0])
                    if m in score.meter_changes:
                        add_meter(attr, score.meter_changes[m])
                    for staff, value in changed:
                        add_clef(attr, staff, value)
            for staff in range(1, len(p.clefs) + 1):
                repeated = (m, staff) in p.measure_repeats
                if repeated != ((m-1, staff) in p.measure_repeats):
                    attr = measure.find("attributes")
                    if attr is None:
                        attr = add(measure, "attributes")
                    style = add(attr, "measure-style", number=str(staff))
                    add(style, "measure-repeat", "1" if repeated else None, type="start" if repeated else "stop")
            for staff, rest_count in p.multiple_rest_starts(m):
                attr = measure.find("attributes")
                if attr is None:
                    attr = add(measure, "attributes")
                scope = {} if staff is None else {"number": str(staff)}
                add(add(attr, "measure-style", **scope), "multiple-rest", rest_count)
            if edge := p.boundaries.get((m, "left")):
                write_boundary(measure, "left", edge)
            for mark in sorted(p.navigation.get(m, ())):
                ticks = int(mark.onset * 4 * divisions)
                if ticks:
                    add(add(measure, "forward"), "duration", ticks)
                direction = add(measure, "direction", **({"placement": mark.side} if mark.side else {}))
                add(add(direction, "direction-type"), mark.kind, mark.words or None)
                if mark.staff != 1:
                    add(direction, "staff", mark.staff)
                if mark.sound:
                    add(direction, "sound", **dict(mark.sound))
                if ticks:
                    add(add(measure, "backup"), "duration", ticks)
            cursor = 0
            timed_keys = iter((onset, key) for onset, key in keys.get(m, ()) if onset)
            next_key = next(timed_keys, None)
            for staff, voice, events in grouped[m]:
                for ordinal, e in enumerate(events, 1):
                    while next_key is not None and next_key[0] <= e.onset:
                        write_timed_key(measure, divisions, cursor, *next_key)
                        cursor = next_key[0]
                        next_key = next(timed_keys, None)
                    diff = e.onset - cursor
                    if diff:
                        add(add(measure, "forward" if diff > 0 else "backup"), "duration", int(abs(diff) * 4 * divisions))
                    for grace in e.graces:
                        note = add(measure, "note")
                        add(note, "grace", **({"slash": "yes"} if grace.slash else {}))
                        _, step, alter, octave, _ = PITCH.fullmatch(grace.pitch).groups()
                        pitch = add(note, "pitch")
                        add(pitch, "step", step)
                        if alter:
                            add(pitch, "alter", len(alter) * (1 if alter[0] == "#" else -1))
                        add(pitch, "octave", octave)
                        add(note, "voice", voice)
                        unit, dots = DURATIONS[grace.written]
                        add(note, "type", unit)
                        for _ in range(dots):
                            add(note, "dot")
                        if grace.stem:
                            add(note, "stem", grace.stem)
                        add(note, "staff", staff)
                        for level, beam in enumerate(grace.beams, 1):
                            add(note, "beam", BEAMS[beam], number=str(level))
                    for i, spelling in enumerate(e.pitches or ("",)):
                        note = add(measure, "note")
                        ties = []
                        if spelling:
                            incoming, step, alter, octave, outgoing = PITCH.fullmatch(spelling).groups()
                            if i:
                                add(note, "chord")
                            pitch = add(note, "pitch")
                            add(pitch, "step", step)
                            if alter:
                                add(pitch, "alter", len(alter) * (1 if alter[0] == "#" else -1))
                            add(pitch, "octave", octave)
                            ties = (["stop"] if incoming else []) + (["start"] if outgoing else [])
                        else:
                            add(note, "rest", **({"measure": "yes"} if e.full_rest else {}))
                        add(note, "duration", int(e.duration * 4 * divisions))
                        for kind in ties:
                            add(note, "tie", type=kind)
                        add(note, "voice", voice)
                        if not e.full_rest:
                            name, dots = DURATIONS[e.written]
                            add(note, "type", name)
                            for _ in range(dots):
                                add(note, "dot")
                        if e.timing:
                            mod = add(note, "time-modification")
                            add(mod, "actual-notes", e.timing.actual)
                            add(mod, "normal-notes", e.timing.normal)
                            if e.timing.unit is not None:
                                write_unit(mod, "normal", e.timing.unit)
                        if e.stem:
                            add(note, "stem", e.stem)
                        add(note, "staff", staff)
                        if i == 0:
                            for level, mark in enumerate(e.beams, 1):
                                add(note, "beam", BEAMS[mark], number=str(level))
                        slurs = endpoints.get((m, staff, voice, ordinal), ()) if i == 0 else ()
                        ornaments = [mark for mark in e.ornaments if mark.member == i + 1]
                        if ties or slurs or ornaments or (i == 0 and e.tuplets):
                            marks = add(note, "notations")
                            for kind in ties:
                                add(marks, "tied", type=kind)
                            for attrs in slurs:
                                add(marks, "slur", **attrs)
                            if i == 0:
                                for mark in e.tuplets:
                                    write_mark(marks, mark)
                            if ornaments:
                                group = add(marks, "ornaments")
                                for ornament in ornaments:
                                    attrs = {"placement": ornament.side} if ornament.side else {}
                                    if ornament.kind.startswith("tremolo"):
                                        add(group, "tremolo", ornament.kind[-1], type="single", **attrs)
                                    else:
                                        add(group, ornament.kind, **attrs)
                    cursor = e.onset + e.duration
            while next_key is not None:
                write_timed_key(measure, divisions, cursor, *next_key)
                cursor = next_key[0]
                next_key = next(timed_keys, None)
            if m in p.lengths and max(e.onset + e.duration for _, _, events in grouped[m] for e in events) < p.lengths[m]:
                add(add(measure, "forward"), "duration", int((p.lengths[m] - cursor) * 4 * divisions))
            if edge := p.boundaries.get((m, "right")):
                write_boundary(measure, "right", edge)
            if m in p.bars:
                add(add(measure, "barline", location="right"), "bar-style", BAR[p.bars[m]])
            if m in p.printed:
                emit_printed(measure, p.printed[m], divisions)
    return root


# Allowed children and attributes. A trailing '*' means a child may repeat.
# Everything else is reported, including layout attributes the draft cannot retain.
XML_SHAPES = {
    "score-partwise": ("part-list part*", "version"),
    "part-list": ("score-part*", ""), "score-part": ("part-name", "id"),
    "part": ("measure*", "id"), "measure": ("attributes* note* backup* forward* barline* direction*", "number implicit"),
    "attributes": ("divisions key time staves clef* transpose measure-style*", ""), "key": ("fifths mode", ""),
    "measure-style": ("measure-repeat multiple-rest", "number"),
    "time": ("beats beat-type", ""), "clef": ("sign line clef-octave-change", "number"),
    "transpose": ("diatonic chromatic octave-change", ""),
    "note": ("grace chord pitch rest duration tie* voice type dot* time-modification stem staff beam* notations", ""),
    "pitch": ("step alter octave", ""), "rest": ("", "measure"), "tie": ("", "type"),
    "notations": ("tied* slur* tuplet* ornaments", ""), "slur": ("", "type number placement"),
    "ornaments": (" ".join(k + "*" for k in (*ORNAMENT_NAMES, "tremolo")), ""),
    **{k: ("", "placement") for k in ORNAMENT_NAMES},
    "time-modification": ("actual-notes normal-notes normal-type normal-dot*", ""),
    "tuplet": ("tuplet-actual tuplet-normal", "type number " + " ".join(TUPLET_STYLE)),
    "tuplet-actual": ("tuplet-number tuplet-type tuplet-dot*", ""),
    "tuplet-normal": ("tuplet-number tuplet-type tuplet-dot*", ""), "tied": ("", "type"),
    "forward": ("duration", ""), "backup": ("duration", ""),
    "barline": ("bar-style repeat ending", "location"),
    "repeat": ("", "direction times"), "ending": ("", "number type"), "grace": ("", "slash"),
    "direction": ("direction-type offset staff sound", "placement"), "direction-type": ("words segno coda", ""),
    "sound": ("", " ".join(sorted(NAV_SOUND))),
}
TEXT_TAGS = set("offset words actual-notes normal-notes normal-type tuplet-type tuplet-number part-name divisions fifths mode beats beat-type staves sign line step alter octave duration voice type stem staff bar-style diatonic chromatic octave-change clef-octave-change".split())


def check_shape(node):
    if node.tag == "multiple-rest":
        require(set(node.attrib) <= {"use-symbols"} and not len(node)
                and node.get("use-symbols", "no") == "no"
                and re.fullmatch(r"[1-9]\d*", (node.text or "").strip()),
                "expected a numbered multiple-rest bar")
        return
    if node.tag == "measure-repeat":
        value = (node.text or "").strip()
        require(set(node.attrib) <= {"type", "slashes"} and not len(node)
                and node.get("slashes", "1") == "1"
                and ((node.get("type") == "start" and value == "1")
                     or (node.get("type") == "stop" and (not value or re.fullmatch(r"[1-9]\d*", value)))),
                "expected a single-slash, one-measure repeat")
        return
    if node.tag == "tremolo":
        require(set(node.attrib) <= {"type", "placement"} and not len(node)
                and node.get("type", "single") == "single" and node.text in ("1", "2", "3", "4"),
                "unsupported tremolo type or strokes")
        return
    if node.tag == "beam":
        require(set(node.attrib) <= {"number"} and not len(node), "unsupported markup on <beam>")
        require(node.text in BEAMS.values(), "unsupported beam value")
        return
    if node.tag in TEXT_TAGS:
        require(not node.attrib and not len(node), f"unsupported markup on <{node.tag}>")
        return
    allowed, attrs = XML_SHAPES.get(node.tag, ("", ""))
    require(set(node.attrib) <= set(attrs.split()), f"unsupported attribute on <{node.tag}>")
    require(not (node.text or "").strip(), f"unexpected text in <{node.tag}>")
    fields = allowed.split()
    seen = set()
    for child in node:
        require(child.tag + "*" in fields or (child.tag in fields and child.tag not in seen),
                f"unsupported or duplicate <{child.tag}> in <{node.tag}>")
        require(not (child.tail or "").strip(), f"unexpected text after <{child.tag}>")
        seen.add(child.tag)
        check_shape(child)


def required(node, tag):
    text = node.findtext(tag)
    require(text is not None and text != "", f"missing <{tag}> in <{node.tag}>")
    return text


def tie_types(nodes):
    kinds = [n.get("type") for n in nodes]
    require(len(set(kinds)) == len(kinds) and set(kinds) <= {"stop", "start"}, "unsupported tie")
    return set(kinds)


def read_unit(node, prefix):
    name = node.findtext(prefix + "-type")
    dots = len(node.findall(prefix + "-dot"))
    if name is None:
        require(not dots, f"{prefix}-dot without type")
        return None
    require(name in BASE and dots <= 2, f"unsupported {prefix} unit")
    return Fraction(2 ** (dots + 1) - 1, BASE[name] * 2 ** dots)


def write_unit(node, prefix, unit):
    name, dots = DURATIONS[unit]
    add(node, prefix + "-type", name)
    for _ in range(dots):
        add(node, prefix + "-dot")


def xml_mark(node):
    fields = {k: v for k, v in node.attrib.items() if k in TUPLET_STYLE}
    for side in node:
        count = side.findtext("tuplet-number", "_")
        unit = read_unit(side, "tuplet")
        fields[side.tag.removeprefix("tuplet-")] = count + ("@" + ratio(unit) if unit else "")
    return make_mark(node.get("type"), int(node.get("number", "1")), fields)


def write_mark(parent, mark):
    node = add(parent, "tuplet", type=mark.kind, number=str(mark.number))
    for key, value in mark.fields:
        if key in TUPLET_STYLE:
            node.set(key, value)
        else:
            side = add(node, "tuplet-" + key)
            count, _, unit = value.partition("@")
            if count != "_":
                add(side, "tuplet-number", count)
            if unit:
                write_unit(side, "tuplet", Fraction(unit))


def xml_event(note, onset, duration):
    pitch = note.find("pitch")
    rest = note.find("rest")
    require((pitch is None) != (rest is None), "expected one pitch or rest")
    require(rest is None or rest.get("measure", "no") in ("no", "yes"), "invalid measure rest")
    full_rest = rest is not None and rest.get("measure") == "yes"
    stem = note.findtext("stem", "")
    require(stem in ("", "up", "down", "none"), "unsupported stem")
    written = note.findtext("type")
    dots = len(note.findall("dot"))
    mod = note.find("time-modification")
    timing = None
    if mod is not None:
        actual = int(required(mod, "actual-notes"))
        normal = int(required(mod, "normal-notes"))
        require(actual > 0 and normal > 0, "nonpositive time modification")
        timing = TimeModification(actual, normal, read_unit(mod, "normal"))
    tuplets = tuple(xml_mark(n) for n in note.findall("notations/tuplet"))
    ornaments = ()
    group = note.find("notations/ornaments")
    if group is not None:
        require(pitch is not None and len(group), "ornaments need a pitched note and visible mark")
        ornaments = tuple(Ornament(1, mark.tag + mark.text if mark.tag == "tremolo" else mark.tag,
                                   mark.get("placement", "")) for mark in group)
    if full_rest:
        require(written in (None, "whole") and dots == 0, "unsupported displayed measure rest")
    else:
        require(DURATIONS.get(duration / timing.scale if timing else duration) == (written, dots), "written type/dots and duration must agree")
    ties = tie_types(note.findall("tie"))
    require(ties == tie_types(note.findall("notations/tied")), "sound and notation ties must agree")
    levels = {}
    for beam in note.findall("beam"):
        level = int(beam.get("number", "1"))
        require(level > 0 and level not in levels, "invalid or duplicate beam level")
        levels[level] = next(k for k, v in BEAMS.items() if v == beam.text)
    require(sorted(levels) == list(range(1, len(levels) + 1)), "non-contiguous beam levels")
    beams = "".join(levels[i] for i in sorted(levels))
    if rest is not None:
        require(not ties and note.find("chord") is None, "tied rest or rest in chord")
        return Event(onset, duration, stem=stem, full_rest=full_rest, beams=beams, timing=timing, tuplets=tuplets)
    alter = int(pitch.findtext("alter", "0"))
    require(-2 <= alter <= 2, "unsupported alteration")
    accidental = "#" * alter if alter > 0 else "b" * -alter
    spelling = ("~" if "stop" in ties else "") + required(pitch, "step") + accidental + required(pitch, "octave")
    spelling += "~" if "start" in ties else ""
    require(PITCH.fullmatch(spelling), "unsupported pitch")
    return Event(onset, duration, (spelling,), stem, beams=beams, timing=timing, tuplets=tuplets, ornaments=ornaments)


def read_clefs(attr):
    clefs = {}
    for clef in attr.findall("clef"):
        staff = int(clef.get("number", "1"))
        value = required(clef, "sign") + required(clef, "line")
        shift = int(clef.findtext("clef-octave-change", "0"))
        if shift:
            value += f"{shift:+d}"
        require(staff not in clefs and re.fullmatch(CLEF, value), "unsupported or duplicate clef")
        clefs[staff] = value
    return clefs


def read_measure_styles(measure, entries, active, part, m, last):
    changed = set()
    staff_count = len(part.clefs)
    for attr in measure.findall("attributes"):
        for style in attr.findall("measure-style"):
            require(attr in entries and len(style) == 1, "expected one measure style at measure entry")
            sign = style[0]
            staves = range(1, staff_count + 1) if "number" not in style.attrib else [int(style.get("number"))]
            for staff in staves:
                require(1 <= staff <= staff_count, "invalid measure-style staff")
                if sign.tag == "multiple-rest":
                    count = int(sign.text)
                    require(2 <= count <= last - m + 1 and (m, staff) not in part.multiple_rests,
                            "invalid or duplicate multiple-rest span")
                    part.multiple_rests[m, staff] = count
                    continue
                start = sign.get("type") == "start"
                require(staff not in changed and start != (staff in active), "invalid measure-repeat transition")
                changed.add(staff)
                if start:
                    active.add(staff)
                else:
                    active.remove(staff)


def hide_repeat_music(part):
    # Check playback before dropping any lane, including the middle of a repeated run.
    grouped = part.lanes_by_measure()
    def music(m, staff):
        return {voice: [(e.onset, e.duration, e.pitches, tuple((g.pitch, g.written) for g in e.graces),
                         tuple((o.kind, o.member) for o in e.ornaments)) for e in events]
                for s, voice, events in grouped[m] if s == staff}
    for m, staff in sorted(part.measure_repeats):
        current = music(m, staff)
        require(current and (m == 1 or current == music(m-1, staff)),
                f"s{staff} m{m}: expanded repeat music missing or different")
        for voice in current:
            del part.lanes[m, staff, voice]


def read_part(measures, name, score):
    require(measures, "part has no measures")
    first = measures[0].find("attributes")
    require(first is not None and measures[0][0] is first, "expected initial attributes")
    divisions = int(required(first, "divisions"))
    require(divisions > 0, "divisions must be positive")
    key = int(required(first, "key/fifths"))
    meter = xml_meter(first)
    meter_changes = {}
    require(not score.time or score.time == meter, "parts have different meters")
    score.time = meter
    clefs = read_clefs(first)
    nstaves = int(first.findtext("staves", "1"))
    require(clefs and len(clefs) == nstaves and sorted(clefs) == list(range(1, nstaves + 1)), "missing clef")
    part = Part(name, key, tuple(clefs[i] for i in sorted(clefs)))
    declared_keys = {}
    interval = first.find("transpose")
    if interval is not None:
        steps = interval.findtext("diatonic")
        chromatic = Fraction(required(interval, "chromatic"))
        require(chromatic.denominator == 1, "fractional transposition outside profile")
        part.transpose = Transpose(None if steps is None else int(steps), int(chromatic),
                                   int(interval.findtext("octave-change", "0")))
    slur_marks = []
    wedge_ids = defaultdict(list)
    active_repeats = set()
    for m, measure in enumerate(measures, 1):
        try:
            entries = set()
            seen_time = False
            for node in measure:
                if node.tag in {"note", "forward", "backup"}:
                    break
                if node.tag == "attributes":
                    entries.add(node)
                    if m > 1 and node.find("time") is not None:
                        require(not seen_time, "multiple time declarations at measure entry")
                        seen_time = True
                        value = xml_meter(node)
                        if value != meter:
                            meter_changes[m] = meter = value
            capacity = meter_length(meter)
            if "implicit" in measure.attrib:
                require(measure.get("implicit") in {"yes", "no"}, "invalid implicit flag")
                if measure.get("implicit") == "yes":
                    extent = Fraction()
                    for node, onset, _, unit in measure_positions(measure, divisions):
                        if node.tag == "forward" or node.tag == "note" and node.find("grace") is None:
                            extent = max(extent, onset + Fraction(int(required(node, "duration")), 4 * unit))
                    require(0 < extent < capacity, "implicit measure needs a short, measurable extent")
                    part.lengths[m] = extent
            if (
                measure.find("note/lyric") is not None
                or measure.find("direction") is not None
                or measure.find("note/type[@size]") is not None
                or measure.find("note/notehead") is not None
                or measure.find("note/notations/fermata") is not None
                or measure.find("note/notations/articulations") is not None
            ):
                for direction, onset, _, unit in measure_positions(measure, divisions):
                    if direction.tag == "direction":
                        for wedge in direction.findall("direction-type/wedge"):
                            point = onset + Fraction(int(direction.findtext("offset", "0")), 4 * unit)
                            wedge_ids[direction.findtext("staff", "1")].append(
                                (m, point, wedge.get("type") != "stop", wedge.get("number", "1")))
                printed = extract_printed(measure, divisions)
                if printed:
                    part.printed[m] = printed
            check_shape(measure)
            read_measure_styles(measure, entries, active_repeats, part, m, len(measures))
            part.measure_repeats.update((m, staff) for staff in active_repeats)
            require(measure.get("number") == str(m), "expected sequential measure number from 1")
            cursor = Fraction(0)
            previous_lane = None
            pending = []
            grace_lane = None
            for node in measure:
                require(not pending or node.tag == "note", "grace separated from principal note")
                if node.tag != "note":
                    previous_lane = None
                if node.tag == "attributes":
                    if node is not first:
                        require(
                            (cursor > 0 or (m > 1 and node in entries))
                            and len(node)
                            and all(c.tag in {"clef", "key"} or (c.tag in {"time", "measure-style"} and node in entries) for c in node),
                            "attribute change outside draft",
                        )
                        if node.find("key") is not None:
                            require((m, cursor) not in declared_keys, "duplicate key change")
                            value = int(required(node, "key/fifths"))
                            require(-7 <= value <= 7, "invalid key signature")
                            declared_keys[m, cursor] = value
                        for staff, value in read_clefs(node).items():
                            if cursor:
                                part.printed.setdefault(m, []).append(
                                    PrintedMark(cursor, staff, "clef", value)
                                )
                            else:
                                part.clef_changes[m, staff] = value
                elif node.tag == "barline":
                    side = node.get("location", "right")
                    require((m, side) not in part.boundaries and not (side == "right" and m in part.bars), "duplicate barline")
                    repeat, ending = node.find("repeat"), node.find("ending")
                    if repeat is not None or ending is not None:
                        direction = ""
                        if repeat is not None:
                            require(repeat.get("direction") in ("forward", "backward"), "invalid repeat direction")
                            direction = "|:" if repeat.get("direction") == "forward" else ":|"
                        edge = Boundary(direction, repeat.get("times", "") if repeat is not None else "",
                                        node.findtext("bar-style", ""), ending.get("type", "") if ending is not None else "",
                                        ",".join(n.strip() for n in ending.get("number", "").split(",")) if ending is not None else "")
                        require(ending is None or edge.ending, "missing ending type")
                        edge.validate(side)
                        part.boundaries[m, side] = edge
                        continue
                    require(side == "right", "only right plain barlines supported")
                    style = required(node, "bar-style")
                    require(style in BAR.values(), f"unsupported bar style {style}")
                    part.bars[m] = next(k for k, v in BAR.items() if v == style)
                elif node.tag == "direction":
                    group = node.find("direction-type")
                    require(group is not None and len(group) == 1, "expected one navigation sign")
                    sign = group[0]
                    sound = node.find("sound")
                    offset = int(node.findtext("offset", "0"))
                    require(not offset or sound is None, "offset playback target outside profile")
                    mark = Navigation(cursor + Fraction(offset, 4 * divisions),
                                      int(node.findtext("staff", "1")), sign.tag, sign.text or "",
                                      node.get("placement", ""), tuple(sorted(sound.attrib.items())) if sound is not None else ())
                    mark.validate(part, capacity)
                    part.navigation.setdefault(m, []).append(mark)
                elif node.tag in ("forward", "backup"):
                    delta = Fraction(int(required(node, "duration")), 4 * divisions)
                    require(delta > 0, "nonpositive cursor movement")
                    cursor += delta if node.tag == "forward" else -delta
                    require(0 <= cursor <= part.lengths.get(m, capacity), "cursor outside measure")
                else:
                    staff = int(node.findtext("staff", "1"))
                    voice = int(node.findtext("voice", "1"))
                    lane = (m, staff, voice)
                    events = part.lanes.setdefault(lane, [])
                    if node.find("grace") is not None:
                        require(all(c.tag in {"grace", "pitch", "type", "dot", "stem", "voice", "staff", "beam"} or
                                    c.tag == "notations" and not len(c) for c in node), "unsupported grace notation")
                        require(not pending or lane == grace_lane, "interleaved grace voices")
                        unit = (node.findtext("type"), len(node.findall("dot")))
                        duration = next((d for d, value in DURATIONS.items() if value == unit), None)
                        require(duration is not None, "unsupported written grace duration")
                        temp = xml_event(node, cursor, duration)
                        slash = node.find("grace").get("slash", "no")
                        require(slash in ("no", "yes") and temp.pitches, "invalid grace")
                        pending.append(Grace(temp.pitches[0], duration, slash == "yes", temp.stem, temp.beams))
                        grace_lane = lane
                        previous_lane = None
                        continue
                    require(not pending or lane == grace_lane and node.find("pitch") is not None and node.find("chord") is None,
                            "grace lacks following pitched anchor in lane")
                    duration = Fraction(int(required(node, "duration")), 4 * divisions)
                    for mark in sorted(node.findall("notations/slur"), key=lambda x: x.get("type") != "stop"):
                        require(node.find("chord") is None and node.find("pitch") is not None,
                                "slur endpoint must be a pitched chord head")
                        number = int(mark.get("number", "1"))
                        kind, side = mark.get("type"), mark.get("placement", "")
                        require(1 <= number <= 16 and kind in ("start", "stop") and side in ("", "above", "below"),
                                "unsupported slur endpoint")
                        slur_marks.append((lane, cursor, kind, number, side))
                    if node.find("chord") is None:
                        event = xml_event(node, cursor, duration)
                        events.append(replace(event, graces=tuple(pending)) if pending else event)
                        pending.clear()
                        cursor += duration
                    else:
                        require(previous_lane == lane and events[-1].pitches, "chord lacks adjacent same-lane note")
                        root = events[-1]
                        extra = xml_event(node, root.onset, duration)
                        require(root.duration == duration and root.stem == extra.stem, "mixed duration or stem within chord")
                        require(not extra.beams or root.beams == extra.beams, "conflicting chord beams")
                        require(root.timing == extra.timing, "conflicting chord tuplet timing")
                        require(not root.tuplets or not extra.tuplets or root.tuplets == extra.tuplets,
                                "conflicting chord tuplet marks")
                        events[-1] = replace(root, pitches=root.pitches + extra.pitches,
                                             tuplets=root.tuplets or extra.tuplets,
                                             ornaments=root.ornaments + tuple(replace(mark, member=len(root.pitches)+1)
                                                                              for mark in extra.ornaments))
                    previous_lane = lane
            require(not pending, "grace at end of excerpt")
        except (ValueError, ZeroDivisionError) as exc:
            raise FormatError(f"m{m}: {exc}") from exc
    for endpoints in wedge_ids.values():
        active = None
        for _, _, start, number in sorted(endpoints):
            require((active is None if start else active == number), "unmatched or overlapping numbered hairpin")
            active = number if start else None
        require(active is None, "unclosed hairpin")
    for position, value in sorted(declared_keys.items()):
        if value != key:
            part.key_changes[position] = key = value
    for events in part.lanes.values():
        events.sort(key=lambda e: e.onset)
    if slur_marks:
        active = {}
        indices = {(lane, event.onset): n for lane, events in part.lanes.items()
                   for n, event in enumerate(events, 1)}
        for lane, onset, kind, number, side in slur_marks:
            m, staff, voice = lane
            point = (m, indices[lane, onset])
            if kind == "start":
                require(number not in active, "duplicate slur start")
                active[number] = (staff, voice, point, side)
            else:
                require(number in active, "open slur stop or reverse XML endpoint order")
                start_staff, start_voice, start, placement = active.pop(number)
                require((start_staff, start_voice) == (staff, voice), "cross-lane slur")
                require(not side or not placement or side == placement, "conflicting slur placement")
                part.slurs.append(Slur(staff, voice, start, point, placement or side))
        require(not active, "open slur start")
        part.slurs.sort()
    if part.measure_repeats:
        hide_repeat_music(part)
    if part.multiple_rests:
        resting = part.multiple_rest_bars()
        timing = Score(score.time, {}, meter_changes)
        for m, staff, voice in list(part.lanes):
            if (m, staff) in resting:
                events = part.lanes[m, staff, voice]
                require(events == [Event(Fraction(), timing.measure_length(m), full_rest=True)],
                        "multiple rest covers music other than a complete-measure rest")
                del part.lanes[m, staff, voice]
    for marks in [*part.navigation.values(), *part.printed.values()]:
        marks.sort()
    if score.parts:
        require(meter_changes == score.meter_changes, "parts have different meter changes")
    else:
        score.meter_changes = meter_changes
    return part


def read_xml(source):
    root = ET.fromstring(source)
    require(root.tag == "score-partwise" and root.get("version") in ("3.1", "4.0"), "expected MusicXML 3.1 or 4.0 score-partwise")
    # Check the envelope first. Each measure is checked with part/measure diagnostics below.
    for part_node in root.findall("part"):
        require(set(part_node.attrib) == {"id"} and all(m.tag == "measure" for m in part_node),
                "unsupported part structure")
    require(set(root.attrib) == {"version"} and [c.tag for c in root] == ["part-list"] + ["part"] * len(root.findall("part")),
            "unsupported score header or part order")
    listing = root.find("part-list")
    check_shape(listing)
    declarations = listing.findall("score-part")
    bodies = root.findall("part")
    ids = [p.get("id") for p in declarations]
    require(all(ids) and len(set(ids)) == len(ids) and ids == [p.get("id") for p in bodies], "part IDs/order do not match")
    score = Score("", {})
    for i, (declaration, body) in enumerate(zip(declarations, bodies), 1):
        try:
            score.parts[f"P{i}"] = read_part(body.findall("measure"), required(declaration, "part-name"), score)
        except (ValueError, ZeroDivisionError) as exc:
            raise FormatError(f"{ids[i - 1]}: {exc}") from exc
    canonical_tuplets(score)
    score.validate()
    canonical_rest_beams(score)
    return score


def xml_text(root):
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="unicode") + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"ScoreLanes {__version__}")
    parser.add_argument("operation", choices=("to-xml", "from-xml"))
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        if args.operation == "to-xml":
            output = xml_text(write_xml(read_lanes(args.input.read_text(encoding="utf-8"))))
        else:
            output = write_lanes(read_xml(args.input.read_bytes()))
        sys.stdout.buffer.write(output.encode("utf-8"))
    except (ValueError, OSError, ET.ParseError) as exc:
        parser.exit(1, f"{args.input}: {exc}\n")


if __name__ == "__main__":
    main()
