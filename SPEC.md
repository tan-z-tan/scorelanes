# ScoreLanes draft 0.15

A document describes one score or contiguous excerpt. Each event has a written pitch or rest, a rational duration in whole notes, a starting time within its measure, and a part, staff and voice. Playback of an opening one-measure repeat depends on the preceding music. On an ordinary staff, a missing lane contributes no events. Blank space in a voice and a printed rest have distinct representations.

## Headers and lanes

The first two nonblank lines give a version from `scorelanes 0.1` through `scorelanes 0.15` and `time=<beats>/<beat-type>`. The opening meter applies until the next measure-entry time change. Each part declaration gives its name as a JSON string, its key signature as a count of fifths from −7 to 7, and one clef per staff in staff order. `P1 "Piano" key=-2 clefs=G2,F4` declares two flats and a grand staff. The key stores no assertion about major or minor mode. Clefs use G, F or C and a line number from 1 to 5.

Draft 0.3 adds a signed octave suffix on G and F clefs. For example, `G2-1` puts an 8 below the treble clef and `F4+1` puts an 8 above the bass clef. This changes how MusicXML pitches map to staff positions. Each pitch token retains the source MusicXML pitch. [MusicXML clef octave change](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/clef-octave-change/)

An optional part-wide `transpose=diatonic,chromatic[,octaves]` header preserves the interval from written MusicXML pitch to sounding pitch. Use signed integers and `_` for an unspecified diatonic interval. For example, `transpose=-1,-2` lowers the pitch by a diatonic step and two semitones. `transpose=_,-2,-1` lowers it by fourteen semitones. Compute the sounding pitch by adding the chromatic interval plus twelve times the octave interval to the MusicXML pitch. The clef has already determined where that pitch is engraved. Missing octave displacement defaults to zero. An absent transpose declaration is distinct from an explicit zero interval. The profile supports one constant interval for the whole part in an excerpt. Scope changes start another excerpt. [MusicXML transpose](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/transpose/)

Part declarations are numbered from P1 in score order. A lane line has the header `P1 s1 v2 m3:` followed by events separated by spaces. Staff, voice and measure indices start at one. Each measure of a part contains a lane, a one-measure repeat or a multiple-measure rest, with the same measure count across parts. A (part, staff, voice, measure) row occurs once. Canonical output puts declarations first, then orders rows by measure, part, staff and voice, with each part's barline after its lanes. Part, staff and voice assignments remain stable across measures.

| Expression | Meaning |
|---|---|
| `F#4=1/8` | Written pitch and duration. Octaves are 0–9. Alterations are bb, b, natural (empty), # or ##. An alteration specifies pitch even when already implied by the key. |
| `(D4 F4 A4)=3/8` | Chord with a shared onset and dotted quarter duration. Pitch order is preserved. The first pitch is the MusicXML chord's leading note. |
| `{stem=up}`, `{stem=down}`, `{stem=none}` | Suffix on a pitched event, after the duration. An omitted stem is unspecified. Explicit `none` is a visible notation choice. A chord has one shared stem setting. |
| `{beam=bb}`, `{beam=e<}` | Draft 0.2 suffix after the optional stem. Read one mark per level from primary outward: `b` begins, `c` continues, `e` ends, `>` is a forward hook and `<` a backward hook. For example, `e<` ends the primary beam and draws a backward secondary hook. |
| `C4=1/4~`, `~C4=1/4` | A tie leaves or arrives at this pitch. On a single note the outgoing mark follows stem and beam suffixes. In a chord write each tie at the pitch, as in `(D5~ F5)` or `(~D5 G5)`. Both marks may apply to one pitch. |
| `r=3/4`, `R` | Ordinary dotted half rest, or complete-measure rest. The latter occupies the full meter and is the sole event of its lane in that bar. |
| `@1/4` | Absolute onset of the following event in whole notes from the bar start. By default the first onset is zero and later events follow the preceding event. Gaps are silent and carry no rest glyph. |
| `P1 m2: bar=final` | Right barline of a part and measure. Explicit `single`, `double` and `final` map to regular, light-light and light-heavy. Omission leaves the style unspecified. |

