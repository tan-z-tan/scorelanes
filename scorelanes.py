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
BAR = {"double": "light-light", "final": "light-heavy", "single": "regular"}
PITCH = re.compile(r"(~?)([A-G])(bb|##|b|#)?([0-9])(~?)")
EVENT = re.compile(r"(\([^()]+\)|~?[A-G][b#]{0,2}[0-9]|r)=(\d+/\d+)(?:\*([1-9]\d*):([1-9]\d*)(?:@([1-9]\d*/[1-9]\d*))?)?(?:\{stem=(up|down|none)\})?(?:\{beam=([bce<>]+)\})?((?:\{t[+-][1-9]\d*(?:,[^{} ]+)?\})*)(~?)")
LANE = re.compile(r"(P[1-9]\d*) s([1-9]\d*) v([1-9]\d*) m([1-9]\d*): (.+)")
CLEF = r"(?:[GF][1-5](?:[+-]1)?|C[1-5])"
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
class Event:
    onset: Fraction
    duration: Fraction
    pitches: tuple[str, ...] = ()  # engraved order, with optional incoming/outgoing ties
    stem: str = ""
    full_rest: bool = False
    beams: str = ""  # one mark per beam level, primary first
    timing: TimeModification | None = None
    tuplets: tuple[TupletMark, ...] = ()

    @property
    def written(self):
        return self.duration / self.timing.scale if self.timing else self.duration


@dataclass
class Part:
    name: str
    key: int
    clefs: tuple[str, ...]
    lanes: dict = field(default_factory=dict)  # (measure, staff, voice) -> list[Event]
    bars: dict = field(default_factory=dict)   # measure -> right bar style

    transpose: Transpose | None = None

    def lanes_by_measure(self):
        grouped = defaultdict(list)
        for (measure, staff, voice), events in sorted(self.lanes.items()):
            grouped[measure].append((staff, voice, events))
        return grouped


@dataclass
class Score:
    time: str
    parts: dict[str, Part]

    @property
    def length(self):
        require(re.fullmatch(r"[1-9]\d*/(?:1|2|4|8|16|32|64|128)", self.time), "unsupported meter")
        return Fraction(self.time)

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
            measures = sorted({m for m, _, _ in part.lanes})
            require(measures and all(m == i for i, m in enumerate(measures, 1)), f"{pid}: missing measure")
            require(count in (None, len(measures)), "parts have different measure counts")
            count = len(measures)
            require(set(part.bars) <= set(measures), f"{pid}: barline outside score")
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
                    require(end <= self.length, f"{label}: event beyond bar")
                    active = groups[staff, voice]
                    for mark in event.tuplets:
                        if mark.kind == "start":
                            require(mark.number not in active, f"{label}: duplicate tuplet start")
                            active.add(mark.number)
                        else:
                            require(mark.number in active, f"{label}: unmatched tuplet stop")
                            active.remove(mark.number)
                    if event.timing:
                        require(event.timing.actual > 0 and event.timing.normal > 0 and
                                (event.timing.unit is None or event.timing.unit in DURATIONS),
                                f"{label}: invalid time modification")
                    if event.full_rest:
                        require(not event.timing and not event.tuplets, f"{label}: tuplet on measure rest")
                        require(event.duration == self.length and not event.pitches, f"{label}: invalid measure rest")
                    else:
                        require(event.written in DURATIONS, f"{label}: unsupported written duration")
                    require(not event.stem or event.pitches, f"{label}: stem on rest")
                    if event.beams or open_beams:
                        require(event.pitches and not event.full_rest, f"{label}: beam on rest")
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
    require(len(lines) >= 3 and lines[0] in ("scorelanes 0.1", "scorelanes 0.2", "scorelanes 0.3", "scorelanes 0.4") and lines[1].startswith("time="),
            "expected ScoreLanes version and time header")
    score = Score(lines[1][5:], {})
    for index, line in enumerate(lines[2:], 3):
        try:
            if match := PART.fullmatch(line):
                pid, name, key, clefs, steps, chromatic, octaves = match.groups()
                values = tuple(clefs.split(","))
                require(lines[0] in ("scorelanes 0.3", "scorelanes 0.4") or (chromatic is None and all(len(c) == 2 for c in values)),
                        "octave clefs and transposition require ScoreLanes 0.3")
                transpose = None if chromatic is None else Transpose(
                    None if steps == "_" else int(steps), int(chromatic), int(octaves or 0))
                require(pid not in score.parts, "duplicate part")
                score.parts[pid] = Part(json.loads(name), int(key), values, transpose=transpose)
                continue
            if match := re.fullmatch(r"(P[1-9]\d*) m([1-9]\d*): bar=(double|final|single)", line):
                pid, m, style = match.groups()
                require(pid in score.parts and int(m) not in score.parts[pid].bars, "unknown part or duplicate barline")
                score.parts[pid].bars[int(m)] = style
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
                if body[pos:pos + 1] == "R":
                    event = Event(onset, score.length, full_rest=True)
                    pos += 1
                else:
                    match = EVENT.match(body, pos)
                    require(match, f"invalid event near {body[pos:]!r}")
                    head, dur, actual, normal, unit, stem, beams, marks, tie = match.groups()
                    require(not (actual or marks) or lines[0] == "scorelanes 0.4", "tuplets require ScoreLanes 0.4")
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
                                  timing=timing, tuplets=read_marks(marks))
                    pos = match.end()
                events.append(event)
                cursor = onset + event.duration
                require(pos == len(body) or body[pos] == " ", "missing event separator")
                while pos < len(body) and body[pos] == " ":
                    pos += 1
            score.parts[pid].lanes[key] = events
        except (ValueError, ZeroDivisionError) as exc:
            raise FormatError(f"line {index}: {exc}") from exc
    canonical_tuplets(score)
    score.validate()
    return score


