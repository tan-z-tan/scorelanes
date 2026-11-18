"""Canonical image transcription for excerpts with hidden part names."""
from __future__ import annotations

import re
from dataclasses import replace

from scorelanes import LANE, PART, FormatError, Transpose, read_lanes, write_lanes

HEADER = "scorelanes-image 1"
# Image octaves can reach -1 or 10 when the MusicXML octave is at a boundary.
_PITCH = re.compile(r"([A-G](?:bb|##|b|#)?)(-?\d+)")


def _pitch_lines(lines, direction):
    clefs = {}
    for line in lines:
        part = PART.fullmatch(line)
        if part:
            clefs[part[1]] = part[4].split(",")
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


def write_target(score):
    """One target per input score, independent of part names and instrument transposition."""
    parts = {pid: replace(p, name=pid, transpose=None) for pid, p in score.parts.items()}
    lines = write_lanes(replace(score, parts=parts)).splitlines()[1:]
    return "\n".join([HEADER, *_pitch_lines(lines, -1)]) + "\n"


def read_target(text, *, transpositions=None, part_names=None):
    """Restore MusicXML pitches. Optional part context supplies instrument metadata."""
    lines = text.splitlines()
    if not lines or lines[0] != HEADER:
        raise FormatError(f"expected {HEADER}")
    score = read_lanes("\n".join(["scorelanes 0.4", *_pitch_lines(lines[1:], 1)]))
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
    score.validate()
    return score