Ordinary durations range from a whole note through a 128th, each with zero, one or two dots. Canonical fractions are reduced. Time signatures retain their printed numerator and denominator. A lane may occupy just part of a measure. Events must have positive duration and fit within the bar without overlaps in the same lane. Tie endpoints may remain open at an excerpt boundary. The converter preserves endpoints and leaves tie matching across a sequence of excerpts to the caller.

Explicit beam groups join adjacent events of one lane within one measure. The written value limits the number of levels. A chord carries its beam once, on the leading note in MusicXML. In draft 0.15 an ordinary rest can carry a beam such as `r=1/8{beam=c}`. If an enclosed rest has no explicit beam marks, it carries all open levels through to the next event. Canonical import writes those continuation marks whenever the rest's written value and the active levels can express them. To reproduce resolved synthetic labels, render the reconstructed score with automatic beaming disabled. Canonical output uses the earliest version that represents the document. [MusicXML beam values and levels](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/beam/)

## Changes of key signature

Draft 0.15 uses `P1 m3: key=-2` for two flats starting at the beginning of measure 3. `P1 m3: key@1/2=0` changes to zero fifths at the midpoint of a 4/4 measure. An onset is measured in whole notes from the start of the measure, using a reduced fraction. Each change applies to the whole named part until its next change. The opening key in the part declaration sets the starting value. Canonical output writes key changes in onset order, before the part's voices in that measure. Written pitches retain their explicit spelling. The MusicXML representation is a part-wide `<key>` with `<fifths>` at the corresponding cursor position. Optional mode metadata leaves the fifths count unchanged. [MusicXML key signatures](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/key/)

An image target with a key change or a rest inside a beam group uses `scorelanes-image 12`.

## Tuplets

Draft 0.4 adds `*actual:normal` immediately after the written duration. Both counts are positive integers. An eighth in a quintuplet is `C5=1/8*5:4` and advances the cursor by exactly 1/10 of a whole note. A chord or an ordinary rest takes the same suffix. Offsets always refer to elapsed time. Keep the printed counts, so a sextuplet can retain `6:4`. An optional `@unit` after the ratio records a different normal note type and its dots, for example `*3:2@3/16`. An omitted unit defaults to the written value. [MusicXML time modification](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/time-modification/)

Graphical groups start with `{t+1}` on their first event and end with `{t-1}` on their last. These suffixes follow stems and beams and precede an outgoing tie. A group may span measures within one staff and voice and both endpoints must belong to the document. The importer assigns the lowest available group number in each lane when a group starts. For nested groups, each event carries its cumulative timing ratio. Each group can specify its own printed counts and note units, for example `{t+2,bracket=yes,actual=5@1/16,normal=4@1/16}`. Graphical endpoints are optional in interchange when the source encodes timing alone. [MusicXML graphical tuplets](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/tuplet/)

Endpoint options appear in this order in canonical text: `bracket`, `placement`, `show-number`, `show-type`, `line-shape`, `actual`, `normal`. The first five use the corresponding MusicXML attribute values. Canonical output omits the defaults `show-number=actual`, `show-type=none` and `line-shape=straight`. The last two fields take a positive count, a count and written unit, or `_@unit` for a unit alone. The exact MusicXML duration must agree with the written type and cumulative ratio. Files with rounded tick durations or unsupported graphical attributes produce a diagnostic. [Quintuplet, septuplet and triplet example](examples/tuplet-study.scorelanes)

## Navigation and grace notes

Draft 0.8 records both sides of each part-measure. For example, `P1 m2: left=|: style=heavy-light ending=start/1,2` opens a repeat and a numbered ending. `P1 m3: right=:| times=3 style=light-heavy ending=stop/1,2` closes them. An ending without repeat dots uses `edge` in place of the repeat sign. The closing type can also be `discontinue`. A missing style or count stays unspecified in interchange. Endpoints can lie outside an excerpt.