def write_lanes(score):
    count = score.validate()
    beamed = any(e.beams for p in score.parts.values() for lane in p.lanes.values() for e in lane)
    extended = any(p.transpose is not None or any(len(c) > 2 for c in p.clefs) for p in score.parts.values())
    tuplets = any(e.timing or e.tuplets for p in score.parts.values() for lane in p.lanes.values() for e in lane)
    version = "0.4" if tuplets else "0.3" if extended else "0.2" if beamed else "0.1"
    lines = [f"scorelanes {version}", f"time={score.time}"]
    for pid, p in score.parts.items():
        interval = f" transpose={p.transpose.text()}" if p.transpose is not None else ""
        lines.append(f"{pid} {json.dumps(p.name, ensure_ascii=False)} key={p.key} clefs={','.join(p.clefs)}{interval}")
    grouped = {pid: p.lanes_by_measure() for pid, p in score.parts.items()}
    for m in range(1, count + 1):
        for pid, p in score.parts.items():
            for staff, voice, events in grouped[pid][m]:
                tokens = []
                cursor = 0
                for e in events:
                    if e.onset != cursor:
                        tokens.append("@" + ratio(e.onset))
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
                        tokens.append(f"{head}={ratio(e.written)}{timing}{stem}{beams}{groups}{tail}")
                    cursor = e.onset + e.duration
                lines.append(f"{pid} s{staff} v{voice} m{m}: {' '.join(tokens)}")
            if m in p.bars:
                lines.append(f"{pid} m{m}: bar={p.bars[m]}")
    return "\n".join(lines) + "\n"


def add(parent, tag, value=None, **attrs):
    child = ET.SubElement(parent, tag, attrs)
    if value is not None:
        child.text = str(value)
    return child


