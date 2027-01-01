# The pipeline: from MuseScore to LilyPond

Liturgical choir scores are written in MuseScore 4. The `.mscz` files are the
source; everything else in a score repository is generated from them:
MusicXML, LilyPond `.ly` and PDF. The scripts are described one by one in
[README.md](README.md).

## A score repository

A repository of scores has these tools as its `tools/` folder (a git
submodule), and in its root:

- `church_style.ily` and `church_style_koor.ily`: links to the house style in
  `tools/` (`ln -s tools/church_style.ily tools/church_style_koor.ily .`),
  where every `.ly` finds it (`\include "church_style.ily"`, `lilypond -I`
  the root);
- `transcription/pdf/` and `transcription/scan/`: the note texts of scores
  transcribed from PDFs and scans;
- `rebuild.toml` (optional): scores joined into one PDF;
- `split-words.txt` (optional): words split for a melisma;
- `references/` (not in git): the downloaded sources;
- `.gitattributes` with `*.mscz filter=lfs diff=lfs merge=lfs -text`: the
  `.mscz` files in Git LFS. `.mp3`/`.mp4` renderings are ignored by git.

## Files per score

For a score `X`:

| File | What it is |
|---|---|
| `X.mscz` | The score. Edit only this one. |
| `X.musicxml` | Its MusicXML export. |
| `X.ly` | `musicxml2ly` output plus a few hand edits. |
| `X.pdf` | The engraved score. |
| `X.toml` | Settings for the PDF, the videos and the analysis (optional), see README.md. |
| `X_analysis.pdf` | The PDF with the harmony under every chord (optional), see README.md. |
| `X.mp4` | Video (not in git), see "Videos". |

`X_koor.ly`/`.pdf` are a choir print with larger lyrics (`tools/koor-variant.py`).

`X_serif.ly`/`.pdf` are the same score with the lyrics in a serif font, Times
New Roman. The `.ly` is a small wrapper that overrides the lyric font and then
includes `X.ly`, so it never needs editing: after rebuilding `X`, just
recompile it with `lilypond -I "$PWD" -o X_serif X_serif.ly`.

## Hidden time signatures

Many of these scores are in free meter: measures of custom length
(chant-style psalm tones), no visible time signature. Without any time
signature, their MusicXML export has no `<time>`, so `musicxml2ly` writes
no `\time` and LilyPond rebars everything as 4/4. So each of them has a
hidden time signature wherever the measure length changes. The export
then carries `<time print-object="no">`, which becomes
`\time 14/4 \omit Staff.TimeSignature` in the `.ly`, and the barlines
match MuseScore.

The hidden time signatures also show no courtesy signature at a line
break, so MuseScore looks exactly as without them. For a new free-meter
score, add them once:

```sh
tools/mscz-add-hidden-timesig.py X.mscz      # in place
```

After that, keep them right when you change a measure's length: give the
measure a time signature of its new length (and hide it, without courtesy
signature), or the measures after it get the wrong one. `rebuild-score.py`
refuses a score without any time signatures.

## Rebuilding a score

After saving `X.mscz` in MuseScore:

```sh
tools/rebuild-score.py X            # e.g. tools/rebuild-score.py znamenny/svete_tihij_znamennyj
tools/rebuild-score.py X Y Z        # several at once
```

This runs all the steps below. The generic hand edits (and the line-break spacer below)
are carried over from the current `.ly`; a score without a `.ly` yet gets
its title and subsubtitle from its title frame. If a `.ly` has hand edits
the script can't carry over (voltas with text), it stops before
replacing the `.ly`, so you can run the steps by hand. It also runs the
note check, and joins again the PDFs of `rebuild.toml` that the score is in.

It also adds what `musicxml2ly` leaves out:

- **Line breaks:** system and page breaks set in MuseScore become
  `\break`/`\pageBreak` at the same measures. They're read from the
  `.mscz` itself, because MuseScore exports them to MusicXML only with a
  matching preference.
- **Section breaks:** as in MuseScore, each section after the first starts
  on a new line, after a larger gap, with its first system indented and
  the measure numbers starting again at 1. LilyPond indents only the first
  system of a score, so the score is repeated once per section, each copy
  typesetting only its own measures, as for text frames.
- **Verse numbers:** "1.", "2.", ... when a voice has more than one verse
  (`musicxml2ly` 2.26 no longer writes them). Not when its lyric lines are in
  different scripts: Slavonic (Cyrillic) and its translation are one text in
  two languages, not two verses; so are a transliteration and the Greek
  under it.