`P1 s1 m3: nav@1/2="D.S. al Coda" above dalsegno=mark2` places the printed direction half a whole note into the measure. Quoted text retains its spelling. Unquoted `segno` and `coda` denote glyphs. D.C., D.S., their al Fine and al Coda forms, Fine and To Coda are supported. A words direction or glyph can carry an explicit MusicXML sound target. A typical destination is `P1 s1 m1: nav@0/1=segno above segno=mark2`. A text-only source produces a text-only direction. An offset that separates a printed direction from its playback event is outside this draft.

`g:D5=1/16/{stem=up} E5=1/4` attaches a slashed sixteenth grace to E5. The slash after the fraction denotes a printed slash. Consecutive grace tokens share the following principal pitch or chord in that lane and consume no time. The written duration, dots, stem and beam levels belong to the grace. This profile covers contiguous pre-note grace sequences with pitched single members and ordinary note values. After-graces, grace chords and playback timing overrides remain outside the profile.

These features use `scorelanes-image 5`. Supply the engraved placement of each direction, style of each repeat barline and stem of each grace note before producing an image target. The image uses its usual clef-relative pitch convention for both grace and principal notes. Supply `playback=scorelanes_image.playback_context(exchange_score)` to `read_target` to restore explicit repeat counts and named playback targets that the image alone cannot establish.

## Note ornaments

Draft 0.7 adds an ornament suffix to a pitched event, after any tuplet marks and before an outgoing tie. `C5=1/4{o=trill-mark,above}` writes a trill over C5. `(C4 E4)=1/4{o=tremolo3@2,below}` puts a three-stroke single tremolo on the second chord member. The forms are `trill-mark`, `turn`, `inverted-turn`, `mordent`, `inverted-mordent` and `tremolo1` through `tremolo4`. Each suffix belongs to the first pitch unless it specifies another one-based member with `@N`. Multiple suffixes follow chord-member order and retain the source order on a member.

The exchange text may omit placement when the source leaves it to the engraver. Image targets use `scorelanes-image 4` and record the engraved side for every mark. Earlier scores retain their existing canonical versions. Paired tremolos, wavy-line spans and ornaments with additional playback or graphical attributes are outside this profile.

## Changes of clef

Draft 0.6 supports a change of pitched clef at the beginning of a measure after the first. For example, `P1 s2 m3: clef=G2` puts staff 2 of part 1 in treble clef from measure 3 until its next change. Other staves retain their own clefs. The writer places changes in staff order immediately before the part’s voices in that measure. The initial clefs remain in the part header. The strict MusicXML importer accepts an entry attributes element containing the changed clefs only. Mid-measure changes and courtesy repetitions are outside this profile.

A passage with a change uses `scorelanes-image 3`. Each staff uses its effective clef for the image octave convention. The interchange score still carries the written MusicXML pitches. Earlier images retain their existing canonical headers and spelling.

## Slurs

Draft 0.5 records a closed, solid slur on one staff and voice as a separate line. For example, `P1 s1 v1 slur=1.2-2.3 above` connects event 2 in measure 1 to event 3 in measure 2 on the upper side. Each endpoint uses a measure number and a one-based event number in that lane. Count a rest or a chord as one event. Each endpoint must be a pitched event anchored at the first chord member. The optional last word is `above` or `below`; leaving it out in the exchange text lets the engraver choose. Ties keep their per-pitch `~` syntax and may coexist with a slur.