def write_xml(score):
    count = score.validate()
    root = ET.Element("score-partwise", version="4.0")
    listing = add(root, "part-list")
    for pid, p in score.parts.items():
        add(add(listing, "score-part", id=pid), "part-name", p.name)
    for pid, p in score.parts.items():
        part = add(root, "part", id=pid)
        divisions = 1
        for events in p.lanes.values():
            for e in events:
                divisions = lcm(divisions, (4 * e.onset).denominator, (4 * e.duration).denominator)
        grouped = p.lanes_by_measure()
        for m in range(1, count + 1):
            measure = add(part, "measure", number=str(m))
            if m == 1:
                attr = add(measure, "attributes")
                add(attr, "divisions", divisions)
                add(add(attr, "key"), "fifths", p.key)
                time = add(attr, "time")
                beats, denom = score.time.split("/")
                add(time, "beats", beats)
                add(time, "beat-type", denom)
                add(attr, "staves", len(p.clefs))
                for staff, clef in enumerate(p.clefs, 1):
                    node = add(attr, "clef", number=str(staff))
                    add(node, "sign", clef[0])
                    add(node, "line", clef[1])
                    if len(clef) > 2:
                        add(node, "clef-octave-change", int(clef[2:]))
                if p.transpose is not None:
                    interval = add(attr, "transpose")
                    if p.transpose.diatonic is not None:
                        add(interval, "diatonic", p.transpose.diatonic)
                    add(interval, "chromatic", p.transpose.chromatic)
                    if p.transpose.octaves:
                        add(interval, "octave-change", p.transpose.octaves)
            cursor = 0
            for staff, voice, events in grouped[m]:
                for e in events:
                    diff = e.onset - cursor
                    if diff:
                        add(add(measure, "forward" if diff > 0 else "backup"), "duration", int(abs(diff) * 4 * divisions))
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
                        if ties or (i == 0 and e.tuplets):
                            marks = add(note, "notations")
                            for kind in ties:
                                add(marks, "tied", type=kind)
                            if i == 0:
                                for mark in e.tuplets:
                                    write_mark(marks, mark)
                    cursor = e.onset + e.duration
            if m in p.bars:
                add(add(measure, "barline", location="right"), "bar-style", BAR[p.bars[m]])
    return root


# Allowed children and attributes. A trailing '*' means a child may repeat.
# Everything else is reported, including layout attributes the draft cannot retain.
XML_SHAPES = {
    "score-partwise": ("part-list part*", "version"),
    "part-list": ("score-part*", ""), "score-part": ("part-name", "id"),
    "part": ("measure*", "id"), "measure": ("attributes note* backup* forward* barline", "number"),
    "attributes": ("divisions key time staves clef* transpose", ""), "key": ("fifths", ""),
    "time": ("beats beat-type", ""), "clef": ("sign line clef-octave-change", "number"),
    "transpose": ("diatonic chromatic octave-change", ""),
    "note": ("chord pitch rest duration tie* voice type dot* time-modification stem staff beam* notations", ""),
    "pitch": ("step alter octave", ""), "rest": ("", "measure"), "tie": ("", "type"),
    "notations": ("tied* tuplet*", ""),
    "time-modification": ("actual-notes normal-notes normal-type normal-dot*", ""),
    "tuplet": ("tuplet-actual tuplet-normal", "type number " + " ".join(TUPLET_STYLE)),
    "tuplet-actual": ("tuplet-number tuplet-type tuplet-dot*", ""),
    "tuplet-normal": ("tuplet-number tuplet-type tuplet-dot*", ""), "tied": ("", "type"),
    "forward": ("duration", ""), "backup": ("duration", ""),
    "barline": ("bar-style", "location"),
}
TEXT_TAGS = set("actual-notes normal-notes normal-type tuplet-type tuplet-number part-name divisions fifths beats beat-type staves sign line step alter octave duration voice type stem staff bar-style diatonic chromatic octave-change clef-octave-change".split())


