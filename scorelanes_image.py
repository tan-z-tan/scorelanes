"""Canonical image transcription for excerpts with hidden part names."""
from __future__ import annotations

import re
from dataclasses import replace

from scorelanes import NOTE_APPEARANCE, requires_015, requires_011, requires_010, CLEF_CHANGE, LANE, PART, FormatError, Transpose, has_navigation_or_grace, read_lanes, write_lanes

HEADER = "scorelanes-image 1"
HEADERS = tuple(f"scorelanes-image {version}" for version in range(1, 13))
# Image octaves can reach -1 or 10 when the MusicXML octave is at a boundary.
_PITCH = re.compile(r"([A-G](?:bb|##|b|#)?)(-?\d+)")


def _pitch_lines(lines, direction):
    clefs = {}
    for line in lines:
        part = PART.fullmatch(line)
        if part:
            clefs[part[1]] = part[4].split(",")
        if change := CLEF_CHANGE.fullmatch(line):
            pid, staff, _, value = change.groups()
            if pid not in clefs or int(staff) > len(clefs[pid]):
                raise FormatError("clef change has no declared staff")
            clefs[pid][int(staff)-1] = value
        lane = LANE.fullmatch(line)
        if lane:
            pid, staff, _, _, body = lane.groups()
            if pid not in clefs or not 1 <= int(staff) <= len(clefs[pid]):
                raise FormatError("lane has no declared staff")
            shift = direction * int(clefs[pid][int(staff) - 1][2:] or 0)
            if shift:
                body = _PITCH.sub(lambda m: m[1] + str(int(m[2]) + shift), body)
                line = line.partition(": ")[0] + ": " + body
        yield line


def image_mark(mark):
    """Discard default appearance spellings when writing a canonical visual target."""
    if mark.kind not in NOTE_APPEARANCE | {"clef"} and not mark.side:
        raise FormatError("image markings require the engraved side")
    defaults = {
        "font-style": "normal",
        "font-weight": "bold" if mark.kind == "rehearsal" else "normal",
        "parentheses": "no",
        "enclosure": "rectangle",
    }
    style = tuple((k, v) for k, v in mark.style if defaults.get(k) != v)
    value = mark.value.strip() if mark.kind in {"rehearsal", "words"} else mark.value
    return replace(mark, value=value, caption=mark.caption.strip(), style=style)


def write_target(score):
    """One target per input score, independent of part names and instrument transposition."""
    if any(not span.placement for part in score.parts.values() for span in part.slurs):
        raise FormatError("image slurs require the engraved side")
    ornaments = [mark for part in score.parts.values() for lane in part.lanes.values()
                 for event in lane for mark in event.ornaments]
    if any(not mark.side for mark in ornaments):
        raise FormatError("image ornaments require the engraved side")
    for part in score.parts.values():
        if any(not mark.side for marks in part.navigation.values() for mark in marks):
            raise FormatError("image navigation requires the engraved side")
        if any(edge.repeat and not edge.style for edge in part.boundaries.values()):
            raise FormatError("image repeats require the engraved barline style")
        if any(not grace.stem for lane in part.lanes.values() for event in lane for grace in event.graces):
            raise FormatError("image grace notes require the engraved stem")
    parts = {pid: replace(p, name=pid, transpose=None) for pid, p in score.parts.items()}
    for part in parts.values():
        appearances = {m: sorted(image_mark(mark) for mark in marks) for m, marks in part.printed.items()}
        part.printed = {m: visible for m, marks in appearances.items()
                        if (visible := [mark for mark in marks
                                       if not (mark.kind == "head" and mark.value == "normal" and not mark.style)])}
        # Playback target identifiers and repeat counts are supplied by score context.
        part.navigation = {m: [replace(mark, sound=()) for mark in marks] for m, marks in part.navigation.items()}
        part.boundaries = {k: replace(edge, times="") for k, edge in part.boundaries.items()}
    lines = write_lanes(replace(score, parts=parts)).splitlines()[1:]
    header = "scorelanes-image 2" if any(p.slurs for p in parts.values()) else HEADER
    if any(p.clef_changes for p in parts.values()):
        header = "scorelanes-image 3"
    if ornaments:
        header = "scorelanes-image 4"
    if has_navigation_or_grace(score):
        header = "scorelanes-image 5"
    if any(p.printed for p in parts.values()):
        header = "scorelanes-image 6"
    if requires_010(replace(score, parts=parts)):
        header = "scorelanes-image 7"
    if requires_011(replace(score, parts=parts)):
        header = "scorelanes-image 8"
    if score.meter_changes:
        header = "scorelanes-image 9"
    if any(p.measure_repeats for p in parts.values()):
        header = "scorelanes-image 10"
    if any(p.multiple_rests for p in parts.values()):
        header = "scorelanes-image 11"
    if requires_015(score):
        header = "scorelanes-image 12"
    return "\n".join([header, *_pitch_lines(lines, -1)]) + "\n"


def playback_context(score):
    context = {}
    for pid, part in score.parts.items():
        for (m, side), edge in part.boundaries.items():
            if edge.times:
                context[f"{pid} m{m} {side}"] = edge.times
        for m, marks in part.navigation.items():
            for i, mark in enumerate(sorted(marks), 1):
                if mark.sound:
                    context[f"{pid} m{m} nav{i}"] = dict(mark.sound)
    return context


def read_target(text, *, transpositions=None, part_names=None, playback=None):
    """Restore MusicXML pitches. Optional part context supplies instrument metadata."""
    lines = text.splitlines()
    if not lines or lines[0] not in HEADERS:
        raise FormatError(f"expected {HEADER}")
    score = read_lanes("\n".join(["scorelanes 0.15", *_pitch_lines(lines[1:], 1)]))
    if write_target(score) != text:
        raise FormatError("noncanonical image target")
    for pid, interval in (transpositions or {}).items():
        if pid not in score.parts:
            raise FormatError(f"unknown transposing part {pid}")
        fields = re.fullmatch(r"(_|-?\d+),(-?\d+)(?:,(-?\d+))?", interval)
        if fields is None:
            raise FormatError(f"invalid transposition for {pid}")
        steps, semitones, octaves = fields.groups()
        parsed = Transpose(None if steps == "_" else int(steps), int(semitones), int(octaves or 0))
        if parsed.text() != interval:
            raise FormatError(f"noncanonical transposition for {pid}")
        score.parts[pid].transpose = parsed
    for pid, name in (part_names or {}).items():
        if pid not in score.parts:
            raise FormatError(f"unknown named part {pid}")
        score.parts[pid].name = name
    remaining = dict(playback or {})
    for pid, part in score.parts.items():
        for (m, side), edge in list(part.boundaries.items()):
            key = f"{pid} m{m} {side}"
            if key in remaining:
                part.boundaries[m, side] = replace(edge, times=remaining.pop(key))
        for m, marks in part.navigation.items():
            for index, mark in enumerate(marks):
                key = f"{pid} m{m} nav{index+1}"
                if key in remaining:
                    marks[index] = replace(mark, sound=tuple(sorted(remaining.pop(key).items())))
    if remaining:
        raise FormatError("playback context has no matching mark")
    score.validate()
    return score
