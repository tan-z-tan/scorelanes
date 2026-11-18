# ScoreLanes draft 0.3

A document describes one score or contiguous excerpt. Each event has a written pitch or rest, a rational duration in whole notes, a starting time within its measure, and a part, staff and voice. A reader can reconstruct the excerpt with only the document. A missing lane contributes no events. Blank space in a voice and a printed rest have distinct representations.

## Headers and lanes

The first two nonblank lines are the version (`scorelanes 0.1`, `scorelanes 0.2` or `scorelanes 0.3`) and `time=<beats>/<beat-type>`. The meter applies throughout. Each part declaration gives its name as a JSON string, its key signature as a count of fifths from −7 to 7, and one clef per staff in staff order. For example, `P1 "Piano" key=-2 clefs=G2,F4` declares two flats and a grand staff. The key stores no assertion about major or minor mode. Clefs use G, F or C and a line number from 1 to 5.

Draft 0.3 adds a signed octave suffix on G and F clefs. For example, `G2-1` puts an 8 below the treble clef and `F4+1` puts an 8 above the bass clef. This changes how MusicXML pitches map to staff positions. Each pitch token retains the source MusicXML pitch. [MusicXML clef octave change](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/clef-octave-change/)

An optional part-wide `transpose=diatonic,chromatic[,octaves]` header preserves the interval from written MusicXML pitch to sounding pitch. Use signed integers and `_` for an unspecified diatonic interval. For example, `transpose=-1,-2` lowers the pitch by a diatonic step and two semitones. `transpose=_,-2,-1` lowers it by fourteen semitones. Compute the sounding pitch by adding the chromatic interval plus twelve times the octave interval to the MusicXML pitch. The clef has already determined where that pitch is engraved. Missing octave displacement defaults to zero. An absent transpose declaration is distinct from an explicit zero interval. The profile supports one constant interval for the whole part in an excerpt. Scope changes start another excerpt. [MusicXML transpose](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/transpose/)

Part declarations are numbered from P1 in score order. A lane line has the header `P1 s1 v2 m3:` followed by events separated by spaces. Staff, voice and measure indices start at one. Each part must include at least one lane in every measure, with the same measure count across parts. A (part, staff, voice, measure) row occurs once. Canonical output puts declarations first, then orders rows by measure, part, staff and voice, with each part's barline after its lanes. Part, staff and voice assignments remain stable across measures.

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

Explicit beam groups join adjacent pitched events of one lane within one measure. The written note value limits the number of levels. A chord carries its beam once, on the leading note in MusicXML. Omitted beam suffixes produce no MusicXML beam elements. To reproduce resolved synthetic labels, render the reconstructed score with automatic beaming disabled. Canonical output uses the earliest version that represents the document. [MusicXML beam values and levels](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/beam/)

## MusicXML conversion

The reference importer accepts the supported subset of uncompressed `score-partwise` 3.1 and 4.0 documents and emits 4.0. Each part starts with explicit divisions, key fifths, time, and a clef for each staff. The importer uses `backup` and `forward` to place events at rational onsets. The writer chooses integer divisions sufficient for every onset and duration in the part. Pitched events and ordinary rests have a written type and dots that agree with their duration. A complete-measure rest uses `rest measure="yes"` and the measure's duration. Each tie endpoint is present in both playback (`tie`) and notation (`tied`). [MusicXML notes](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/note/) · [Stems](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/stem/) · [Rests](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/rest/)

Round-trip equality means agreement on the declared musical fields, including unspecified versus explicit stem and barline values. Part IDs are renumbered in declaration order, divisions can change, and a writer can use a different sequence of cursor movements. Missing staff and voice numbers on imported notes default to one in this profile. Measure numbers run from one for each excerpt.

The importer covers a deliberately small exchange profile, including the checked-in MusicXML examples. Richer documents can contain metadata, page layout, printed accidentals, feathered beams, tuplets, lyrics, dynamics, staff-specific transposition, instrument doubling, repeats and mid-score attribute changes. Import currently reports those elements or attributes as unsupported. Import is all-or-error. The draft syntax shares core lane and pitch conventions with lanes-seq, with its own versioned document header and extensions.

## Expanding the profile

Add a feature when a score in the target corpus needs it, the intended rendering can supply a trustworthy label, and an original example demonstrates reconstruction in both directions. First candidates include tuplets, lyrics, printed accidentals and boundary state for changes of clef, key and meter. Synthetic OMR datasets can require resolved stems for pitched events even when an interchange document leaves them unspecified.

To evaluate a proposed 99% coverage target, freeze the source collection before filtering, count all measures, then count those whose target notation survives conversion and reconstruction. Report unsupported features and their locations alongside the numerator and denominator. A representative corpus measurement remains future work. Recognition accuracy is a separate measurement on predicted scores.

## Canonical image transcription

The `scorelanes-image 1` training profile describes a system with part names hidden. It has one pitch convention on every staff. Read the letter, accidental and octave at the notehead using the displayed clef sign and line with its octave suffix temporarily set to zero. Retain the actual clef suffix in the declaration. A G2-1 staff showing C5 in ordinary treble position always has a C5 image token. Its MusicXML pitch is C4. A B-flat instrument displaying D4 always has a D4 image token, including when the exchange score carries an instrument interval of two semitones down.

The writer uses one fixed version line and the canonical lane writer's ordering and spelling. Part names take their ordinal IDs and transposition declarations are forbidden. A pitch at the edge of the supported MusicXML range can yield an image octave of -1 or 10. The decoder applies the octave suffix once to each pitched member of that staff, retaining ties, spelling and chord order. Instrument intervals and names can be supplied as separate part context during MusicXML reconstruction.

Use `scorelanes_image.write_target(score)` to generate the training string and `scorelanes_image.read_target(text, transpositions={"P2": "-1,-2"})` to restore the score with known instrument context. The reader accepts only canonical text, including the terminating newline. The distinct image header prevents interchange readers from silently interpreting image octaves as MusicXML octaves.
