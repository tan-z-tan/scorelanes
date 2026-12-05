# ScoreLanes

**Sheet music notation for the AI era.** ScoreLanes writes each voice of each measure as one line of text. Language models can read, write and edit it with about a quarter of the tokens of the same score in MusicXML, and it converts to and from MusicXML.

- **Compact.** 3.8–4.2× fewer tokens than MusicXML in the examples below. See also [Why not ABC?](#why-not-abc)
- **Two-way MusicXML conversion.** Every supported feature survives a round trip through MusicXML 4.0. Anything outside the profile is reported with its location, never silently dropped.
- **One spelling per score.** The canonical form gives recognition and generation models a stable target.
- **Edits stay local.** One line per voice and measure, so a model can change a measure without rewriting the score.

The aim is to preserve the notation people use in everyday sheet music while making omissions measurable.

**Current version: draft 0.15.** It reads a defined subset of MusicXML 3.1 and 4.0 and exports MusicXML 4.0. Within that subset, conversion preserves written pitches, rhythm, voice and staff assignment, chord membership, octave-marked clefs, measure-entry changes of clef and shared time signature, part-wide key signature changes at measure entry or within a measure, part transposition, ties, closed same-lane slurs, arbitrary tuplet ratios and nested group boundaries, stem directions, beam levels and hooks including groups that span rests, complete-measure rests and numbered multiple-measure rests, right barlines, trills, turns, mordents, single-note tremolos, pre-note graces, printed one-measure repeats, repeat barlines, numbered endings, navigation directions, rehearsal marks, instruction text, printed tempos, fermatas on notes or rests, common dynamics and articulations, timed changes of clef, cue-sized typography, notehead shapes, additional right barline styles, partial measure lengths, closed hairpins and verse-aligned lyrics. The examples below demonstrate the token savings for these scores. Coverage of a representative music collection is still unmeasured.

![Two bars in 3/4. The upper staff has two voices and tied notes. The lower staff has a complete-measure rest followed by a dotted half rest.](examples/two-voices.png)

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

In the first two chords, the D stays tied while the other pitch changes. On the lower staff, both rests last three beats. `R` preserves the complete-measure rest in bar 1. The ordinary `r=3/4` preserves the dotted half rest in bar 2. [MusicXML for the same score](examples/two-voices.musicxml)

### Reading a beam group

![Two bars of piano music with upward and downward stems and short secondary beam hooks](examples/beam-study.png)

The upper voice starts with two sixteenths and an eighth. Their marks are `bb`, `ce`, `e`: both beams begin on the chord, the second beam ends on the next note, and the primary beam ends on the eighth. A short left-pointing hook in the first bar is `e<`; its right-pointing counterpart in the second bar is `b>`. [Read the complete score](examples/beam-study.scorelanes)

An eighth rest inside the same beam group is written `r=1/8{beam=c}`. The continuation belongs to the rest's rhythmic position.

### Key signature changes

`P1 m3: key=-2` sets part 1 to two flats at the start of measure 3. `P1 m3: key@1/2=0` sets it to zero fifths half a whole note into the measure. The following notes keep their written pitch names and spelling. [Key signature syntax](SPEC.md#changes-of-key-signature)

### Tuplets

![A quintuplet, a septuplet and a triplet containing a rest](examples/tuplet-study.png)

`C5=1/8*5:4` is a written eighth in the time of one tenth of a whole note. Five such eighths fill two quarter beats. Bracket endpoints and printed counts are independent of the timing ratio, including for nested groups. [ScoreLanes example](examples/tuplet-study.scorelanes) · [MusicXML](examples/tuplet-study.musicxml) · [Tuplet syntax](SPEC.md#tuplets)

### Octave clefs and transposing instruments

In the tenor and clarinet example, the tenor uses `clefs=G2-1` for the treble clef with an 8 below it. The clarinet uses `transpose=-1,-2` to sound a written D4 as C4. Both parts sound C4 on the first beat. [ScoreLanes example](examples/tenor-and-clarinet.scorelanes) · [Equivalent MusicXML](examples/tenor-and-clarinet.musicxml)

### Image training labels

For an image transcription with instrument names hidden, `scorelanes_image.write_target(score)` generates one target spelling. A note at the ordinary treble C5 position is always written C5, even under an octave-marked treble clef. The clef carries the octave sign once. Instrument context can be attached when converting back to MusicXML. [Image transcription rules](SPEC.md#image-training-targets)

## Versions

The specification is a draft and grows one minor version at a time: each version adds features and keeps every earlier document valid. A document declares the earliest version that represents it on its first line, such as `scorelanes 0.15`, and the converter reads every version up to its own. Each release is tagged in this repository as `v0.<minor>`. The [version table](SPEC.md#versions) lists what each version adds.

```sh
python3 scorelanes.py --version
```

## Try it

The converter uses Python 3.9 or later and the standard library. Run these commands from the repository root.

```sh
python3 scorelanes.py from-xml examples/two-voices.musicxml
python3 scorelanes.py to-xml examples/two-voices.scorelanes > piano.musicxml
python3 -m unittest discover -s tests -v
```

The reference importer reports unsupported markup. For example, a feathered beam produces an error with its part and measure so a caller can locate the exception. The specification describes the accepted inputs, the meaning of equality after conversion and the next coverage measurement. [Draft specification](SPEC.md)

## Token counts

Each column counts the **complete score** with the same tokenizer. The MusicXML is the paired reference export with indentation, declaration and comments omitted. It includes explicit staff and voice values. The ScoreLanes input is its canonical multiline spelling, and the script checks that it decodes to the same score as the MusicXML before counting. The ABC column counts a hand-written ABC 2.1 transcription of the same music ([beam study](examples/beam-study.abc), [two voices](examples/two-voices.abc), [flute and viola](examples/duet.abc)).

| Original example | Tokenizer | ScoreLanes | Compact MusicXML | ABC |
|---|---|---:|---:|---:|
| Piano, beam study | cl100k_base | 373 | 1,527 | 131 |
| Piano, beam study | o200k_base | 374 | 1,543 | 131 |
| Piano, two voices | cl100k_base | 207 | 877 | 106 |
| Piano, two voices | o200k_base | 208 | 885 | 106 |
| Flute and viola | cl100k_base | 198 | 746 | 76 |
| Flute and viola | o200k_base | 199 | 748 | 75 |

These are general-purpose text tokenizer counts. The ratios depend on the music, the writer and the tokenizer. A model trained on score-specific tokens can be benchmarked separately. Reproduce the table with the optional benchmark dependency using `uv run --python 3.11 --with tiktoken==0.14.0 benchmark.py`.

## Why not ABC?

ABC notation is about half the length of ScoreLanes in the examples above. ScoreLanes accepts that cost to keep four properties that matter when a model reads, writes or is trained on scores:

- **Every token means the same thing wherever it appears.** `F#5=1/8` is an F-sharp eighth note regardless of the key signature, an earlier accidental in the bar, the unit length or the previous note. In ABC, the same `f` can sound F or F-sharp depending on the key and on accidentals earlier in the bar, and the same `f2` changes length when the `L:` header changes. In ABC a misread accidental changes the later notes of its bar and a misread header changes every later note; in ScoreLanes the damage stays in one event.
- **One spelling per score.** ABC lets the writer choose the unit length, spacing, voice layout and beam grouping, so one page has many correct transcriptions. ScoreLanes defines a single canonical text, which gives a recognition or generation model one target instead of many.
- **Measure-local lines.** ABC writes each voice as a stream through the piece and overlays voices on one staff with `&`. ScoreLanes gives each voice of each measure its own line, so a model can read or replace one measure of one voice without touching the rest.
- **Two-way MusicXML conversion.** ScoreLanes records what MusicXML needs to reproduce the printed page, including stem directions, beam levels and hooks, tuplet brackets, one-measure repeats and key changes, and converts back to the same score. ABC has no standard way to write per-note stem directions or explicit beam levels.

We measured spellings that would shorten ScoreLanes, such as carrying a duration over from the previous note, omitting stems that follow the default direction, durations in integer sixteenths, omitting part, staff and voice numbers when there is only one, omitting ordinary barlines and grouping beamed notes by adjacency. Together they reach about 1.1–1.4× the ABC length on these examples. Most of the saving comes from rules that omit a value when a condition holds, and a small change elsewhere in the score can then change many later tokens. Draft 0.15 keeps every value explicit.

## Origins

ScoreLanes develops the measure-and-voice organization of lanes-seq into a standalone score format. This repository contains a newly written specification and converter. The short pieces were composed for the examples. MuseScore 4 engraved the 3/4 piano image. The beam study was engraved with musicxml-layout. The mapping follows the public [MusicXML 4.0 reference](https://www.w3.org/2021/06/musicxml40/).

## License

The specification and documentation (`SPEC.md`, `README.md` and the example scores and images) are licensed under [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/). The converter, tests and scripts are licensed under the [MIT License](LICENSE).

MusicXML is a registered trademark of MakeMusic, Inc. ScoreLanes is an independent project and is not affiliated with or endorsed by MakeMusic.
