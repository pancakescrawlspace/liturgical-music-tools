# liturgical-music-tools

Scripts for liturgical choir scores written in MuseScore 4: from the `.mscz`
to MusicXML, LilyPond and PDF, with a check of the PDF against the score;
videos and practice MP3s; and transcription from PDFs and scans of the chant
books. They use the Python standard library only, except where a section says
otherwise (numpy for `video-audio.py` and `verse-video.py`, and more for the
transcription tools).

The tools are meant to be the `tools/` folder of a score repository, as a git
submodule:

```sh
git submodule add https://github.com/pancakescrawlspace/liturgical-music-tools.git tools
ln -s tools/church_style.ily tools/church_style_koor.ily .
```

Run them from that repository's root (`tools/rebuild-score.py NAME`): they
take the repository as the folder above their own. What a score repository
holds besides its scores, and the pipeline as a whole, are in
[WORKFLOW.md](WORKFLOW.md):

- `church_style.ily` (and `church_style_koor.ily`), the house style, linked
  into the root, where LilyPond finds them;
- `transcription/pdf/` and `transcription/scan/`, the note texts of
  transcribed scores (see "Transcribing a PDF" and "Transcribing a scan of
  square notation");
- `rebuild.toml`, scores joined into one PDF (see "Rebuilding a score");
- `split-words.txt`, words split for a melisma (see "One staff per voice in
  MuseScore");
- `references/`, the downloaded sources (not in git).

## Shared modules

The scripts (named with hyphens, `voice-explode-mscz.py`) are command-line
front ends; what more than one of them needs is in modules (named without,
so they can be imported), in this folder:

| module      | what's in it                                                                 |
|-------------|------------------------------------------------------------------------------|
| `mscz.py`   | reading and writing `.mscz` files (`Mscz`), running MuseScore, note lengths |
| `voices.py` | a voice's notes in time (`timeline`), and the names of the voices           |
| `colors.py` | colouring a voice for the spotlight videos                                  |
| `mixer.py`  | the mixer in `audiosettings.json`: sounds, volumes, soundfont presets       |
| `video.py`  | video export, video sizes, and finding where a video's audio starts        |
| `lyrics.py` | lyric syllables and melisma lines; the words of `split-words.txt`           |

`Mscz` keeps every file in the `.mscz` as it was and writes them back in the
same order, through a temporary file, so a script can write over its input.
A script changes the score either as XML (`Mscz.xml()` / `set_xml()`, which
ElementTree writes in its own layout) or as text (`text()` / `set_text()`,
with regular expressions, where the file should otherwise stay as MuseScore
wrote it: `score-reflow.py` and the small `mscz-*` tools).

The scripts in `transcribe-pdf/` and `transcribe-scan/` are self-contained.

On 2026-11-07 the scripts were restructured onto these modules. Before, the
`.mscz` handling was written out in each script, and three scripts loaded
`voice-explode-mscz.py` itself to borrow its colour and mixer code. Every
script was checked against the version before: the same output, messages
and exit status for every score (voice splits, colourings, reflows, the
`mscz-*` tools), the same `.ly` and MusicXML from `rebuild-score.py` and the
same note checks, and frame-for-frame identical videos. The one difference
meant: `rebuild-score.py` refuses a `.ly` not made by it (a hand-made one)
with a message, where it crashed.

## Rebuilding a score (`rebuild-score.py`)

Runs the whole pipeline for one or more scores: MusicXML export with
MuseScore, `musicxml2ly`, the hand edits, LilyPond, and the note check
below. A score without time signatures is refused (see "Free-meter
scores").

```sh
tools/rebuild-score.py cheruvimskaya_kastorskij obikhod/moleben_kanon_bogoroditse
tools/rebuild-score.py znamenny/svete_tihij_znamennyj
```

A score in a subdirectory gets its outputs next to it; LilyPond finds
`church_style.ily` in the root through its include path (`-I`).

The hand edits come from the current `.ly`: the `\include`, the hand-edit
comment, the `\header` title/subsubtitle and the line-break spacer. The
`subtitle` and `composer` come from the score's Subtitle and Composer texts
on every rebuild. Other
`% hand edit:` lines stop the script before it replaces the `.ly`. Lyric
syllables underlined in the score (stressed syllables) become
`\markup \stressed`, a red underline from `church_style.ily`. A score of several staves
whose bottom staff has lyrics gets more room between systems (padding 4
staff spaces instead of 1). Exit
status 0 means done, 1 means a note check found differences, 2 means a step
failed.

Scores joined into one PDF, such as the eight tones of a melody one per page,
are listed in `rebuild.toml` in the repository's root; when any of them is
rebuilt, the joined PDF is made again with `qpdf`:

```toml
[[join]]
scores = "FOLDER/NAME_t{}"           # {} stands for each of the numbers
numbers = [1, 2, 3, 4, 5, 6, 7, 8]   # optional; 1 to 8 if left out
pdf = "FOLDER/NAME_all.pdf"
```

## Videos with reflow (`score-reflow.py`, `score-video.py`, `video-audio.py`)

Two steps, plus a third for other audio, so that each can be run (or
redone) by itself:

1. `score-reflow.py` writes a copy of the score laid out as with "Reflow to
   fit video resolution" in MuseScore's export dialog, which the command line
   can't select. The copy goes into `--out-dir` under the score's own name;
   the score itself isn't touched.
2. `score-video.py` exports a score to MP4 as it is, next to it (or into
   `--out-dir`). It warns if the page doesn't match the video, i.e. the score
   wasn't reflowed for that `--resolution`. The video has the score's own
   audio, AAC at about 125 kbps.
3. `video-audio.py` replaces that audio by the audio of another score of
   the same music, the audio score, at 320 kbps (Apple's AAC encoder, 48
   kHz), the picture untouched. For a video score `X.mscz` it takes `X.mp4`
   next to it and the audio score `audio/X.mscz` next to that (or in
   `--audio-dir`: `--audio-dir .` takes the original scores, from the
   repository root, so the video gets its own audio again at 320 kbps).
   This is how a spotlighted video gets its picture from two staves and
   its sound from a staff per voice (see "One staff per voice in
   MuseScore" below).

`video-audio.py` exports both scores as WAV. MuseScore's audio starts after
the title card, 3.0418 s into the video at the defaults; the script finds
that moment, to the sample, by cross-correlating the video's audio with the
video score's own WAV, and puts the audio score's WAV in there. (Matching
the video against the audio score directly doesn't work: its sounds differ,
and that was off by up to 0.17 s.) The moment goes into the MP4's metadata
(comment `video-audio.py start=3.041814`), so the script can run again on
its own, e.g. after a change in the audio score's mixer; a video without
that comment whose audio isn't the video score's is refused. A warning
says when the two scores don't last equally long, i.e. their timing
differs. YouTube
re-encodes every upload anyway (its recommendation is AAC at 384 kbps), but
from a better source. Above 320 (the maximum of Apple's encoder, `aac_at`,
macOS only) `--audio-bitrate` gets ffmpeg's own AAC encoder, which treats
the bitrate as a ceiling: 384 gave only 261 kbps, so 320 is the default.

The reflowed copy stays next to its video, so the video can also be made
again from MuseScore itself: open the copy, File > Export > Video, with
"Reflow to fit video resolution" off (the copy is reflowed already). Details
are in [WORKFLOW.md](WORKFLOW.md) under "MuseScore command line".

```sh
tools/score-reflow.py --out-dir /tmp/video cheruvimskaya_kastorskij.mscz   # 1080p
tools/score-video.py /tmp/video/cheruvimskaya_kastorskij.mscz              # 24 fps
tools/score-reflow.py --out-dir /tmp/video --resolution 720p cheruvimskaya_kastorskij.mscz
tools/score-video.py --resolution 720p --fps 30 /tmp/video/cheruvimskaya_kastorskij.mscz
tools/video-audio.py --audio-dir . /tmp/video/cheruvimskaya_kastorskij.mscz   # own audio, 320 kbps
tools/score-reflow.py --out-dir /tmp/video --staff-scale 0.7 bwv4.8_tenor.mscz
```

Give both steps the same `--resolution`. `--system-per-page` gives each of
the score's lines a page of its own (its line breaks become page breaks),
provided the staves are small enough for a line to fit the width; MuseScore
splits a line that doesn't. `--measures-per-page N` sets the pages
itself: the score's line breaks go, and a page break comes after every N
measures, the rest on the last page. `--staff-scale` makes the staves
smaller in the copy, for a system that is taller than the frame: four
staves with two lines of text each (the Bach chorales split by
`voice-explode-mscz.py`) need about 0.7. It also makes them larger, for a
system that fills only part of the frame, with `--top-margin` and
`--side-margin` (inches) instead of reflow's margins (none at the top, the
score's own 0.59 in at the sides). Two staves with lyrics get
`--staff-scale 1.4 --side-margin 0.2 --top-margin 0.18` (chosen 2026-10-21):
the system then fills the frame, centred (16-84 % of its height in a set of
eight short free-meter scores, against 7-56 % before). The width sets the
limit: at 1.7 the lyrics of the longest line ran together, and 1.4 keeps its
melisma line only with the narrower side margins. A very wide measure (31/8)
may need reflow's own size: at 1.4 its hyphens touched the syllables. A top
margin of 0.68 in alone centres the system at its old size, but leaves too
much room above it.

Two measures a frame, for scores of short free-meter measures:
`--measures-per-page 2 --staff-scale 0.8 --side-margin 0.2 --top-margin 0.89`.
At 1.4 most two-measure lines didn't fit, so each frame showed one measure.
Whether N measures fit can be checked with MuseScore's measure positions
(`mscore -o X.mpos`: every measure on its page, each page one line). The top
margin centres the line: without it, it sat at 10-50 % of the height.

## Videos from a config (`make-videos.py`)

`make-videos.py NAME` makes a score's videos from its config: `NAME.toml`
next to `NAME.mscz`, on top of the folder's `defaults.toml` if there is one,
on top of the house sounds in `tools/video-defaults.toml` (the table under
"One staff per voice in MuseScore"). It runs the scripts here, printing each
step; `--dry-run` only prints them, `--only single|set` makes one kind,
`--voice VOICE` only that voice's video of a set, `--no-export` the scores
but no MP4s.

```toml
[score]                        # the PDF (rebuild-score.py), in the same file
repeat_count = false           # no "N×" over a repeat of three or more
subtitle_size = 15             # the subtitle in pt (default 12; the title is about 17.5)
lyrics_size = 18               # the lyrics in pt (default 14), still in the house font;
                               # not with score_fonts
lyrics_min_distance = 1.2      # at least this many staff spaces between words (default 1.6),
                               # for large lyrics on a full line
frame_size = 22.5              # text frames, the words not set to music, in pt (default 16)
title_size = 22                # the title in pt (default about 17.5), still bold Helvetica;
                               # not with score_fonts
breves_like_halves = true      # breves (and the note before each) spaced like half notes, so
                               # they sit centred and the text under them stays with the
                               # next words
page_count = 2                 # the PDF on that many pages (as when an indented section
                               # start would leave a last line on a page of its own)
brace = true                   # the staves joined by a curly brace, not the bracket
title_centered = true          # with a subsubtitle: title still centered, the subsubtitle
                               # flush right on the same line
score_fonts = true             # title, subtitle, composer and lyrics in the score's own fonts
                               # and sizes, not the house style (Arial 22/14/18, say)
section_indent = false         # a section's first system not indented, like the score's first
line_breaks_inside = ["1:15"]  # a line break inside m1, before its 15th soprano note
                               # (mscz-split-measures.py's M:K), the .mscz left one measure;
                               # M counts on through section breaks. Accidentals are printed
                               # again after the break
page_breaks_inside = ["6:14"]  # likewise a page break

[video]                        # for both kinds
reflow = { staff_scale = 0.8, side_margin = 0.2, top_margin = 0.89, measures_per_page = 2 }
                               # score-reflow.py's options; also system_per_page,
                               # no_indent (true) and lyrics_min_distance
verses = true                  # verse-video.py instead of score-video.py
keep_measures = 16             # only the first 16 measures (mscz-keep-measures.py)
split = { at = ["29:6"], line_breaks = "2,4,29a,29" }  # mscz-split-measures.py, on a copy
leave_out_sections = [10]      # without section 10 (mscz-leave-out-sections.py; sections
                               # counted from 1, as the section breaks divide the score)
lyrics_size = { measures = [26], size = 12 }           # mscz-lyrics-size.py, after the reflow
resolution = "1080p"           # and fps = 24: the defaults

[video.single]                 # NAME.mp4 next to the score, its own sound...
instrument = "Arachno-SoundFont-1.0:Grand Piano"       # ...or this one (mscz-set-sound.py)
volume_db = 0.1
out = "video/NAME_choir.mp4"   # the MP4 there instead (from the repository root)
# reflow = {...}               # another reflow for this kind only

[video.set]                    # video/NAME.mp4 and video/NAME_VOICE.mp4
spotlights = ["bass"]          # the voices with a video (default: all; [] none)
whole = false                  # no whole-score video
lyrics_under_voice = true      # in a voice's video, the lyrics under its staff only
                               # (a score with a staff per voice; voice-color-mscz.py)
minus = true                   # also video/NAME_VOICE_minus.mp4 per voice, for practising:
                               # the others in piano as in the whole-score video, the voice
                               # silent (voice-explode-mscz.py --mute) and in grey #a0a0a0,
                               # its lyrics black (verse-video.py --plain-voice-lyrics)
# piano = "...", whole_db = 0.1, reflow = {...}: instead of the house's

[video.set.voicing]            # where a voice's notes are elsewhere: in m5, the soprano is the
                               # top notes of staff 1 voice 1's chords, the alto the others
                               # (a single note is both), the tenor staff 1 voice 2, the bass
                               # staff 2 voice 1 (the women's staff holds three voices there,
                               # the men rest); --voicing for voice-explode-mscz.py and
                               # voice-color-mscz.py
5 = { soprano = "1.1:top", alto = "1.1:lower", tenor = "1.2", bass = "2.1" }

[video.set.voices]             # the house's sounds, changed (the names are the voices')
alto = { piano_db = 2.1 }      # also instrument and db
men = { like = "bass" }        # a voice the house table doesn't name

[video.set.variants.strings]   # the spotlight videos again, video/NAME_VOICE_strings.mp4,
instrument = "Arachno-SoundFont-1.0:Strings Ensemble 1"   # with this behind the voice
db = { soprano = 3.0, alto = 2.3, men = -0.5 }
```

A kind is made when the config has its table, if empty. The preparation
steps (`keep_measures`, `split`, `leave_out_sections`, in that order, so the
measure numbers of the first two are the score's own; `lyrics_size`'s are the
copy's) make a temporary copy, also in a dry run, since the voices are named
from it (a staff can have one voice in some measures and two in others).
Checked on 2026-11-07: from the configs it reproduced every video and audio
score made by hand before, byte for byte, and seven videos (both kinds, each
kind of extra step) frame for frame.

## Smaller lyrics in a crowded measure (`mscz-lyrics-size.py`)

Sets the font size of every syllable in the given measures (counted from
1), as the syllables' own property, so the style stays as it is. For a
video, where the reflow can put a long measure on a line of its own and
its lyrics then run together.

```sh
tools/mscz-lyrics-size.py /tmp/zv/score.mscz 26 12   # in place
tools/mscz-lyrics-size.py score.mscz 10,26 12 copy.mscz
```

## Extender lines for every melisma (`mscz-melisma-lines.py`)

A melisma gets an extender line, never hyphens; hyphens only mark syllable
breaks. MuseScore draws the line only on a word's last syllable, so a
syllable held over several notes inside a word shows hyphens up to the next
syllable. This script ends the word after such a syllable, gives it the line
to its last note and starts the next syllable as a new word («sme - - king»
becomes «sme ___ king»), in every staff, voice and verse; notes tied to the
one before are no melisma. Only those `<Lyrics>` change. It prints each split
as a line for the repository's `split-words.txt` (see `lyrics.py`); `--check`
only reports, with exit status 1 if there is a melisma to convert. The
transcription tools (`satb_scan.py`, `satb_pdf.py`, `ison_score.py`,
`make-score.py`, `notes_musicxml.py`) write scores this way themselves.

```sh
tools/mscz-melisma-lines.py --check score.mscz   # report only
tools/mscz-melisma-lines.py score.mscz           # in place; then rebuild-score.py
tools/mscz-melisma-lines.py score.mscz copy.mscz
```

## A hidden tempo (`mscz-set-tempo.py`)

Puts a hidden tempo marking at the start of a score (replacing one already
there), so its playback, videos and MP3s run at that tempo instead of
MuseScore's default ♩=120. The layout and the PDF stay the same; the
MusicXML gets a `<sound tempo>`. BEAT is `quarter` or `half`. In
`transcription/pdf/NAME.json` the key `"tempo": ["half", 120]` has
`transcribe.py` add it (`blagoslovi_dushe_demestvennyj`, 2026-11-01: in
halves and breves, it took 24½ minutes at ♩=120; 12¼ at 𝅗𝅥=120).

```sh
tools/mscz-set-tempo.py znamenny/blagoslovi_dushe_demestvennyj.mscz half 120   # in place
tools/mscz-set-tempo.py score.mscz quarter 60 copy.mscz
```

## Faster recitation (`mscz-recitation-tempo.py`)

In a long run of quarter notes (the words recited on one note), the quarters
are sung shorter than written. This script makes playback do the same while
the page keeps the quarters: a run of more than 10 quarter notes in the
soprano, whatever their pitches, gets a hidden tempo marking at 1.5 times the
tempo at its first note (♩=180 at the default ♩=120), and the note after it
one back to the tempo before, so the cadence's halves keep their length.
`--factor` sets another speed-up; 2, the recitation as eighths, was too steep
(tried 2026-11-22). Playback, videos and MP3s follow; the PDF stays the same
(checked: identical), and the MusicXML gets a `<sound tempo>` per marking.

```sh
tools/mscz-recitation-tempo.py score.mscz        # in place
tools/mscz-recitation-tempo.py --more-than 8 --factor 1.25 score.mscz copy.mscz
```

Every voice must move in quarters with the soprano through a run (a tempo
marking speeds up all of them), else the run is refused. Runs stop at repeat
and section boundaries, and a repeat starting inside one gets a marking at its
start too, so the tempo is right after the jump back. Hidden tempo markings after
the first note count as the script's and are replaced on the next run, so it can
run again after the score changes; visible ones stay, and so does a hidden tempo
at the start (`mscz-set-tempo.py`), which is the base tempo (else ♩=120).

## Free-meter scores (`mscz-add-hidden-timesig.py`)

A MuseScore score with no time signature, only measures of custom length
(chant-style psalm tones), exports MusicXML without any `<time>` element.
`musicxml2ly` then emits no `\time`, and LilyPond rebars everything as 4/4.
`mscz-add-hidden-timesig.py` adds a hidden time signature wherever the
measure length changes, without courtesy signatures, so MuseScore's layout
stays exactly the same. The MusicXML export then carries
`<time print-object="no">`, which `musicxml2ly` turns into
`\time 14/4 \omit Staff.TimeSignature` etc. It refuses scores that already
have time signatures.

```sh
tools/mscz-add-hidden-timesig.py score.mscz                 # in place
tools/mscz-add-hidden-timesig.py score.mscz copy.mscz
```

Run it once on a new free-meter score.

## Line breaks inside a measure (`mscz-split-measures.py`)

The measures of a free-meter score are long, and a printed sheet may break a
line in the middle of one. MuseScore and LilyPond only break at barlines, so
the measure is split there in the `.mscz`, as MuseScore's "Split measure
before selected note" does, with an invisible barline at the split.

```sh
tools/mscz-split-measures.py copy.mscz 4:8 8:4 --line-breaks 2,4a,6,8a,9
```

When only the choir print should have that layout, leave the score alone and
put the splits and breaks in a `layouts.txt` (see `koor-variant.py`): the
choir print is then made from a split copy, and the 14pt score keeps its own
line breaks.

`M:K` splits measure M before its K-th soprano note (both counted from 1, M as
MuseScore numbers it). The split is made at that moment on both staves; it
is refused if a note in another voice, or a slur, crosses it. Both halves get
a hidden time signature, and the second half is excluded from the measure
count (Measure properties in MuseScore), so the measure numbers don't change:
MusicXML gives it the number `X1`, and `rebuild-score.py` resets LilyPond's
bar number after the invisible barline (`\set Score.currentBarNumber`).
`--line-breaks` replaces all line breaks: the measures after which a line
breaks, `4a` being the first half of split measure 4, and `4b` its second
part when it is split twice (`4:11 4:22 --line-breaks 2,4a,4b`). A start
repeat stays with the first half of a split measure and an end repeat goes
with the second, so the repeat still spans the whole measure. The score is
changed in place; MuseScore opens it normally (the halves show as two
measures). The video and practice-MP3 tools haven't been tried on split
scores.

Splitting by hand in MuseScore works too, but then the halves also need
their hidden time signatures and the second half "Exclude from measure
count", which the script does in one go.

`musicxml2ly` warns "Overfull measure?" and "Negative skip" for a split
score; `rebuild-score.py` hides those warnings, since the notes come out
right (the note check confirms it).

## The harmony under every chord (`analyse-harmony.py`)

Makes `NAME_analysis.pdf`: the score's PDF with two lines of labels below the
bottom staff, chord names (`Fm/A♭`) and Roman numerals (`vi6`). For getting to
know the harmony, and for finding transcription mistakes.

```sh
tools/analyse-harmony.py cheruvimskaya_kastorskij        # the PDF and a report
tools/analyse-harmony.py --report cheruvimskaya_kastorskij   # the report only
```

It reads the chords from `NAME.musicxml` and puts the labels into a copy of
`NAME.ly`; the score's own files are not changed. `rebuild-score.py` renews a
`NAME_analysis.pdf` that is already there. Every moment a note begins gives a
chord, of everything that sounds then, so passing notes get labels too.
Chords are named by the notes as spelled. What is no triad or seventh chord gets
a question mark, in orange, or in red if one letter occurs in two forms (C and
C♯), which is probably a mistake; the report gives their notes. A wrong note that makes another
ordinary chord is not marked.

The settings are in an `[analysis]` table: the house's in
`analysis-defaults.toml`, which explains them, then the folder's `defaults.toml`,
then `NAME.toml`, each on top of the one before:

```toml
[analysis]
lines = ["names", "numerals"]   # or one of them
minor = "own"                   # minor passages from their own tonic (i), or "relative" (vi)
repeat_labels = true            # false: only where the chord changes
key = "f"                       # NAME.toml only: F minor (a capital is major)
keys = ["12 Ab", "20:3 f"]      # another key from m12, and from m20's 3rd soprano note
```

Without `key`, it is the major key of the key signature, or its relative minor
if the piece ends on that chord and it sounds longer than the major tonic's. The
report says «check» when the last chord isn't the tonic.

The page breaks and `page_count` of the original are dropped, since the systems
are taller. The systems stay those of the original; where the labels make a line
too long for the page, the whole score is made smaller until it fits (the tool
says so; it measures the PDF with `mutool`). LilyPond checks at every barline that the labels are in step with the notes; if
not, the tool fails. Not supported: a score with `breves_like_halves`.

Checked on 2027-01-01 against music21 on 77 scores: the same notes in all 10,002
chords compared.

## Checking the PDF against the score (`check-pdf-notes.py`)

Checks that a LilyPond PDF shows the same notes as the `.mscz` it came from,
with the `.mscz` as ground truth. It reads the PDF itself (through
`mutool draw -F trace`, so `mutool` must be on `PATH`), not the MusicXML or
`.ly`, so it also catches mistakes made by the conversion. It compares every
voice note by note (pitch with spelling, duration and dots, measure), the
number of measures, the length of every measure and every slur.

```sh
tools/check-pdf-notes.py cheruvimskaya_kastorskij.mscz cheruvimskaya_kastorskij.pdf
# several pairs at once
tools/check-pdf-notes.py $(for s in A B C; do echo $s.mscz $s.pdf; done)
```

Exit status 0 means everything matches, 1 means differences (listed as
`PROBLEM:` lines) and 2 means the score uses something the checker can't read
yet. The check is written for the two-staff SATB layout: two voices per
staff, whole notes down to sixteenths, dots, slurs. A staff with a single
voice in the `.mscz` (the men of a three-voice score) is read as one voice
whatever way its stems go, with its slurs on either side. Eighths and
sixteenths are read from their flags or beams (one per halving), and the beam
groups themselves aren't compared: the `.mscz` doesn't store them, MuseScore
beams by the time signature as it lays out. A chord within a voice (the
bass's octaves) is compared as a whole. Stemless whole notes can't show their
voice, so a column of three or more is read as voice 1 on top and voice 2 for
the rest; a score that splits them differently gets a `PROBLEM:`, not a pass.
A staff silent for a whole measure (a measure rest in the `.mscz`, with no
notes beside it in that staff) is checked too: the PDF must have a whole,
breve or longa rest in the same measure of the same staff, and nowhere else
(since 2026-11-27). Other rests, ties, tuplets, a slur end without a start in
its voice, a staff with neither notes nor measure rests in one of its
systems, and other layouts give exit status 2 rather than a false pass.

Staff lines are the horizontal lines as thick as the longest one, five or more
to the same extent: a box round a text has two lines of that thickness too
(a reader's line in a boxed text crashed the check until 2026-12-20).

Stems must follow the voices: up in voice 1, down in voice 2. A stem
direction forced against its voice in MuseScore (`StemDirection` down in
voice 1 or up in voice 2, in a measure where the staff has both voices) is a
`PROBLEM:`, and so is a column in the PDF whose two notes have their stems the
same way. Such a note was usually entered in the wrong voice and moved later
with its stem left as it was. Fix it in MuseScore by setting the note's stem
direction back to Auto in the Properties panel. A forced direction that
agrees with the voice changes nothing and passes.

A measure without a `len` attribute takes its length from the time signature
in force; MuseScore leaves `len` out when the two agree. A measure excluded
from the measure count (the second half of a split measure, see
`mscz-split-measures.py`) counts as part of the one before, since the
invisible barline between them doesn't show in the PDF.

## One staff per voice (`voice-explode-ly.py`)

Splits the two-voice staves of a `.ly` into one staff per voice, so Women
and Men become Soprano, Alto, Tenor and Bass. It writes a new `.ly` and
leaves the original alone.

```sh
tools/voice-explode-ly.py cheruvimskaya_kastorskij.ly /tmp/kastorskij_satb.ly
tools/voice-explode-ly.py --single-lyrics --names "S,A,T,B" in.ly out.ly
```

It reads the musicxml2ly layout of `rebuild-score.py`'s scores: music in
variables and `\context Voice` / `\new Lyrics \lyricsto` blocks in the
`\score`. Each multi-voice staff is copied once per voice with the other
voices taken out; the rest of the staff (overrides, the line-break spacer)
goes into every copy. The music loses its two-voice layout (`\voiceOne`,
`\oneVoice`, `\stemUp`, the `\U`/`\D` stem macros, forced directions like
`^\fermata`), and its spacer rests become real rests (`s4` → `r4`, `s1*31`
→ `R1*31`).

Staff names: "Alto, Tenor" or "S/A" is split per voice; otherwise two
two-voice staves become Soprano, Alto, Tenor, Bass, and anything else
"Women 1", "Women 2"; `--names` sets them all. Every voice without lyrics of
its own gets a copy of the soprano's lyrics (attached to the soprano, so in
the soprano's rhythm), except a voice that only rests; `--single-lyrics`
leaves them under the soprano only. Clefs stay as they are, so the tenor
keeps the bass clef, unless `--tenor-treble8` gives it the octave treble
clef (`\clef "treble_8"`; the tenor is the upper voice of a bass-clef staff
with several voices). Scores whose staves are built by a music function
(a hand-written `\choir`, say) aren't read.

## One staff per voice in MuseScore (`voice-explode-mscz.py`)

The same split for a `.mscz`, written as a new `.mscz`: each voice becomes
a part (instrument) of its own, so it has its own mixer channel, e.g. for
a video in which one voice stands out.

```sh
tools/voice-explode-mscz.py cheruvimskaya_kastorskij.mscz /tmp/kastorskij_satb.mscz
tools/voice-explode-mscz.py --spotlight alto cheruvimskaya_kastorskij.mscz /tmp/kastorskij_alto.mscz
tools/score-reflow.py --out-dir /tmp/video /tmp/kastorskij_alto.mscz
tools/score-video.py /tmp/video/kastorskij_alto.mscz
```

Voice 1's staff keeps the title frame, line breaks, voltas and repeat
counts; the other voices get the clefs, key and time signatures and
barlines, and rests wherever they had nothing. Forced stem directions go,
a fermata below becomes a fermata above, and a voice gets a copy of a
fermata from another voice on its staff when it starts a note or rest at
the same moment. Dynamics are copied the same way: MuseScore plays a
dynamic for every voice of its staff (unless it's set to its own voice
only), so the alto needs the soprano's *p*. Until 2026-10-22 they weren't
copied, and only the voice they were attached to followed them. Brackets grow to cover the new staves.

Names work as in `voice-explode-ly.py` (`--names` for all new staves). The
mixer name is always set; the staff names only when the staff had them.
A score for three voices on two staves, soprano and alto on the women's
staff and one voice on the men's, becomes three staves: the staff of two
voices is Soprano and Alto (Tenor and Bass if it's the bass-clef staff), the
single-voice staff keeps its part (mixer) name, Men, which is also the name
for `--spotlight` and for `voice-color-mscz.py`. (Until 2026-10-30 those two
became "Women 1", "Women 2", and `voice-color-mscz.py` called the men
"Baritone", the staff's long name.)
Lyrics are copied by position, not attached to the soprano's rhythm as in
LilyPond: a note without lyrics, on a single-voice staff too, gets those of the first voice in the score
with lyrics at the same moment, so a syllable that falls while the voice
holds an earlier note is lost (`--single-lyrics` copies none). Each syllable
is held until the next one, so every note has a syllable or a melisma
line: the copies get the voice's own lines, over its notes up to its next
syllable, and none on a single note. Where a voice has a melisma the
soprano lacks, a word-internal syllable is split as in the house style
("sme ___ king"); where it lacks the soprano's melisma, a word split for
it is joined again ("of-fer" on one note), but only if that split is in
`split-words.txt`, since the score can't tell "sme ___ king" from
"U ___ roep". Add a new score's word-internal melisma splits there.

`split-words.txt` lives in the score repository's root (a repository
without one has no such splits). One line per split, `|` at the split and
`-` between the other syllables, `#` for comments; case, hyphens and
punctuation don't count:

```
# NAME (the score)
sme|king          # "smeking": sme ___ king
a-vond-of|fer     # "avondoffer": a-vond-of ___ fer
ge|boor           # "geboorte", split twice: ge ___ boor ___ te
boor|te
```

The tenor (a voice named Tenor, or the upper voice of a bass-clef staff)
gets the octave treble clef; `--tenor-bass` keeps its clef.

`--spotlight VOICE` sets all other parts in the mixer to `--background-db`
(default -12 dB, as in `practice-mp3.py`; the mixer's slider stops at
+12, but MuseScore plays more from the file) and `--spotlight-db` the
spotlighted voice (default: unchanged), so both can go down together
when the background would need more than +12. Without `--spotlight`,
`--volume-db` sets every part (the whole-score video). MuseScore's
audio and video exports, also from the command line, use those settings.
Tuplets and grace notes are refused.

`--voicing M:VOICE=S.V[:top|:lower]` (repeated) is for measures whose voices
aren't one to a voice of the staff. In measure M (every measure in the file
counted from 1), VOICE's staff gets the notes and rests of staff S, voice V
(both from 1) instead of its own voice's, keeping its own clefs, signatures
and barlines; with `:top` only the highest note of each chord, with
`:lower` the others, a single note going to both, as a unison. For a measure
5 whose women's staff holds three voices, soprano and alto as chords in
voice 1 and the tenor in voice 2, while the men rest: `5:soprano=1.1:top`,
`5:alto=1.1:lower`, `5:tenor=1.2`, `5:bass=2.1` (2026-11-27). Only the
voices of split staves can be moved. `make-videos.py` passes a set's
`[video.set.voicing]` to every step.

The sounds can be set too, as in `practice-mp3.py`, but by the preset
names of the soundfont in the mixer, MuseScore's MS Basic (`Flute`,
`"Grand Piano"`, `"Choir Aahs"`, ...; a wrong name gets suggestions):
`--instrument` for every part, `--spotlight-instrument` and
`--background-instrument` for the spotlighted voice and the others.
Another soundfont in `~/Documents/MuseScore4/SoundFonts` goes before the
preset, by its file name: `"GeneralUser-GS:Grand Piano"` (MuseScore plays
some other sound, without a warning, for a soundfont name it doesn't know,
such as the name inside the file, so the script checks it).

A video set in `video/` (the MP4s gitignored, their scores committed) is the
whole score in piano plus one video per voice, that voice on a solo
instrument and the others on piano, with the audio at 320 kbps. Each video
has two scores: the video score `video/X.mscz`, the original two staves with
the lyrics between them, reflowed with larger staves that fill the frame
(see "Videos with reflow"), and the spotlighted voice in red
(`voice-color-mscz.py`, below), and the audio score `video/audio/X.mscz`,
one staff per voice from this script, with the sounds and levels below in
its mixer. `video-audio.py` puts the audio score's sound into the video
score's video. (Until 2026-10-21 the videos showed the four staves of the
audio score itself.) The solo
instruments come from the SGM-V2.01 soundfont and the piano from Arachno's
(`SGM-V2.01.sf2` and `Arachno-SoundFont-1.0.sf2` in
`~/Documents/MuseScore4/SoundFonts`, where all the soundfonts are kept;
without them there the script refuses the names). The mixer levels, the
house sounds of `video-defaults.toml`:

| video          | spotlight | spotlight dB | piano (Arachno "Grand Piano") dB |
|----------------|-----------|-------------:|---------------------------------:|
| whole score    | –         |            – |                             +0.1 |
| `_soprano`     | Flute     |         +4.0 |                             +7.1 |
| `_alto`        | Oboe      |         +3.5 |                             +6.9 |
| `_tenor`       | Clarinet  |         +2.2 |                             +8.6 |
| `_bass`        | Cello     |         +2.7 |                             +4.4 |

How they were found (all 2026-10-20, by ear, on a four-part score): first
everything was MS Basic with the flute for every voice. Its piano is 6-7 dB
softer than its flute, so the piano voices are turned up instead: -12, -6
and -3 were too soft, and of +0 to +12, +8 and +10 were fine and +12 probably
too loud, so +8. The flute's range starts at C4, too weak for the tenor and
bass, so the tenor got the clarinet (fine at +8) and the bass the cello,
which needed the piano at +4 (bassoon had the piano on top at +8, trombone
was too loud). Then Arachno sounded best of three other soundfonts
(GeneralUser GS, Chorium). Its instruments are louder than MS Basic's by
different amounts, so the levels were re-measured (integrated loudness of
each sound alone) to keep those balances. Its clarinet is so loud that the
piano would need +13, beyond the slider (MuseScore does play it) and
clipping the audio, so both are turned down by 5 dB instead. On 2026-10-21
the cello still sounded a bit soft; of +0 to +4 dB (piano unchanged), +2
was chosen. The alto (C4-B♭4) lies in the flute's weak bottom octave, so
it got the oboe instead (chosen over English horn and viola), at the
flute's measured balance (−1.8 dB). That gave, in Arachno: flute 0 / piano
+7.5, oboe −1.8 / +7.5, clarinet −5 / +8, cello +2 / +3.7, whole score 0.
The same day SGM won a comparison with Musyng Kite (its Fazioli piano
sounded muffled), Timbres of Heaven and a Salamander piano (converted from
SFZ with Polyphone), each part matched in loudness to the Arachno mix, which
gave the levels above.

On 2026-10-22 eight pianos were compared on a four-part whole-score video,
each set to the same loudness (−29 LUFS): Arachno's "Grand Piano" was clearly
best, SGM's "Piano 1" a close second, and MS Basic, Salamander, Musyng Kite,
Timbres of Heaven, GeneralUser GS and Chorium far behind, despite their size.
So every video got Arachno's piano, 3.3 dB below SGM's levels (Arachno's
piano is that much louder, on every score tried); until then the piano was
SGM's "Piano 1" at +3.4, +10.4, +10.2, +11.9 and +7.7 dB.

`--spotlight-color red` (or blue, green, orange, `#rrggbb`) shows the
spotlighted voice in that colour as well: note heads, dots, accidentals,
stems, flags, beams, rests, slurs, ties, fermatas (since 2026-10-30)
and lyrics (with their hyphens and melisma lines). Ledger lines stay
black, like the staff lines. A beam
is only stored in the score when it has properties of its own, so every
eighth or shorter gets a coloured `<Beam>` before it; MuseScore keeps the
one where it starts a beam and drops the others, and the beams come out
as before, but red (since 2026-10-30; before, they stayed black). A
`video/` set colours the voice on two staves instead, with
`voice-color-mscz.py`. `make-videos.py` makes a set from the score's config
(see "Videos from a config"); its steps, as `--dry-run` prints them, are
these (`$TMP`: a temporary folder; with `reflow` and the house sounds of
`video-defaults.toml`):

```sh
tools/voice-explode-mscz.py --instrument 'Arachno-SoundFont-1.0:Grand Piano' --volume-db 0.1 NAME.mscz video/audio/NAME.mscz
tools/voice-explode-mscz.py --spotlight soprano --spotlight-instrument SGM-V2.01:Flute --background-instrument 'Arachno-SoundFont-1.0:Grand Piano' --background-db 7.1 --spotlight-db 4.0 NAME.mscz video/audio/NAME_soprano.mscz
tools/voice-color-mscz.py --voice soprano --color red NAME.mscz $TMP/NAME_soprano.mscz
# ... the same for alto (oboe), tenor (clarinet) and bass (cello) ...
tools/score-reflow.py --out-dir video --staff-scale 0.8 --side-margin 0.2 --top-margin 0.89 --measures-per-page 2 NAME.mscz $TMP/NAME_*.mscz
tools/score-video.py video/NAME.mscz video/NAME_*.mscz
tools/video-audio.py video/NAME.mscz video/NAME_*.mscz
```

A score for three voices has three spotlight videos; a men's single line
gets the bass's cello (`men = { like = "bass" }` in the config).

A score that already has a staff per voice (Alto, Tenor, Baritone, say)
goes through both scripts with its staves as they are; only the mixer, the
colour and the lower staves' lyrics change (until 2026-11-06 both refused
it: "no staff with more than one voice"). The voices are its part names,
`--spotlight baritone`, and their sounds go by range, in the config's
`[video.set.voices]`: a baritone (C3–A3) the cello, a tenor (G♯3–D4) the
clarinet, an alto (A3–F4) the oboe (a semitone below a real oboe's B♭3 the
soundfont plays anyway).

Short notes need the piano lower than the table says: at 0.36 s a note on
average (♩ = 120), against 0.77 s in the score the levels were set on, the
piano is struck again before it dies away and sounds louder than it
measures, so by ear it went 4 dB down for an alto, 4 to 8 for a tenor
(`piano_db` in `[video.set.voices]`). Arachno's is by far the brightest
piano in the soundfonts tried (2.3 % of its energy above 2 kHz, against
0.05-0.6 %); GeneralUser's sounded muffled. Tried and dropped on 2026-11-06:
strings, woodwind trios behind the solo voice, and the piano as the solo
instrument over woodwinds.

Long fermatas (×4 at ♩ = 60) let the piano die away (18 dB within 1.5 s)
while the solo instrument holds. More reverb doesn't help: MuseScore's
reverb at the maximum send (1.0 instead of 0.3) is only 2-3 dB louder and as
short (its reverb time in `audiosettings.json` is ignored by the command
line), and a 4 s reverb added afterwards kept only 5 dB more; organ and choir
aahs held too, the strings sounded best. A config can then have the
spotlight videos again with strings behind the voice (Arachno's "Strings
Ensemble 1", `[video.set.variants.strings]`, its level per voice), each with
its own video score (the same picture) and audio score; the strings are as
loud as the piano they replace (integrated loudness of the background
alone), and the whole-score video stays in piano.

Lyrics in MuseScore's default least room between syllables (0.25 sp, and
Edwin 10 rather than the house style's 14pt) don't get wider with smaller
staves; `--lyrics-min-distance 1.3` (in `reflow`) gives the video copies more.

The audio scores aren't reflowed: only their sound is used. A change of
level needs only the audio score's mixer (or `audiosettings.json`) and
`video-audio.py` again; a change in the picture needs `score-video.py` and
then `video-audio.py`.

A score saved by MuseScore's command line (such as the Bach chorales) has
no mixer tracks; the parts then get MuseScore's default track before the
sound or volume is set.

Only the mixer changes, not the instrument in the score, so the staves
keep their vocal ranges and no note shows up as out of range. (The MIDI
program and instrument id in the score don't change the sound; MuseScore
plays what the mixer's `audiosettings.json` says: preset bank, program and
name, and the resource id `MS Basic\0\73`.)

## One voice in colour (`voice-color-mscz.py`)

Colours one voice of a score without splitting its staves: the picture of
a spotlighted video, whose sound comes from `voice-explode-mscz.py` (see
above).

```sh
tools/voice-color-mscz.py --voice alto cheruvimskaya_kastorskij.mscz /tmp/kastorskij_alto.mscz
tools/voice-color-mscz.py --voice tenor --color blue cheruvimskaya_kastorskij.mscz /tmp/kastorskij_tenor.mscz
```

The voices have the names `voice-explode-mscz.py` gives their staves
(Soprano, Alto, Tenor, Bass for two staves of two voices; Soprano, Alto,
Men for three voices; `--names` as there). The colour (`--color`, default red; blue, green, orange or
`#rrggbb`) goes on the same things as `--spotlight-color` there, but not on
the lyrics, which belong to all voices of the staff. Where two voices sing
the same pitch at the same moment with the same kind of head, MuseScore
draws one head, in the colour of the voice it draws last, so the other
voice's head gets the colour too.

`--voicing`, as for `voice-explode-mscz.py`, colours in those measures the
notes it moves there: with `:top` the chords' highest notes with their stems,
flags and beams; with `:lower` only the heads below them (the stems are the
top notes'), but a single note wholly. In a measure where the women's staff
holds three voices, the tenor's video colours the women's voice 2, and the
bass's the men's rest.

## The verse being sung in colour (`verse-video.py`)

For a score whose whole piece is played once per verse, the verses sung
one after the other (2026-11-07), this exports the video with the verse
being sung in red: exactly that verse's lyric line, the colour moving on to
the next line when the next pass starts. It takes the place of
`score-video.py` (same `--resolution` and `--fps`); `video-audio.py` then
puts in the audio as usual.

```sh
tools/verse-video.py video/NAME.mscz video/NAME_*.mscz
```

MuseScore can't change a colour during a video, so the score is exported
once per verse, each copy with that verse in red, and the video is put
together from them: pass k from copy k. Red means two different things:

- which verse is sung: in the whole-score video, verse k's line is red. Where
  there is nothing to choose, nothing is red: a note with only the first line
  has a refrain, written once and sung every time, and stays black. A lone
  syllable on a later line is that verse's own (where verse 2 has a syllable
  more), red in its pass, so its word stays red as a whole;
- which lyrics are the spotlighted voice's (`voice-color-mscz.py` gives every
  chord of the voice a coloured stem): only its own, verse k's line and its
  refrains; no other voice's, whatever their script. A voice without lyrics
  of its own has none in red.

In a spotlighted video the verse being sung is told apart without red: the
other verses are greyed out (`--grey`, default `#a0a0a0`) under every voice,
and verse k and the refrains stay black (red under the spotlighted voice).

Settled on 2026-11-11, the greying the same day. The number of passes is the
number of verses in the score. The passes are found in the score's MIDI
export, which has the repeats and jumps played out: its length divided by the
number of verses, and every pass must play the notes of the first, or the
script stops. Each cut is put on the frame where the page turns from the end
of the piece back to its start, looked for within four frames of the computed
moment (the page may turn two frames before the audio's pass boundary), so
the cuts don't show. The picture is encoded again (H.264, CRF 14, still
image tuning); the video keeps its length to the frame. Each video takes
about a minute and a half for three verses.

## The first measures only (`mscz-keep-measures.py`)

A copy of a score with only its first N measures, e.g. a video without a last
system that other singers sing from a score of its own:

```sh
tools/mscz-keep-measures.py score.mscz /tmp/score.mscz 16
```

A clef, key or time signature at the very end of measure N belongs to the
measure after it (a change to the bass clef for m17), so it goes too. A
spanner (tie, slur, hairpin, volta) running past measure N makes the script
stop. MuseScore ends the copy with a final barline of its own.

## Sections left out (`mscz-leave-out-sections.py`)

A copy of a score without some of its sections, e.g. a video of a canon
without a katavasia that breaks off where its source does (2026-12-20):

```sh
tools/mscz-leave-out-sections.py score.mscz /tmp/score.mscz 10
tools/mscz-leave-out-sections.py score.mscz copy.mscz 2,5
```

The sections are counted from 1 as the section breaks on the top staff
divide the score, as `rebuild-score.py` counts them; the script prints what
it left out, with the section's heading (`left out section 10 of 18, m69-72
(Katavasia 8)`). Every staff loses those measures; frames stay. At least one
section must stay. The copy is refused if a spanner (slur, tie, hairpin,
volta) crosses the edge of a section left out, or if leaving it out would
change the clef, key, time signature or tempo where the next kept measure
starts (a score without section 1, when the key signature is in m1 only).
A clef, key or time signature at the very end of the measure before a
section left out at the end of the score goes too, as in
`mscz-keep-measures.py`.

## The sound of every part (`mscz-set-sound.py`)

Sets the soundfont preset and mixer volume of every part, leaving the
staves alone, for the scores `voice-explode-mscz.py` refuses because no
staff has two voices (the unison Znamenny scores). It uses that script's
code, so the preset names work and are checked the same way.

```sh
tools/mscz-set-sound.py --instrument "Arachno-SoundFont-1.0:Grand Piano" --volume-db 0.1 X.mscz [OUT.mscz]
```

The Znamenny videos are made with it, through `[video.single]` in the
folder's `defaults.toml` (see "Videos from a config").

## Practice MP3s (`practice-mp3.py`)

Five MP3s per score for the singers to practise with, in `practice/`: the
whole choir (`NAME.mp3`) and one per voice in which that voice stands out
(`NAME_soprano.mp3`, `_alto`, `_tenor`, `_bass`). All voices are Choir Aahs.

```sh
tools/practice-mp3.py cheruvimskaya_kastorskij nebo_i_zemlya_allemanov
tools/practice-mp3.py --tempo 100 --background 0.4 cheruvimskaya_kastorskij
```

The instruments can differ too, e.g. a flute for the voice that stands out
against a piano for the others. Names are LilyPond's General MIDI names
(`"choir aahs"`, `"flute"`, `"acoustic grand"`, ...); a wrong name is
refused with suggestions. `--instrument` (default `"choir aahs"`) is the
whole choir's and the default for the other two. The file names don't
change with the instruments, so give each set its own `--out-dir`:

```sh
tools/practice-mp3.py --instrument "acoustic grand" --spotlight-instrument flute \
    --background-instrument "acoustic grand" --background 1.0 \
    --out-dir practice-flute cheruvimskaya_kastorskij
```

With different instruments, `--background 1.0` keeps all voices equally
loud and lets the timbre alone pick out the voice: the flute is louder than
the piano by itself (the default 0.5 left the piano too soft).

The score is split with `voice-explode-ly.py`, so every voice is a staff
and so its own MIDI channel. LilyPond writes the MIDI (repeats played out),
FluidSynth plays it with MuseScore's soundfont
(`MuseScore_General.sf3` in `~/Documents/MuseScore4/SoundFonts`, or
`--soundfont`/`SOUNDFONT`), and
ffmpeg encodes it, normalised to a peak of -1 dB. The other voices get MIDI
expression 0.5, about 12 dB softer (`--background 0.4` is about 16 dB). A
score without a tempo marking plays at MuseScore's default ♩ = 120. The
title tag is the score's title, subtitle and subsubtitle, plus the voice. Needs
`lilypond`, `fluidsynth` and `ffmpeg`; the MP3s are ignored by git.

## Transcribing a PDF (`transcribe-pdf/`)

Makes unison chant scores, such as Znamenny chant, from engraved PDFs (azbyka.ru's
among them): it reads the notes, slurs and syllables from the PDF's vector
drawing and text, and writes `znamenny/NAME.mscz` in the house style. Each
score is a note text in `transcription/pdf/` of the score repository:
`NAME.json` with the PDF (in `references/`) and the editorial choices (title,
capitals, text fixes), all listed in `transcribe.py`'s docstring.

```sh
tools/transcribe-pdf/transcribe.py --show svete_tihij_glas_2_znamennyj   # print the reading only
tools/transcribe-pdf/transcribe.py svete_tihij_glas_2_znamennyj          # replaces znamenny/NAME.mscz
tools/rebuild-score.py znamenny/svete_tihij_glas_2_znamennyj
```

The steps: the PDF is read (`pdf_notes.py`), the lyrics are converted to
civil script with the house style's melisma lines and word splits
(`notes_musicxml.py`), MuseScore imports the MusicXML with
`score_style.mss` (the lyric font and spacing of the Znamenny scores), the
title frame gets the tone as the title's second line, and
`mscz-add-hidden-timesig.py` adds the hidden time signatures. One measure
per printed system. `--musicxml DIR` writes only the MusicXML.

Three engravings are read: azbyka.ru's numbered series (notes drawn as
shapes, measured in staff spaces), Finale PDFs (noteheads as glyphs of a
music font such as Inkpen2), and LilyPond PDFs (glyphs with their names).
The LilyPond pieces with an ison («Елицы», «Кресту Твоему», the
Trisagion) are entered by hand from that reading, as `transcription/pdf/NAME.py`
(`ison_score.py` describes the format), with `"hand": true` in the JSON.
So is «Херувимская песнь» (`cheruvimskaya_znamennyj`), read by eye from
video frames: its `NAME.py` builds the notes from a compact list per
system, and its JSON has `"source"` instead of `"pdf"`. A hand-entered
melody without an ison (`NO_ISON = True`) can be any one-voice score, read
by eye from a scan: its notes are built from a note text with the words per
measure, and it goes elsewhere by the JSON's `out` (default
`znamenny/NAME.mscz`). A note's options include `{"fermata": True}`.
Since 2026-10-28 it also reads natural signs, fermatas, double bars at the
end of a line and key changes between lines, and a line of text above
the staff that ends in «/» (the first half of a psalm verse, as in
«Господи, воззвах») becomes a staff text; the JSON's `labels` put verse
numbers before it. Later that day: Sibelius PDFs (Opus fonts; azbyka.ru's
Matins files), the gradual's larger shapes, flagged eighths, repeat
signs, slurs across a line break, red initials, red headings above a
line («Лик 1:») and red refrain cues at its end, and black text that is
a cue (`as_cue`); `fix_all` replaces a text at every occurrence and
`keep_lower` keeps one occurrence of a word in caps in lower case.
Church Slavonic text in the UCS fonts comes out as Latin letters and
digits; `notes_musicxml.py` maps them to civil script, so a new score's
text needs checking (`--show`) and usually some `fix` entries.

The reading is only as good as the source's spacing: a syllable goes to
the nearest note, and one on an inner note of a slur whose first note has
none moves to that first note (the log says so). Compare every new score
with the source by eye; `check-pdf-notes.py` can't check it. Needs
`mutool` and MuseScore.

### Four-part scores (`transcribe-pdf/satb_pdf.py`)

For a Sibelius or Finale PDF (Opus or Maestro fonts) of a four-part setting
on two staves (S A on a treble staff, T B on a bass staff, the lyrics between
them), such as Allemanov's «Небо и земля» (`nebo_i_zemlya_allemanov`,
Finale: dotted notes, rests, fermatas, «¢» by `"meter": [2, 2, "cut"]`, the
hidden tempo by `"tempo": ["half", 58]`). It writes a score laid out as the
two-staff scores of the house style: parts Women and Men, two voices a staff,
the lyrics on the soprano, the source's slurs, ties, accidentals, stress
marks, headings («Песнь 1-я:») and «rit.», one measure per bar of the source
and its line breaks; every melisma with an extender line, a word ending after a
held syllable (since 2026-12-30). The settings are in `transcription/pdf/NAME.json` (the
docstring lists them; `style_from` names the score whose style is used, such
as `cheruvimskaya_kastorskij.mscz`).

```sh
tools/transcribe-pdf/satb_pdf.py --show nebo_i_zemlya_allemanov   # print the reading only
tools/transcribe-pdf/satb_pdf.py nebo_i_zemlya_allemanov          # writes the JSON's "out"
tools/rebuild-score.py nebo_i_zemlya_allemanov
```

A note's voice is its stem's direction (a head with both stems is in both
voices); a stemless whole note is shared when the other voice has nothing
there. The log names every measure whose four voices aren't equally long,
and that check, with a comparison by eye, is the test. Allemanov's was
checked note by note (onset, pitch, duration in all 95 measures) against a
separate reading of the same PDF; a slip of its typesetter (m37: the bass's
C3 on a stem from the tenor's C4) is corrected by the JSON's `fix`. `pages`
and `systems` in the JSON read only part of a PDF. Until 2026-12-21 this
reader missed dots and took spaced hyphens for syllables in some PDFs, whose
notes were then entered as a `satb_scan.py` module; it reads both since.

`satb_draft.py` makes that `satb_scan.py` module's first draft (`MEASURES` and
`LYRICS`, printed) from this reader, with what it misses added: the dots, a
thick bar line drawn a little above the staff, MuseScore 2 PDFs (the MScore
font, staves drawn as one five-line path, bar lines drawn staff by staff,
lyric hyphens drawn as lines) and a two-note chord on one stem split between
the voices of its staff. The lyrics come from a text font (its name, or
`NAME@SIZE` where the headings share it), the hyphens joined to the syllables.

```sh
tools/transcribe-pdf/satb_draft.py references/FOLDER/setting.pdf -2 TimesNewRomanPSMT   # Finale
tools/transcribe-pdf/satb_draft.py references/FOLDER/setting.pdf -2 'FreeSerif@12.8'    # MuseScore 2
```

The draft then goes into `transcription/scan/NAME.py` and is compared
with the PDF system by system. What it doesn't read: headings in the lyric
font, slurs over beamed eighths sung to one syllable, fermatas, and a
one-letter preposition sung with the next syllable («с_Не-бес»). In a
MuseScore 2 PDF a syllable pair set close together has no hyphen, so its
words are joined by hand.

## Transcribing a scan of square notation (`transcribe-scan/`)

For the old Synodal-style chant books that are only scans (no text layer), such
as the Moscow «Круг» in `references/moscow_krug/`. `sqomr.py` reads the square
notation from the page images (staves fitted line by line, since the scans are
slightly skewed; heads, stems, whole and final notes, end signs). It was tuned on
the tone 8 irmoi; another book or edition may need adjusting.

```sh
tools/transcribe-scan/read-pages.py references/moscow_krug/krug_ch1_vsenoshchnoe_1911.pdf 133 140 /tmp/irm8
tools/transcribe-scan/make-score.py irmosy_voskresnye_glas_8      # -> obikhod/irmosy_voskresnye_glas_8.mscz
tools/rebuild-score.py obikhod/irmosy_voskresnye_glas_8
```

`read-pages.py` writes the reading and, per page, an image of every staff with
the reading above it: compare that with the scan by eye. A score is a module in
`transcription/scan/` of the score repository: the PDF and pages, the first and
last staff, the corrections to the reading (notes to drop, an eighth), and the
text, typed by eye, one token per group of closely set notes (a trailing `-`
continues the word, `_` joins a one-letter preposition to its syllable).
`make-score.py` stops if a line's tokens and note groups don't match. The score
is written a fourth up, in F major, in the house style, with bold «Песнь N»
texts and a final bar where the book has an end sign. Needs numpy, scipy,
Pillow, mutool and MuseScore.

A score may take several passages, in its own order (`RANGES`, as in
`moleben_kanon_bogoroditse.py`, from the «Спутник псаломщика»), and correct a
note's value (`DUR`). The reader was adapted to the «Спутник» (staff lines with
gaps, bar lines inside the staves, denser spacing); after any change to
`sqomr.py`, check that the tone 8 irmoi still come out the same:

```sh
tools/transcribe-scan/make-score.py --musicxml /tmp/new.musicxml irmosy_voskresnye_glas_8
# and compare it with the MusicXML from the version before the change
```

### Four-part scans (`transcribe-scan/satb_scan.py`)

For a scanned four-part setting in modern notation (S A on a treble staff,
T B on a bass staff, the lyrics between them; quarters, halves and wholes),
and also for vector PDFs rendered to images, or photos.
`--read` straightens the pages and prints a first reading, one line per
measure, in the note text of a score module; `--overlay DIR` also draws it
over every system (S red, A orange, T blue, B green, a pitch name by each
head). The voices come from the stem directions. Slurs, accidentals other
than the key, fermatas, rests and the text are not read: they go into the
module by hand, and every system is compared with the scan by eye. The
note text has rests, eighths, dotted notes and breves (the docstring). A negative
`KEY` is a key with sharps, and `CARRY_ACCIDENTALS = True` lets an accidental
hold to the bar line, as in print (off by default, for the modules entered
before it). `METER = (4, 4)` gives a metered source's visible time
signature instead of the hidden ones of free meter, the first measure an upbeat
if it is shorter. A slurred syllable gets an extender line, also inside a word,
which then ends there («sme ___ king», see `mscz-melisma-lines.py`);
`MELISMA_LINES = False` keeps the hyphens there, as before 2026-12-30.

```sh
tools/transcribe-scan/satb_scan.py --read references/FOLDER/scan.pdf --key 2 --overlay /tmp/ov
tools/transcribe-scan/satb_scan.py --show NAME   # check the module only
tools/transcribe-scan/satb_scan.py NAME          # writes the module's OUT
tools/rebuild-score.py FOLDER/NAME
```

The module (`transcription/scan/NAME.py`; its format is in the
docstring) holds the corrected note text and the lyrics. The build stops if
the soprano's notes and the syllables don't match, and names every measure
whose four voices aren't equally long. The score is written as
`satb_pdf.py`'s, by the same code (`satb_pdf.write_score`). Needs
pdftoppm, ImageMagick, numpy, scipy, Pillow and MuseScore.

### Finale .mus files (`finale-mus.py`)

Reads a Finale `.mus` file (Finale 2010 and earlier, «ENIGMA BINARY FILE»;
MuseScore can't open them) into the note text of a `satb_scan.py` module:
`MEASURES` and `LYRICS`, ready to paste, one line per measure. It is not
encrypted: zlib blocks of records, worked out from one file whose PDF page
it matches note for note, slurs included. The docstring has the format as far
as it is known and what isn't read (headings, ties, accidentals outside the
key, layout): those go into the module by hand. `--dump` lists the records by
block and tag.

```sh
tools/finale-mus.py references/FOLDER/setting.mus
python3 tools/transcribe-scan/satb_scan.py NAME
tools/rebuild-score.py FOLDER/NAME
```

## Square notation (`kievan-ly.py`)

Writes the square-notation counterpart of a unison score (Kievan
notation, as in the Synodal chant books) with LilyPond's Kievan contexts,
from the score's MusicXML:

```sh
tools/kievan-ly.py znamenny/*.musicxml     # znamenny/square/X.ly and X.pdf
```

A score in F major is moved down a fourth (do on the middle line's C, as
in the books), one without key signature stays as it is; notes outside the
square-note scale (G3–D5, B natural below C4 and B♭ above) are warned
about. Only the melody and its lyrics: the ison, slurs and articulations
are left out. A syllable's notes are grouped close together, the groups
separated by space; each measure ends with a bar line and the piece with
the end-of-piece sign; the last note is the final note. Run it again after
`rebuild-score.py`, which doesn't.

## Choir prints with larger lyrics (`koor-variant.py`)

Makes `NAME_koor.ly` and `NAME_koor.pdf` next to `NAME.ly`, with the lyrics
larger than the house style's 14pt (`church_style_koor.ily`, which includes
`church_style.ily`); `NAME.ly` and `NAME.pdf` stay as they are. Run it after
`rebuild-score.py`, since it starts from the current `NAME.ly`. `--out-dir DIR`
puts both files in `DIR` instead.

```sh
tools/koor-variant.py --size 18 cheruvimskaya_kastorskij
tools/koor-variant.py --size 16 FOLDER/NAME_t{1,2,3,4,5,6,7,8}
qpdf --empty --pages FOLDER/NAME_t?_koor.pdf -- FOLDER/NAME_all_koor.pdf
```

Without `--free-breaks` the line breaks stay those of `NAME.ly`, which come
from the `.mscz`, and the choir print gets as many pages as `NAME.pdf`:
LilyPond tightens the vertical spacing rather than add a page. That is
enough for a four-part score at 18pt, and for eight short free-meter scores
at 16pt (barline breaks only), thanks to the page margins of LilyPond 2.24
that `church_style_koor.ily` sets: 10mm at the sides and 5/6mm at the top and
bottom, where 2.26 has 15mm and 10mm. With the 2.26 margins LilyPond adds one
or two systems of its own and the page overflows.

A choir print can also have a layout of its own, for example that of the
sheets a choir already sings from, without touching the score: a
`layouts.txt` in the output directory lists, per score, measures to split
and the line breaks, as `mscz-split-measures.py` takes them:

```
psalm_t1  4:8 8:4      | 2,4a,6,8a,9
```

A line can name its source score after the name, to try a layout under a
name of its own: `psalm_t4_as_t1  FOLDER/psalm_t4  4:8 8:4 | 2,4a,6,8a,9`,
built with `tools/koor-variant.py --out-dir DIR psalm_t4_as_t1`.

`koor-variant.py` then splits a temporary copy of `NAME.mscz` that way,
builds it with `rebuild-score.py`, and makes the choir print from that.

When the 16pt lyrics don't fit the 14pt breaks, a system that is too wide gets
split at a barline, and a last system can go to a second page. `--free-breaks`
lets LilyPond break within measures too, but only before a new word, in two
passes:

1. The `\break`s are removed, and `\noBreak` goes before every soprano note
   that doesn't start a word (a hyphen before it, a melisma note, or a word
   split at a melisma as listed in `split-words.txt`, so "wie ___ rook" stays
   together). LilyPond lays it out with the number of systems of `NAME.ly`
   on one page and reports where it broke the lines.
2. Those breaks are written into `NAME_koor.ly` as explicit `\break`s, so
   they can be moved by hand. After a break inside a measure LilyPond doesn't
   repeat an accidental printed earlier in that measure, so the first such
   note after the break gets a forced accidental (`cis!4`); `check-pdf-notes.py`
   catches missing ones (a C♯ read as C). Printing every accidental instead
   (`\accidentalStyle forget`) repeated them on successive notes too.

LilyPond warns "too few pages" for the fullest scores and tightens the
vertical spacing to keep one page, which is harmless.