- **Room between systems:** when the bottom staff of a score with several
  staves has lyrics, a `\paper` block with
  `system-system-spacing.padding = #4`, since LilyPond's default of one
  staff space leaves those lyrics almost touching the next system. It isn't
  in `church_style.ily`, where it gave many PDFs a page more.
- **Repeat counts:** see below.

The count of a repeat played three or more times ("3×" above the end repeat,
at the lyrics' size), using `\textEndMark`. Repeats with volta brackets don't
need it, and a count of 2 isn't printed (also as in MuseScore). Nor is a count
that equals the number of verses: in a strophic song repeated once per verse,
so each verse gets the refrain, the verse numbers already say it, and the
count is hidden in MuseScore too.

The steps it runs, for doing it by hand (from the repository root):

```sh
# 1. MusicXML
"/Applications/MuseScore 4.app/Contents/MacOS/mscore" -o X.musicxml X.mscz

# 2. LilyPond source
musicxml2ly -o X.ly X.musicxml
rm -f X.ly~      # backup left behind by musicxml2ly's convert-ly step

# 3. hand edits (below), and the repeat count if there is one

# 4. PDF
lilypond -I "$PWD" X.ly

# 5. check the notes in the PDF against the score
tools/check-pdf-notes.py X.mscz X.pdf
```

`mscore -o` sometimes exits with status 134 after writing a complete file,
so check that the MusicXML ends with `</score-partwise>` rather than
trusting the exit status (see "MuseScore command line" below).

### Hand edits to the `.ly`

Step 2 overwrites the `.ly`, so reapply these afterwards. Each `.ly` lists
its hand edits in a comment near the top, and `git diff` shows anything
you missed.

In every generated `.ly`:

- `\include "church_style.ily"` right after `\version`;
- the comment `% hand edits after conversion: …` after musicxml2ly's
  "automatically converted" line;
- in `\header`, replace musicxml2ly's `title` ("Untitled score"),
  `composer` and `subtitle` (the score's movement title, metadata left
  over in a score once imported from MusicXML) with the title from the
  score's title frame, plus `subsubtitle` from the title text's second line
  if there is one (e.g. `subsubtitle = "toon 3"`);
- `subtitle` from the title frame's Subtitle text (MuseScore's
  Subtitle style, which MuseScore centers below the title), if there is
  one. MuseScore doesn't export it to MusicXML; `rebuild-score.py` reads it
  from the `.mscz` on every rebuild;
- `composer` from the title frame's Composer text, the same way.
  musicxml2ly's own `composer` (MuseScore's "Composer / arranger" metadata)
  is dropped.

