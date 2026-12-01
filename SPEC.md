# ScoreLanes specification, draft 0.15

ScoreLanes is a line-oriented text format for written music. Each line holds one voice of one staff in one measure, or one measure-level or staff-level declaration. The format is designed for reading, editing and predicting polyphonic scores with a small token budget, and it maps to and from a defined subset of MusicXML.

A document describes one score or one contiguous excerpt of a score. Each event has a written pitch or rest, a rational duration in whole notes, a starting time within its measure, and a part, staff and voice. On an ordinary staff, a missing lane contributes no events. Blank space in a voice and a printed rest have distinct representations. Playback of a one-measure repeat that opens an excerpt depends on the music before it.

This is a draft. Version numbers identify the features a document uses (see [Versions](#versions)). A reference converter, `scorelanes.py`, and an image-target writer, `scorelanes_image.py`, accompany this document.

```text
scorelanes 0.1
time=3/4
P1 "Piano" key=0 clefs=G2,F4
P1 s1 v1 m1: (D5~ F5)=1/4{stem=up} (~D5 G5)=1/4{stem=up} A5=1/4{stem=up}~
P1 s1 v2 m1: A4=1/2{stem=down} r=1/4
P1 s2 v5 m1: R
P1 s1 v1 m2: ~A5=1/4{stem=up} G5=1/4{stem=up} E5=1/4{stem=up}
P1 s1 v2 m2: @1/4 B4=1/2{stem=down}
P1 s2 v5 m2: r=3/4
P1 m2: bar=final
```

## Contents

1. [Document structure](#document-structure)
2. [Events](#events)
3. [Measure and part rows](#measure-and-part-rows)
4. [Staff marks](#staff-marks)
5. [Slurs](#slurs)
6. [Canonical order](#canonical-order)
7. [MusicXML conversion](#musicxml-conversion)
8. [Image training targets](#image-training-targets)
9. [Versions](#versions)
10. [Outside the profile](#outside-the-profile)
11. [Expanding the profile](#expanding-the-profile)

## Document structure

### Header

The first two nonblank lines are the version line and the opening meter.

```text
scorelanes 0.15
time=4/4
```

The version is one of `scorelanes 0.1` through `scorelanes 0.15`. Canonical output uses the earliest version that represents the document. `time=<beats>/<beat-type>` gives the meter of measure 1. It applies until the next [meter change](#changes-of-meter). Time signatures keep their printed numerator and denominator, so 3/4 and 6/8 remain distinct.

### Part declarations

One declaration per part follows the header. Parts are numbered from `P1` in score order.

```text
P1 "Piano" key=-2 clefs=G2,F4
P2 "Clarinet in B-flat" key=0 clefs=G2 transpose=-1,-2
```

- The name is a JSON string.
- `key=` is the opening key signature as a count of fifths from −7 to 7. Positive counts are sharps and negative counts are flats. The key stores no assertion about major or minor mode.
- `clefs=` lists one clef per staff in staff order. The number of clefs is the number of staves. A clef is G, F or C followed by a staff line from 1 to 5.
- A G or F clef can carry a signed octave suffix. `G2-1` is a treble clef with an 8 below it and `F4+1` is a bass clef with an 8 above it. The suffix changes how MusicXML pitches map to staff positions; pitch tokens keep the MusicXML pitch. [MusicXML clef octave change](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/clef-octave-change/)
- An optional `transpose=diatonic,chromatic[,octaves]` gives the interval from written MusicXML pitch to sounding pitch for the whole part. Use signed integers and `_` for an unspecified diatonic interval. `transpose=-1,-2` lowers the pitch by a diatonic step and two semitones. `transpose=_,-2,-1` lowers it by fourteen semitones. The sounding pitch is the MusicXML pitch plus the chromatic interval plus twelve times the octave interval; the clef has already determined where that pitch is engraved. A missing octave count is zero. An absent declaration is distinct from an explicit zero interval. One constant interval applies to the whole part in an excerpt; a change of interval starts another excerpt. [MusicXML transpose](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/transpose/)

### Rows

All other lines are rows. A row header names a part and measure, and optionally a staff and voice:

| Row header | Scope | Examples |
|---|---|---|
| `m3:` | every part | `m3: time=6/8` |
| `P1 m3:` | one part | `P1 m3: key=-2`, `P1 m3: bar=double`, `P1 m3: R4` |
| `P1 s2 m3:` | one staff | `P1 s2 m3: clef=G2`, `P1 s2 m3: %`, `P1 s1 m3: dynamic@1/4="mp" below` |
| `P1 s1 v2 m3:` | one lane | `P1 s1 v2 m3: C5=1/4 D5=1/4` |
| `P1 s1 v1 slur=` | one lane, across measures | `P1 s1 v1 slur=1.2-2.3 above` |

Part, staff, voice and measure indices start at one. Measure numbers run from one in each excerpt. A lane is the content of one (part, staff, voice, measure); each lane row occurs at most once. Every part has the same number of measures. Each measure of a part contains at least one lane, a [one-measure repeat](#one-measure-repeats) or a [multiple-measure rest](#multiple-measure-rests). The staff and voice of a given musical line stay the same from measure to measure.

### Numbers and positions

Durations and positions are fractions of a whole note, reduced to lowest terms in canonical text: `1/4` is a quarter note and `3/8` a dotted quarter. A position inside a measure, written after `@`, is measured from the start of the measure; `@0/1` is the start.

## Events

A lane row lists events separated by spaces.

| Expression | Meaning |
|---|---|
| `F#4=1/8` | Written pitch and duration. Octaves are 0–9. Alterations are `bb`, `b`, natural (empty), `#` or `##`. An alteration is written even when the key signature implies it. |
| `(D4 F4 A4)=3/8` | Chord with one onset and one duration. Pitch order is preserved; the first pitch is the MusicXML chord's leading note. |
| `r=3/4` | Ordinary rest with a written value. |
| `R` | Complete-measure rest. It occupies the active meter, or the declared [partial length](#partial-measures), and is the only event of its lane in that measure. |
| `@1/4` | Places the next event at this position. Without it, the first event starts at zero and each later event follows the previous one. The skipped time is silent and has no rest glyph. |

Ordinary durations range from a whole note through a 128th, each with zero, one or two dots. A lane may cover just part of a measure. Events have positive duration, fit within the measure and do not overlap within a lane.

### Suffixes

Suffixes follow the duration in this order: tuplet ratio, stem, beam, tuplet group marks, ornaments, outgoing tie.

```text
C5=1/8*5:4{stem=up}{beam=b}{t+1}{o=trill-mark,above}~
```

**Stems.** `{stem=up}`, `{stem=down}` and `{stem=none}` apply to a pitched event. An omitted stem is unspecified; explicit `none` is a visible notation choice. A chord has one stem setting. [MusicXML stems](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/stem/)

**Beams.** `{beam=...}` gives one mark per beam level, from the primary beam outward: `b` begins, `c` continues, `e` ends, `>` is a forward hook and `<` a backward hook. `{beam=e<}` ends the primary beam and draws a backward secondary hook. A beam group joins adjacent events of one lane within one measure, and the written value limits the number of levels. A chord carries its beam once, on the leading note in MusicXML.

An ordinary rest inside a group can carry beam marks, such as `r=1/8{beam=c}`. A rest inside a group without explicit marks carries all open levels through to the next event. Canonical import writes those continuation marks whenever the rest's written value and the active levels can express them. Omitted beam suffixes produce no MusicXML beam elements, so reproduce resolved labels with automatic beaming turned off. [MusicXML beam values and levels](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/beam/)

**Ties.** `C4=1/4~` leaves a tie from this pitch and `~C4=1/4` receives one. In a chord, write each tie at its pitch: `(D5~ F5)` or `(~D5 G5)`. A pitch can have both marks. Tie endpoints may stay open at an excerpt boundary; the converter keeps them and leaves matching across a sequence of excerpts to the caller.

### Tuplets

`*actual:normal` immediately after the written duration gives the timing ratio. Both counts are positive integers. An eighth in a quintuplet is `C5=1/8*5:4` and advances the cursor by exactly 1/10 of a whole note. Chords and ordinary rests take the same suffix. Positions always refer to elapsed time. Printed counts are kept, so a sextuplet can stay `6:4`. An optional `@unit` after the ratio records a different normal note value with its dots, as in `*3:2@3/16`; without it the unit is the written value. In nested groups, each event carries its cumulative ratio. [MusicXML time modification](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/time-modification/)

The printed bracket or number is a separate graphical group. It starts with `{t+1}` on its first event and ends with `{t-1}` on its last. A group can span measures within one staff and voice; both endpoints belong to the document. The importer assigns the lowest available group number in the lane when a group starts. A start mark can carry options, for example `{t+2,bracket=yes,actual=5@1/16,normal=4@1/16}`:

- Options appear in the order `bracket`, `placement`, `show-number`, `show-type`, `line-shape`, `actual`, `normal`.
- The first five take MusicXML attribute values. Canonical output omits the defaults `show-number=actual`, `show-type=none` and `line-shape=straight`.
- `actual` and `normal` take a positive count, a count with a written unit, or `_@unit` for a unit alone.

Graphical endpoints are optional in interchange when the source encodes timing alone. The exact MusicXML duration must agree with the written type and cumulative ratio; rounded tick durations and unsupported graphical attributes produce a diagnostic. [MusicXML tuplets](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/tuplet/) · [Example](examples/tuplet-study.scorelanes)

### Grace notes

`g:D5=1/16/{stem=up} E5=1/4` attaches a slashed sixteenth grace note to E5. The `/` after the fraction denotes a printed slash. Consecutive grace tokens attach to the next principal note or chord in the lane and take no time. The written value, dots, stem and beam levels belong to the grace note. Graces are single pitched notes with ordinary written values that come before their principal note.

### Ornaments

An ornament suffix follows any tuplet marks and comes before an outgoing tie. `C5=1/4{o=trill-mark,above}` puts a trill over C5. `(C4 E4)=1/4{o=tremolo3@2,below}` puts a three-stroke single-note tremolo on the second chord member.

- The forms are `trill-mark`, `turn`, `inverted-turn`, `mordent`, `inverted-mordent` and `tremolo1` through `tremolo4`.
- An ornament belongs to the first pitch unless `@N` names another one-based chord member.
- Several ornaments follow chord-member order, and keep their source order on one member.
- The placement (`above` or `below`) may be omitted in interchange when the source leaves it to the engraver.

## Measure and part rows

### Barlines

`P1 m2: bar=final` sets the right barline of a part's measure. `single`, `double` and `final` map to MusicXML regular, light-light and light-heavy. The special styles `dashed`, `dotted`, `heavy`, `heavy-light`, `heavy-heavy`, `tick`, `short` and `none` are also available. An omitted barline is unspecified.

### Repeats and endings

A part's measure can record repeat signs and numbered endings on either side.

```text
P1 m2: left=|: style=heavy-light ending=start/1,2
P1 m3: right=:| times=3 style=light-heavy ending=stop/1,2
```

- `left=|:` opens a repeat and `right=:|` closes one. `times=` gives an explicit repeat count.
- `ending=start/1,2` and `ending=stop/1,2` open and close a numbered ending. The closing type can also be `discontinue`. An ending side without repeat dots uses `edge` in place of the repeat sign.
- A missing style or count stays unspecified in interchange.
- Endpoints can lie outside the excerpt.

### Partial measures

`P1 m1: length=1/4` declares a measure shorter than the meter, such as a pickup. The length is positive and shorter than the meter, applies to every voice of that measure, and is declared identically in every part.

### Changes of meter

`m3: time=6/8` changes the meter at the start of measure 3 for every part until the next change. Only simple numeric time signatures shared by all parts are supported. A complete-measure rest `R` occupies the active meter or the declared partial length.

### Changes of key signature

`P1 m3: key=-2` changes part P1 to two flats from the start of measure 3. `P1 m3: key@1/2=0` changes it to no sharps or flats halfway through a 4/4 measure. A change applies to every staff of the named part until the next change; other parts keep their own keys, so transposing instruments can differ. The opening key is in the part declaration, so a change in measure 1 must have a later position. A change must differ from the key in force and lie inside the measure. Written pitches keep their explicit spelling. [MusicXML key signatures](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/key/)

### Changes of clef

`P1 s2 m3: clef=G2` puts staff 2 of part P1 in treble clef from the start of measure 3 until its next change. Other staves keep their own clefs. The initial clefs stay in the part declaration, so this form applies from measure 2 on.

A change within a measure is a timed staff mark: `P1 s2 m3: clef@1/2="F4"`. Its position must be after the start and before the end of the measure, and an event on that staff (in any voice) must start there. A timed clef keeps the octave suffix in force and remains in effect in later measures until the next change.

### One-measure repeats

`P1 s2 m2: %` records the printed single-slash sign that repeats the previous measure on one staff. In this example, a pianist plays a new right-hand note while the left hand repeats measure 1.

```text
scorelanes 0.13
time=4/4
P1 "Piano" key=0 clefs=G2,F4
P1 s1 v1 m1: E5=1/1
P1 s2 v1 m1: C3=1/2 G3=1/2
P1 s2 m2: %
P1 s1 v1 m2: G5=1/1
```

- Write one `%` row for each staff and measure that displays the sign. A run of three signs has three rows.
- The sign refers to all voices of the immediately preceding measure on the same part and staff. The marked staff has no voice rows in that measure. Other staves keep their own music.
- Printed directions, entry clefs and barlines on the marked measure keep their usual rows.
- The two measures must have the same effective length, including any partial length.
- A crop that begins with the sign records it at `m1`, even when the repeated notes are outside the crop. Playback then resolves the sign against the preceding staff in score order.
- Music printed out in notes keeps its note rows. Beat repeats, multi-measure repeat patterns and repeat barlines are different signs and do not use this row.

### Multiple-measure rests

`P1 m2: R4` records a numbered multiple-measure rest that covers four logical measures, 2 through 5. This passage has six logical measures and three printed ones.

```text
scorelanes 0.14
time=3/4
P1 "P1" key=0 clefs=G2
P1 s1 v1 m1: C4=3/4
P1 m2: R4
P1 s1 v1 m6: D4=3/4
```

- The part-wide row applies to every staff of the part. If only one staff shows the rest, use a staff row such as `P1 s2 m2: R4`. Use the part-wide row when the same span applies to every staff.
- A span covers at least two complete measures and must fit in the excerpt. Covered staves have no voice or repeat rows in the span. Other staves and parts keep their own logical measure numbers.
- A single complete-measure rest is `R` in a voice row. Separately printed complete-measure rests keep separate rows.

## Staff marks

Staff marks are rows of the form `P1 s1 m3: kind@position=value options`. The position is measured from the start of the measure. Quoted text uses JSON string escaping and keeps Unicode. Placement, where a mark has one, is `above` or `below`.

```text
P1 s1 m1: rehearsal@0/1="C" above
P1 s1 m1: metronome@0/1="quarter.=72" above font-weight=bold caption="Andante"
P1 s1 m1: words@1/4="pizz." above
P1 s1 m1: dynamic@1/4="mp" below
P1 s1 m1: clef@1/2="F4"
P1 s1 m1: articulation@1/2="accent" v1.2 below
P1 s1 m1: fermata@3/4="normal" v1.1 above
```

### Directions

- `rehearsal` is a rehearsal mark. An enclosure can be explicit.
- `words` is general text. Bold or italic style can be explicit.
- `metronome` gives a beat unit, its dots and a numeric rate. A caption printed before it in the same MusicXML direction, such as a worded tempo, stays attached as `caption=`.
- `dynamic` is a conventional letter dynamic.

### Navigation

`P1 s1 m3: nav@1/2="D.S. al Coda" above dalsegno=mark2` places a printed navigation direction half a whole note into the measure. Quoted text keeps its spelling; unquoted `segno` and `coda` are glyphs. D.C., D.S., their al Fine and al Coda forms, Fine and To Coda are supported. A text or glyph can carry an explicit MusicXML sound target, for example a destination `P1 s1 m1: nav@0/1=segno above segno=mark2`. A text-only source produces a text-only direction. Navigation text stays in a `nav` row and is not written as `words`.

### Note marks

A note mark addresses a voice and a one-based chord member, as in `v1.2`. Member 1 also addresses a single note or a rest.

- `articulation`: `staccato`, `staccatissimo`, `accent`, `strong-accent`, `tenuto`, `detached-legato`.
- `fermata`: `normal`, `angled`, `square`, on a note or a rest.
- `size@1/4="small" v1.2`: cue-sized typography for that member. An ordinary rest with a written type can also be small. The pitches and durations remain ordinary events.
- `head@1/4="diamond" v1.2 filled=no`: notehead shape for a pitched member, with optional fill. `parentheses=yes` puts the head in parentheses.

Each member has at most one size and one head shape.

### Hairpins

`P1 s1 m1: hairpin@0/1="crescendo" below` starts a hairpin and `P1 s1 m2: hairpin@1/4="stop" below` ends it. A hairpin has one start (`crescendo` or `diminuendo`) and one `stop` on the same staff at exact positions, and may span measures. One hairpin per staff may be open at a time. The engraver chooses the opening width. MusicXML pair numbers are local and normalized.

### Lyrics

`P1 s1 m1: lyric@0/1="Hel" v1.1 below syllabic=begin` attaches a syllable to a staff, position, voice and chord member.

- `verse=2` selects the second verse; the first verse has no option.
- `syllabic=` is `begin`, `middle` or `end`; a single syllable has no option.
- Word extensions use `extend=yes` for an untyped extension, or `start`, `continue` and `stop` for explicit endpoints. An extension-only attachment has empty quoted text.

```text
scorelanes 0.11
time=4/4
P1 "P1" key=0 clefs=G2
P1 m1: length=1/4
P1 s1 m1: hairpin@0/1="crescendo" below
P1 s1 m1: lyric@0/1="Hel" v1.1 below syllabic=begin
P1 s1 v1 m1: C4=1/4
P1 s1 m2: lyric@0/1="lo" v1.1 below syllabic=end
P1 s1 m2: hairpin@1/4="stop" below
P1 s1 v1 m2: D4=1/4 E4=1/4 G4=1/2
```

## Slurs

`P1 s1 v1 slur=1.2-2.3 above` connects event 2 of measure 1 to event 3 of measure 2 in that lane, on the upper side. Each endpoint is a measure number and a one-based event number in the lane; a rest or a chord counts as one event. Both endpoints are pitched events, anchored at the first chord member. The final `above` or `below` may be omitted in interchange to let the engraver choose.

A slur is closed, solid and stays within one staff and voice. An endpoint pair occurs at most once. Nested, overlapping and successive slurs each have explicit endpoints. Ties keep their `~` marks and may coexist with a slur. MusicXML pairing numbers do not enter the text. [MusicXML slurs](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/slur/)

## Canonical order

Canonical text has one spelling per document. After the header and part declarations, rows are written measure by measure:

1. A meter change for the measure.
2. For each part in order:
   1. partial length;
   2. key changes, in position order;
   3. entry clef changes, in staff order;
   4. left, then right, repeat and ending sides;
   5. staff marks, sorted;
   6. navigation directions, sorted;
   7. one-measure repeat rows, in staff order;
   8. multiple-measure rest rows: one part-wide row when every staff has the same span, otherwise staff rows in staff order;
   9. lane rows, by staff then voice;
   10. the right barline (`bar=`).

All slur lines follow the last measure, ordered by part, staff, voice, start and end. Fractions are reduced, a lane writes `@` only where an event does not follow the previous one, and default options are omitted.

## MusicXML conversion

The reference importer accepts uncompressed `score-partwise` MusicXML 3.1 and 4.0 within the profile described here, and the writer emits 4.0. Import is all-or-error: anything outside the profile is reported with its part and measure.

- **Parts and attributes.** Each part starts with explicit divisions, key fifths, time and a clef for each staff. Clef, key and meter changes are accepted at the positions described above. Optional key mode is ignored.
- **Timing.** The importer uses `backup` and `forward` to place events at rational positions. The writer chooses integer divisions that express every position and duration in the part. Notes without staff or voice numbers default to one.
- **Notes and rests.** Pitched events and ordinary rests have a written type and dots that agree with their duration after any time modification. A complete-measure rest is `<rest measure="yes"/>` with the measure's duration. [MusicXML notes](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/note/) · [Rests](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/rest/)
- **Ties.** Each tie endpoint is present both for playback (`tie`) and notation (`tied`).
- **Partial measures.** The reader takes the length of a measure marked `implicit` from its furthest occupied time, including rests and forwards in every voice. A sparse lane alone keeps the nominal meter. The writer marks the measure implicit and adds a final forward when the declared length includes trailing silence.
- **Meter.** Repeated identical meters collapse to one state.
- **Key changes.** A part-wide `<key>` with `<fifths>` at the corresponding cursor position.
- **Slurs.** The writer closes spans before opening new ones on the same event and allocates the lowest free number. The importer accepts paired `start` and `stop`, an optional number and a consistent placement. [Number levels](https://www.w3.org/2021/06/musicxml40/musicxml-reference/data-types/number-level/)
- **One-measure repeats.** A `measure-style` with `<measure-repeat type="start">1</measure-repeat>` at the first marked measure and a stop at the first ordinary measure after the run; the stop can be omitted at the end of the part. The writer scopes each transition with the staff number and writes the repeated events for playback. On import, a style without a number applies to all staves, the hidden notes supply playback, and the reader checks their voices, positions, durations and pitches against the preceding measure when it is in the excerpt. Stems, beams and other engraving details of the hidden notes are not recorded. The writer takes the preceding excerpt as `write_xml(score, previous_score=preceding_excerpt)` and reports missing context when the sign cannot be resolved. [MusicXML measure-repeat](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/measure-repeat/)
- **Multiple-measure rests.** The writer puts `<measure-style><multiple-rest>4</multiple-rest></measure-style>` in the first measure and a complete-measure rest in each covered measure. A staff-specific style uses the `number` attribute. The importer accepts the numbered form with every covered measure present and checks for overlap, partial measures and events under the rest. [MusicXML multiple-rest](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/multiple-rest/)

**Round-trip equality** means agreement on the fields this specification declares, including the difference between unspecified and explicit stems and barlines. Part IDs are renumbered in declaration order, divisions can change, and a writer can use a different sequence of cursor movements.

```sh
python3 scorelanes.py from-xml examples/two-voices.musicxml
python3 scorelanes.py to-xml examples/two-voices.scorelanes > two-voices.musicxml
```

## Image training targets

The image profile describes one engraved system for recognition training. It uses the canonical row order and spelling, with a separate header line `scorelanes-image N` so that interchange readers do not mistake its pitches for MusicXML pitches.

**Pitch convention.** Every staff uses the same convention: read the letter, accidental and octave at the notehead from the displayed clef sign and line, with the clef's octave suffix set to zero. The declaration keeps the actual suffix. On a `G2-1` staff, a note at the ordinary treble C5 position is the image token C5; its MusicXML pitch is C4. A B-flat instrument showing D4 is always D4, even when the interchange score carries an interval of two semitones down. After a clef change, each staff uses its clef in force. Grace and principal notes use the same convention. A pitch at the edge of the MusicXML range can give an image octave of −1 or 10.

**Context removed.** Part names become their ordinal IDs and transposition declarations are forbidden. Explicit repeat counts and navigation sound targets are omitted because the image cannot establish them. A plain normal notehead mark is omitted.

**Engraved facts required.** The writer refuses a target unless the source gives the engraved side of every slur, ornament and navigation direction, the style of every repeat barline and the stem of every grace note. Staff marks and hairpins record their engraved side, and default style options are omitted.

**Cropping.** A cropped system starts with its effective meter, key and clefs and numbers its measures from one.

```python
from scorelanes_image import write_target, read_target, playback_context

text = write_target(score)
restored = read_target(text, transpositions={"P2": "-1,-2"}, playback=playback_context(score))
```

`read_target` accepts only canonical text, including the final newline. The decoder applies each staff's octave suffix once to every pitched member, keeping ties, spelling and chord order. Instrument intervals and names can be supplied as part context; `playback=` restores repeat counts and named playback targets.

## Versions

Each version adds features to the previous one. Canonical output uses the earliest version that represents the document, and an image target uses the image header of the latest feature it contains.

| Version | Adds | Image header |
|---|---|---|
| 0.1 | Lanes, pitches, chords, rests, gaps, stems, ties, right barlines | `scorelanes-image 1` |
| 0.2 | Beam levels and hooks | 1 |
| 0.3 | Octave clef suffixes, part transposition | 1 |
| 0.4 | Tuplet ratios and graphical groups | 1 |
| 0.5 | Slurs | 2 |
| 0.6 | Clef changes at measure entry | 3 |
| 0.7 | Ornaments | 4 |
| 0.8 | Repeats, endings, navigation, grace notes | 5 |
| 0.9 | Directions, articulations, fermatas, timed clef changes | 6 |
| 0.10 | Note size, head shape, special barline styles | 7 |
| 0.11 | Partial measures, hairpins, lyrics | 8 |
| 0.12 | Meter changes | 9 |
| 0.13 | One-measure repeats | 10 |
| 0.14 | Multiple-measure rests | 11 |
| 0.15 | Key signature changes, rests inside beam groups | 12 |

## Outside the profile

The importer reports these as unsupported:

- **Document**: compressed MusicXML, `score-timewise`, metadata and page layout, instrument doubling, staff-specific transposition, a change of transposition within an excerpt.
- **Notes**: printed (cautionary) accidentals, feathered beams, after-graces, grace chords, playback timing overrides, cue notes for playback, paired (two-note) tremolos, wavy trill lines, ornaments with extra playback or graphical attributes.
- **Meter, key and clef**: staff-specific meters, additive time signatures, meter changes within a measure, staff-specific key signatures, courtesy (cautionary) clefs, keys and meters at the end of a system.
- **Repeats**: beat repeats, multi-measure repeat patterns, the separate 1-, 2- and 4-measure rest symbols (`use-symbols="yes"`), a printed navigation direction placed apart from its playback event.
- **Spans**: slurs and hairpins that are cut at an excerpt boundary or cross lanes, slur control points and line styles, niente circles, hairpin continuation marks, overlapping hairpins on one staff.
- **Text**: font family and point size, playback-only tempos, metric modulations, arbitrary direction groups, elided lyric syllables, non-numeric verse identifiers, custom lyric typography.

## Expanding the profile

Add a feature when a score in the target corpus needs it, the rendering can supply a trustworthy label, and an original example demonstrates reconstruction in both directions. Printed accidentals are the main remaining candidate. Synthetic recognition datasets can require resolved stems even where an interchange document leaves them unspecified.

To evaluate a coverage target such as 99%, freeze the source collection before filtering, count all measures, then count those whose notation survives conversion and reconstruction. Report unsupported features and their locations alongside the numerator and denominator. A measurement on a representative collection is future work. Recognition accuracy is a separate measurement on predicted scores.

The format shares its core lane and pitch conventions with lanes-seq and adds its own versioned header and extensions.