The writer appends all slur lines after the measures, ordered by part, staff, voice, start and end. An endpoint pair occurs at most once. Nested, overlapping and successive slurs have explicit endpoints. Source XML pairing numbers do not enter the text. The XML writer closes spans before opening new ones on the same event and allocates the lowest free number. The strict importer supports paired `start` and `stop`, an optional number and a consistent placement. Open excerpt ends, cross-lane connections, intermediate control points and styled lines fall outside this version. [MusicXML slurs](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/slur/) · [MusicXML number levels](https://www.w3.org/2021/06/musicxml40/musicxml-reference/data-types/number-level/)

## MusicXML conversion

The reference importer accepts the supported subset of uncompressed `score-partwise` 3.1 and 4.0 documents and emits 4.0. Each part starts with explicit divisions, key fifths, time, and a clef for each staff. The importer uses `backup` and `forward` to place events at rational onsets. The writer chooses integer divisions sufficient for every onset and duration in the part. Pitched events and ordinary rests have a written type and dots that agree with their duration after applying any time modification. A complete-measure rest uses `rest measure="yes"` and the measure's duration. Each tie endpoint is present in both playback (`tie`) and notation (`tied`). [MusicXML notes](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/note/) · [Stems](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/stem/) · [Rests](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/rest/)

Round-trip equality means agreement on the declared musical fields, including unspecified versus explicit stem and barline values. Part IDs are renumbered in declaration order, divisions can change, and a writer can use a different sequence of cursor movements. Missing staff and voice numbers on imported notes default to one in this profile. Measure numbers run from one for each excerpt.

The importer covers a deliberately small exchange profile, including the checked-in MusicXML examples. Richer documents can contain metadata, page layout, printed accidentals, feathered beams, elided lyric syllables, overlapping hairpins on one staff, staff-specific transposition, instrument doubling and mid-score attribute changes. Import currently reports those elements or attributes as unsupported. Import is all-or-error. The draft syntax shares core lane and pitch conventions with lanes-seq, with its own versioned document header and extensions.

## Expanding the profile

Add a feature when a score in the target corpus needs it, the intended rendering can supply a trustworthy label, and an original example demonstrates reconstruction in both directions. A remaining candidate is printed accidentals. Synthetic OMR datasets can require resolved stems for pitched events even when an interchange document leaves them unspecified.

To evaluate a proposed 99% coverage target, freeze the source collection before filtering, count all measures, then count those whose target notation survives conversion and reconstruction. Report unsupported features and their locations alongside the numerator and denominator. A representative corpus measurement remains future work. Recognition accuracy is a separate measurement on predicted scores.

## Canonical image transcription

The `scorelanes-image 1` training profile describes a system with part names hidden. It has one pitch convention on every staff. Read the letter, accidental and octave at the notehead using the displayed clef sign and line with its octave suffix temporarily set to zero. Retain the actual clef suffix in the declaration. A G2-1 staff showing C5 in ordinary treble position always has a C5 image token. Its MusicXML pitch is C4. A B-flat instrument displaying D4 always has a D4 image token, including when the exchange score carries an instrument interval of two semitones down.

Tuplet events use the same written duration, timing ratio and graphical group syntax as draft 0.4. For passages without ornaments, a target containing slurs and no changes of clef uses `scorelanes-image 2` and includes the engraved side on every span. Targets with no ornaments, slurs or clef changes retain the original header and bytes. Both use the canonical lane writer's ordering and spelling. Part names take their ordinal IDs and transposition declarations are forbidden. A pitch at the edge of the supported MusicXML range can yield an image octave of -1 or 10. The decoder applies the octave suffix once to each pitched member of that staff, retaining ties, spelling and chord order. Instrument intervals and names can be supplied as separate part context during MusicXML reconstruction.

Use `scorelanes_image.write_target(score)` to generate the training string and `scorelanes_image.read_target(text, transpositions={"P2": "-1,-2"})` to restore the score with known instrument context. The reader accepts only canonical text, including the terminating newline. The distinct image header prevents interchange readers from silently interpreting image octaves as MusicXML octaves.

## Printed directions and note marks

Draft 0.9 records each mark at a whole-note offset on a staff. A passage can contain both a worded tempo and a metronome unit, dots and numeric rate. A caption before a metronome in the same MusicXML direction stays attached to that mark. Free text and captions use JSON string escaping and retain Unicode.

```text
P1 s1 m1: rehearsal@0/1="C" above
P1 s1 m1: metronome@0/1="quarter.=72" above font-weight=bold caption="Andante"
P1 s1 m1: words@1/4="pizz." above
P1 s1 m1: dynamic@1/4="mp" below
P1 s1 m1: clef@1/2="F4"
P1 s1 m1: articulation@1/2="accent" v1.2 below
P1 s1 m1: fermata@3/4="normal" v1.1 above
```

Direction values distinguish rehearsal marks, general text, metronome indications and conventional letter dynamics. A rehearsal enclosure and ordinary bold or italic words can be explicit. The image profile uses the engraved side and omits default style options. Font family, point size, playback-only tempo, metric modulations and arbitrary MusicXML direction groups are outside this image profile. Existing navigation text retains its navigation spelling.

A note mark has a 1-based voice and chord-member address. Member 1 also addresses a single note or a rest. Fermata shapes are normal, angled and square. The articulations are staccato, staccatissimo, accent, strong-accent, tenuto and detached-legato. A timed clef must coincide with an event on its staff and retain the current octave suffix. It remains in effect in later measures until the next change. The image profile uses `scorelanes-image 6` when any of these marks occur. Passages using only earlier features keep the earliest applicable header.

## Printed size, head shape and right barlines

Draft 0.10 adds the visible size and shape of an individual chord member or single note.
`P1 s1 m1: size@1/4="small" v1.2` applies MusicXML cue-sized typography to the second member of that chord. An ordinary rest with a written type can carry the same size mark. The source pitches and durations remain ordinary events. A MusicXML playback cue is outside this profile.

`P1 s1 m1: head@1/4="diamond" v1.2 filled=no` records a pitched member's head shape and optional fill. The optional `parentheses=yes` records parentheses on the head. Only one size and one shape per member are allowed. The image writer omits a plain normal head with default appearance. A special right edge can use `bar=dashed`, `dotted`, `heavy`, `heavy-light`, `heavy-heavy`, `tick`, `short` or `none`. Documents requiring these features use `scorelanes-image 7`.

## Partial measures, hairpins and lyrics

Draft 0.11 introduces the following lines. Its canonical image header is `scorelanes-image 8` when any of these features is present.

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

A positive explicit length shorter than the meter applies to every voice of that measure. Each part in an aligned score declares the same lengths. The XML reader derives the length of an explicitly implicit short measure from its furthest occupied time, including rests and forwards across voices. A sparse lane alone retains the nominal meter. The writer emits an implicit measure, using a final forward when the declared length includes trailing silence.

A hairpin has one start (`crescendo` or `diminuendo`) and one `stop` on the same staff, at exact rational positions. Its endpoints may span measures. MusicXML pair numbers are local and normalized. One pair per staff may be open at a time. Niente circles, intermediate continuation marks and clipped spans are outside this profile. The engraver chooses the opening width. The image label records the engraved side at both ends.

A lyric is attached to a staff, onset, voice and one-based chord member. The quoted text preserves Unicode. `verse=2` selects the second verse. The first verse and a single syllable have no option. Other syllabic values are `begin`, `middle` and `end`. Word extensions use `extend=yes` for an untyped extension, or `start`, `continue`, `stop` for explicit endpoints. An extension-only attachment has empty quoted text. Multiple text fragments joined by elision, nonnumeric verse identifiers and custom typography are outside this profile.

## Shared time changes at measure boundaries

Draft 0.12 adds a score-wide declaration such as `m3: time=6/8`. The opening
`time=` line gives the meter at measure 1. The writer emits each subsequent
change once, before the parts and voices of its measure. The new numerator and
denominator apply to every part until the next change. Their written values
distinguish meters with equal duration, such as 3/4 and 6/8.

A complete-measure rest `R` occupies the active meter or the explicitly declared
partial length. Repeated identical MusicXML meters collapse to one state.
The profile accepts simple numeric time signatures shared by all parts, with
changes at measure entry. Simultaneous staff-specific meters, additive time
signatures, changes after music has begun within a measure, and the appearance
of cautionary signatures are outside this profile. The canonical image header
is `scorelanes-image 9` for excerpts containing a change. A cropped excerpt starts
with its effective opening meter and numbers its own measures from one.

## Printed one-measure repeats

Draft 0.13 adds a staff row for the printed single-slash repeat sign. For example, a pianist reads a new right-hand note while repeating the left hand in measure 2.

```text
scorelanes 0.13
time=4/4
P1 "Piano" key=0 clefs=G2,F4
P1 s1 v1 m1: E5=1/1
P1 s2 v1 m1: C3=1/2 G3=1/2
P1 s2 m2: %
P1 s1 v1 m2: G5=1/1
```

Write one ASCII `%` for each staff and measure displaying the sign. It refers to all voices of the immediately preceding measure on the same part and staff. A marked staff has no voice rows in that measure. Other staves keep their own music. Independent printed directions, entry clefs and barlines keep their usual rows. In canonical order, repeat rows appear in staff order immediately before the voice rows for that part and measure. A run of three printed signs has three rows. Identical passages printed as notes retain all their note rows. Beat repeats, patterns several measures long, and repeat barlines have different meanings. Only the single-measure, single-slash sign uses this row.

The canonical image header is `scorelanes-image 10` when the sign occurs. A crop beginning with the sign records it at `m1`, even when the previous notes are outside the image. When exporting playback, resolve the sign against the preceding staff in score order. The reference writer accepts that context as `write_xml(score, previous_score=preceding_excerpt)`. It reports missing context if the repeated notes cannot be resolved. The two measures must have the same effective length, including any partial-length declaration.

MusicXML uses a `measure-style` containing `<measure-repeat type="start">1</measure-repeat>` at the first marked bar. A stop belongs to the first ordinary bar after the run and can be omitted at the end of the part. The writer scopes each transition with the staff number and writes the repeated musical events for playback. On import, an unnumbered style applies to all staves. The hidden notes under a repeat supply playback. Their stem directions, beams and other engraving details have no separate rows. For repeats with a preceding measure in the excerpt, the reader checks the supplied voices, onsets, durations and pitches against that measure. Unsupported patterns or inconsistent playback produce an error. [MusicXML measure-repeat](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/measure-repeat/)

## Printed multiple-measure rests

Draft 0.14 records a numbered multiple-measure rest at the first logical
measure it covers. For example, this passage has six logical measures and
three printed measures.

```text
scorelanes 0.14
time=3/4
P1 "P1" key=0 clefs=G2
P1 s1 v1 m1: C4=3/4
P1 m2: R4
P1 s1 v1 m6: D4=3/4
```

`P1 m2: R4` applies to every staff in that part through measure 5, inclusive.
If only staff 2 shows the rest, use `P1 s2 m2: R4`. Use the part-wide row when
the same span applies to every staff. Order these rows by staff, after
one-measure repeat rows and before voice rows. The covered staff has no voice
or repeat rows in the span. Other staves and parts keep their own logical
measure numbers. A single complete-measure rest uses `R` in its voice row.
Separately printed complete-measure rests keep their separate rows.

Targets with a numbered multiple-measure rest use `scorelanes-image 11`.
MusicXML export writes `<measure-style><multiple-rest>4</multiple-rest></measure-style>`
in the opening measure, and a full-measure rest in each covered logical
measure. A staff-specific style uses the `number` attribute. Import accepts
the numbered horizontal-bar form, with each covered measure present in the
MusicXML. Spans must contain at least two full measures. Import checks for
overlap, partial measures or musical events beneath a rest. The historical
separate 1-/2-/4-bar symbols selected by `use-symbols="yes"` are outside this
profile. [MusicXML multiple-rest](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/multiple-rest/)