A few files have more, each marked with a `% hand edit:` comment. (A line
break inside a long measure is not one of them: it is `line_breaks_inside`
in the score's `.toml`, see README.md.)

A score whose voltas need text ("All times but the last", "Last time"),
which `musicxml2ly` leaves out, keeps them as hand edits: a new system for
the voltas, their labels as markup, the final barline (musicxml2ly drops it
inside `\alternative`). MuseScore exports voltas only on staves that have
them, and `musicxml2ly` needs them in every part, so such a score also has
hidden copies of its voltas on the other staves. The copies aren't linked to
the originals, so mirror any volta change there.

### House style

`church_style.ily` holds the shared look: Helvetica throughout, 14 pt
lyrics, no staff names, verse numbers only when a score has more than one
verse, no first-system indent, no footer, and the title on the left with
the subsubtitle on the right (or the title centered when there is no
subsubtitle). A score whose `X.toml` has `title_centered = true` under
`[score]` keeps its title centered, with the subsubtitle flush
right on the same line. With `lyrics_size = 18` under `[score]`
its lyrics are 18 pt instead of 14, still in Helvetica, and
with `title_size = 22` its title is 22 pt instead of about 17.5. With
`breves_like_halves = true` each breve, and the note right before it, is
spaced like a half note: otherwise LilyPond leaves a breve's full length of
room after it, so the breve sits close to the note before it and a
recitation text under it drifts away from the next words. With
`page_count = 2` LilyPond fits the score on two pages, squeezing the space
between systems if it must. With `brace = true` the staves are joined by a
curly brace instead of the square bracket; it frees no room, as LilyPond
leaves the bracket's tips out of the spacing, but the systems look less
crowded. A subtitle goes centered below the title, in bold at 12 pt
(the title is about 17.5 pt), and a composer flush right below them. It uses LilyPond 2.26 syntax.
A score whose `X.toml` has `score_fonts = true` under `[score]` keeps
its own fonts and sizes from MuseScore for the title, subtitle, composer and
lyrics instead. The minimum gap between lyric
words is 1.6 (with 2.26 it was 1.4 for a while, when 1.6 didn't fit two
measures a line in some free-meter scores).

### Checking the result

`tools/check-pdf-notes.py` reads the notes back from the PDF itself and
compares them with the `.mscz`: pitch and spelling, durations, measures
and slurs. It also rejects stems that point against their voice. It covers the two-staff SATB layout with whole notes down
to sixteenths (flags and beams) and chords within a voice, and a staff
silent for a whole measure (a measure rest); anything else (other rests,
ties, tuplets) is reported as unsupported rather than passed. See
README.md.

## Videos

The videos (not in git) are made with MuseScore's video export, by
`tools/make-videos.py` from a score's config, `X.toml` next to `X.mscz`
(and the folder's `defaults.toml`); the keys are described in README.md
under "Videos from a config". It runs the scripts in `tools/` that make
them, printing each step (`--dry-run` only prints them):

```sh
tools/make-videos.py NAME                                 # both kinds, as its config says
tools/make-videos.py --only single znamenny/eliczy_znamennyj
tools/make-videos.py --only set --voice alto NAME
```

There are two kinds. A single video, `X.mp4` next to the score: the whole
score on a reflowed copy (as "Reflow to fit video resolution" would make
it), with its own sound at 320 kbps. And the set in `video/`: the whole
score in piano and a spotlighted video per voice, which shows the two staves
with one voice in red and sounds from a copy of the score with a staff per
voice, that voice on a solo instrument and the others on piano (see
README.md, "One staff per voice in MuseScore").

Each config says why it is as it is, in a comment. The defaults (1080p,
24 fps) match the export dialog's defaults (`resolution = "720p"` and
`fps = 30` in a config's `[video]` for others). `video-audio.py` replaces
MuseScore's audio (AAC at about 125 kbps) by the same audio at 320 kbps
(see README.md).

## MuseScore command line

Findings about `mscore` (MuseScore Studio 4.7.5, at
`/Applications/MuseScore 4.app/Contents/MacOS/mscore`):

- **Exit status:** `mscore -o` sometimes exits with status 134 after
  writing a complete file. Check the output file, not the exit status.
- **Video export:** `mscore --score-video -o out.mp4 score.mscz` makes the
  same video as File > Export > Video, with options `--resolution`
  (2160p … 360p, default 1080p), `--fps` (60, 30, 24; default 24), `--ls`
  and `--ts` (pause before and after playback, default 3 s) and
  `--no-audio`. Its audio is AAC, 44.1 kHz stereo, at about 125 kbps, and
  no option changes that (`tools/video-audio.py` replaces it afterwards).
  The audio starts 3.0418 s into the video (at the defaults), after the
  title card, at the start of a WAV export of the same score.
- **No reflow from the command line:** the command line always uses "Use
  page layout", which shows whole A4 pages scaled into the frame. "Reflow
  to fit video resolution" is set only in the export dialog. It isn't saved
  in MuseScore's preferences, and no command-line option sets it. (In the
  source, `src/importexport/videoexport`: the view mode defaults to
  `PageFull`, and only the dialog calls `setViewMode(Flexible)`.)
- **What reflow does** (`VideoWriter::prepareScore`, view mode
  `Flexible`): it hides the title frame and the instrument names. It sets
  the page to the video size at 300 dpi (6.4 × 3.6 in for 1080p), with no
  top or bottom margins, one-sided, without header or footer, system
  distance 10 sp and staff borders 7/5 sp. Scores with more than three
  staves are also scaled to fit a whole page's height.
- **The title card:** the video opens with a card showing the score's
  title, taken from the title frame (`notationTitle()`). If there is no
  title frame, it falls back to the `workTitle` metadata (File > Project
  properties), which in many scores is still MuseScore's default
  "Untitled score". The card shows only the title's first line, so a
  title like "Psalm" + line break + "toon 1" loses the tone, in the
  dialog's export too.
- **View settings are ignored:** the command line ignores
  `showVerticalFrames` in the `.mscz`'s `viewsettings.json`, so it can't
  hide the title frame the way reflow does.
- **How `tools/score-reflow.py` gets reflow anyway:** it makes reflow's
  changes in a copy of the score (kept, for `tools/score-video.py` to
  export or for MuseScore's dialog with reflow off): the style in `score_style.mss`
  inside the `.mscz`, and removing the title frame, with the frame's title
  text copied into `workTitle` for the title card, its lines joined
  with " – " ("Psalm – toon 1"; since 2026-10-20). `score-video.py` then
  exports that copy with page layout. Because the page now has the video's
  aspect ratio, page layout fills the frame exactly as reflow does. Checked
  against a video exported from the dialog: every frame of the video is
  identical. Reflow also hides instrument names ("Women", "W."), so the copy
  gets empty names. Not copied: for more than three staves reflow renders at
  a lower dpi, so that the original page's height fits the video
  (`VideoWriter::prepareScore`: video height × 1200 / (page height in
  1/1200 in − margins + 200), about 91 dpi for A4 at 1080p). That makes a
  short four-staff score one unreadable line; the script keeps 300 dpi, and
  `--staff-scale` shrinks the staves where a system is taller than the
  frame, or enlarges them where it fills only part of it (with
  `--top-margin` and `--side-margin`, see README.md).
- **Repeat counts:** a repeated passage is marked with start/end repeat
  barlines, and the end repeat's "play count" says how often it is played
  (Properties panel on the barline). The count printed above it is a
  separate `PlayCountText` element (style "Play count text" under
  Repeats). MuseScore's presets write "3x" with a letter x; the custom text
  "3×" matches the PDF. MuseScore adds the element only when you change the
  play count in the interface, and it isn't exported to MusicXML. So a
  repeat made by editing the `.mscz` file needs that element added too, and
  the LilyPond side gets the count from `rebuild-score.py`.
- **The whole piece several times, with a repeat inside:** MuseScore has
  no nested repeats, so a play count can't do it. A score of three verses
  whose m5–8 are repeated (so m5–8 sound six times) can have two invisible
  D.C. jumps in its last measure, both with "Play repeats" on: each jump is
  taken once, so the piece is played three times. Checked by MIDI export
  (2026-11-07): 36 measures, the 12 of one pass three times over. The copies
  made by `voice-explode-mscz.py`, `voice-color-mscz.py` and
  `score-reflow.py` keep the jumps, so the videos play it three times too.
  The MusicXML gets `<sound dacapo="yes"/>`, which `musicxml2ly` ignores,
  so the PDF shows nothing.

## Lyrics in MuseScore

The conversion depends on how lyrics are entered:

- A syllable sung on several notes gets a melisma line (the underscore in
  MuseScore's lyric entry), reaching the last note. MuseScore only draws
  that line on a word's last syllable, so a word-internal melisma is
  entered as separate words: "sme ___ king" rather than "sme-king" (and
  listed in `split-words.txt`, see README.md).
- Syllables that soprano and alto sing together go on the soprano
  (voice 1). Syllables entered on voice 2 end up on a separate, lower
  lyric line in LilyPond.
- Stressed syllables can be marked by underlining them (select the
  syllable's text while editing it, and underline it). `musicxml2ly` turns
  that into `\markup \underline`, and `rebuild-score.py` makes it
  `\markup \stressed`, which `church_style.ily` draws as a thick red line
  a little below the text, so it clears a "g" and doesn't look like a
  melisma line. MuseScore itself shows a plain black underline. Useful for
  the stress of a transliteration.
- Polytonic Greek: MuseScore's lyric font Edwin has the Greek alphabet but
  not the polytonic letters (Ἀ, ἡ, ῶ, ὸ, ...), which MuseScore then takes
  from another font, mid-word. So set such lyrics in Arial, or a Greek
  second lyric line in Times New Roman through the style for even lyric
  lines (a transliteration above it can stay in Edwin); a Greek subtitle
  likewise. The PDF is unaffected: Helvetica has them.

## Requirements

- MuseScore Studio 4 (`mscore` inside the app bundle), plus FFmpeg for its
  video export
- `ffmpeg` and numpy for `video-audio.py`: up to 320 kbps it uses
  ffmpeg's AudioToolbox encoder `aac_at`, which only exists on macOS
  (MacPorts' ffmpeg has it)
- LilyPond 2.26 with `musicxml2ly` (in October 2026 MacPorts only had 2.24
  and the 2.25 development version, so the official build, with its commands
  linked into `~/.local/bin`)
- `mutool` (MuPDF), used by `check-pdf-notes.py` and the PDF readers
- `qpdf`, for the joined PDFs
- for the transcription tools: numpy, scipy, Pillow, `pdftoppm` and
  ImageMagick (see README.md)