def check_shape(node):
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
        require(not beams, "unsupported beamed rest")
        require(not ties and note.find("chord") is None, "tied rest or rest in chord")
        return Event(onset, duration, stem=stem, full_rest=full_rest, timing=timing, tuplets=tuplets)
    alter = int(pitch.findtext("alter", "0"))
    require(-2 <= alter <= 2, "unsupported alteration")
    accidental = "#" * alter if alter > 0 else "b" * -alter
    spelling = ("~" if "stop" in ties else "") + required(pitch, "step") + accidental + required(pitch, "octave")
    spelling += "~" if "start" in ties else ""
    require(PITCH.fullmatch(spelling), "unsupported pitch")
    return Event(onset, duration, (spelling,), stem, beams=beams, timing=timing, tuplets=tuplets)


def read_part(measures, name, score):
    require(measures, "part has no measures")
    first = measures[0].find("attributes")
    require(first is not None and measures[0][0] is first, "expected initial attributes")
    divisions = int(required(first, "divisions"))
    require(divisions > 0, "divisions must be positive")
    key = int(required(first, "key/fifths"))
    meter = required(first, "time/beats") + "/" + required(first, "time/beat-type")
    require(not score.time or score.time == meter, "parts have different meters")
    score.time = meter
    clefs = {}
    for clef in first.findall("clef"):
        staff = int(clef.get("number", "1"))
        value = required(clef, "sign") + required(clef, "line")
        shift = int(clef.findtext("clef-octave-change", "0"))
        if shift:
            value += f"{shift:+d}"
        require(staff not in clefs and re.fullmatch(CLEF, value), "unsupported or duplicate clef")
        clefs[staff] = value
    nstaves = int(first.findtext("staves", "1"))
    require(clefs and len(clefs) == nstaves and sorted(clefs) == list(range(1, nstaves + 1)), "missing clef")
    part = Part(name, key, tuple(clefs[i] for i in sorted(clefs)))
    interval = first.find("transpose")
    if interval is not None:
        steps = interval.findtext("diatonic")
        chromatic = Fraction(required(interval, "chromatic"))
        require(chromatic.denominator == 1, "fractional transposition outside profile")
        part.transpose = Transpose(None if steps is None else int(steps), int(chromatic),
                                   int(interval.findtext("octave-change", "0")))
    for m, measure in enumerate(measures, 1):
        try:
            check_shape(measure)
            require(measure.get("number") == str(m), "expected sequential measure number from 1")
            cursor = Fraction(0)
            previous_lane = None
            for node in measure:
                if node.tag != "note":
                    previous_lane = None
                if node.tag == "attributes":
                    require(node is first, "attribute change outside draft")
                elif node.tag == "barline":
                    require(node.get("location", "right") == "right", "only right barlines supported")
                    style = required(node, "bar-style")
                    require(style in BAR.values(), f"unsupported bar style {style}")
                    part.bars[m] = next(k for k, v in BAR.items() if v == style)
                elif node.tag in ("forward", "backup"):
                    delta = Fraction(int(required(node, "duration")), 4 * divisions)
                    require(delta > 0, "nonpositive cursor movement")
                    cursor += delta if node.tag == "forward" else -delta
                    require(0 <= cursor <= score.length, "cursor outside measure")
                else:
                    staff = int(node.findtext("staff", "1"))
                    voice = int(node.findtext("voice", "1"))
                    lane = (m, staff, voice)
                    events = part.lanes.setdefault(lane, [])
                    duration = Fraction(int(required(node, "duration")), 4 * divisions)
                    if node.find("chord") is None:
                        events.append(xml_event(node, cursor, duration))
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
                                             tuplets=root.tuplets or extra.tuplets)
                    previous_lane = lane
        except (ValueError, ZeroDivisionError) as exc:
            raise FormatError(f"m{m}: {exc}") from exc
    for events in part.lanes.values():
        events.sort(key=lambda e: e.onset)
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
    return score


def xml_text(root):
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="unicode") + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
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
