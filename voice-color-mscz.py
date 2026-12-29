#!/usr/bin/env python3
"""Colour one voice of a MuseScore score, leaving its staves as they are: the
picture of a spotlighted video, two staves with the lyrics between them,
whose sound comes from voice-explode-mscz.py's score with a staff per voice
(video-audio.py puts the two together).

usage: tools/voice-color-mscz.py --voice VOICE [--color red] [--names A,B,...]
                                 [--lyrics-under-voice] [--voicing SPEC ...] IN.mscz OUT.mscz

The voices have the names voice-explode-mscz.py gives their staves: two
voices are Soprano and Alto on a treble staff, Tenor and Bass on a bass
staff, a part name such as "Alto, Tenor" splits into one name per voice, and
--names sets them all, top to bottom. A staff with a single voice keeps its
part (mixer) name, e.g. Men in a score for soprano, alto and men, or
Tenor in one with a staff per voice (Alto, Tenor, Baritone, say).

The voice's notes (heads, dots, accidentals, stems, flags, beams), rests,
slurs, ties and fermatas get the colour (red, blue, green, orange or #rrggbb), as with
voice-explode-mscz.py --spotlight-color. Where another voice has the same
pitch at the same moment with the same head (a unison), MuseScore draws one
head for both, in the colour of the voice drawn last, so that voice's head
is coloured too. The lyrics stay black: they are sung by all voices of the
staff. Ledger lines can't be coloured.

--lyrics-under-voice, for a score with a staff per voice, puts the lyrics under
the voice's staff only: the voice's notes get copies of the lyrics of the first
staff that has any at that moment, fitted to its notes as in
voice-explode-mscz.py (melisma lines, and split-words.txt), and the other
staves lose theirs. So a score with its lyrics under the alto can show
them under the tenor.

--voicing M:VOICE=S.V[:top|:lower] (repeated) colours, in measure M, the notes of
staff S, voice V instead of the voice's own, as voice-explode-mscz.py --voicing
plays them: a measure may have soprano and alto as chords in voice 1 of the
women's staff (5:soprano=1.1:top, 5:alto=1.1:lower) and the tenor in its voice 2
(5:tenor=1.2), while the men's rest is the bass's (5:bass=2.1). With :top the
chords' highest notes are coloured, with their stems, flags and beams; with
:lower only the heads below them, the stems being the top note's, but a single
note (both voices on it) wholly.
"""
import argparse, sys
from fractions import Fraction
from colors import paint, paint_notes, rgb, set_color, unpaint_notes
from lyrics import copy_lyrics, lyrics_by_moment
from mscz import DURATIONS, Mscz
from voices import chord_notes, parse_voicing, timeline, voice_count, voice_staves, voicing_source


def head(chord):
    """What a chord's note heads look like: two voices' notes of the same pitch with
    the same look share one head."""
    kind = chord.findtext("durationType")
    return ("black" if DURATIONS.get(kind, 1) <= Fraction(1, 4) else kind,
            chord.findtext("dots") or "0")


def paint_unisons(measure, j, color, part=None):
    """Colour the other voices' note heads that MuseScore draws as one with voice j's
    (its part's notes, see chord_notes): whichever voice is drawn last decides the
    shared head's colour."""
    vs = measure.findall("voice")
    mine = {}
    for t, el in timeline(vs[j])[0]:
        if el.tag == "Chord":
            mine[t] = (head(el), {n.findtext("pitch") for n in chord_notes(el, part)})
    for k, v in enumerate(vs):
        for t, el in timeline(v)[0] if k != j else []:
            if el.tag != "Chord" or t not in mine or head(el) != mine[t][0]:
                continue
            for note in el.findall("Note"):
                if note.findtext("pitch") in mine[t][1]:
                    for part in [note] + note.findall("Accidental") + note.findall("NoteDot"):
                        set_color(part, color)


def paint_part(voice, part, color):
    """Colour a voice's notes and rests, or only its chords' top or lower notes (part,
    see voices.chord_notes); the top notes keep the stems, flags and beams."""
    if part != "lower":
        paint(voice, color, lyrics=False)
        if part == "top":
            unpaint_notes(n for chord in voice.iter("Chord")
                          for n in chord.findall("Note") if n not in chord_notes(chord, "top"))
        return
    for el in voice:
        if el.tag == "Chord" and len(el.findall("Note")) > 1:
            paint_notes(el, chord_notes(el, "lower"), color)
        elif el.tag in ("Chord", "Rest"):
            paint(el, color, lyrics=False)


def lyrics_under_voice(score, staff):
    """Only this single-voice staff has lyrics, those of the score at its notes."""
    if voice_count(staff) > 1:
        sys.exit("--lyrics-under-voice: the voice's staff has other voices too")
    staves = score.findall("Staff")
    copy_lyrics(staff, lyrics_by_moment(staves))
    for other in staves:
        if other is not staff:
            for chord in other.iter("Chord"):
                for ly in chord.findall("Lyrics"):
                    chord.remove(ly)


def main():
    ap = argparse.ArgumentParser(description="Colour one voice of a score.")
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--voice", required=True, help="the voice to colour, e.g. alto")
    ap.add_argument("--color", default="red",
                    help="red (default), blue, green, orange or #rrggbb")
    ap.add_argument("--names", help="comma-separated names for the voices, top to bottom")
    ap.add_argument("--lyrics-under-voice", action="store_true",
                    help="the lyrics under this voice's staff only")
    ap.add_argument("--voicing", action="append", metavar="M:VOICE=S.V[:top|:lower]",
                    help="in measure M, VOICE's notes are staff S voice V's (top or lower "
                         "notes of its chords); repeat for more")
    args = ap.parse_args()
    try:
        color = rgb(args.color)
    except ValueError as e:
        sys.exit(f"--color: {e}")
    override = [n.strip() for n in args.names.split(",")] if args.names else None

    score = Mscz(args.input)
    root = score.xml()
    found = voice_staves(root.find("Score"), override)
    if args.voice.lower() not in found:
        sys.exit(f"--voice: no voice {args.voice!r}; the voices are {', '.join(found)}")
    voicing = parse_voicing(args.voicing)
    unknown = sorted({n for _, n in voicing} - set(found))
    if unknown:
        sys.exit(f"--voicing: no voice {', '.join(unknown)}; the voices are {', '.join(found)}")
    staves = root.find("Score").findall("Staff")
    staff, j = found[args.voice.lower()]
    for mi, m in enumerate(staff.findall("Measure")):
        moved = voicing_source(staves, voicing, mi, args.voice)
        if moved:
            measure, v, part = moved
            paint_part(measure.findall("voice")[v], part, color)
            paint_unisons(measure, v, color, part)
            continue
        vs = m.findall("voice")
        if j < len(vs):
            paint(vs[j], color, lyrics=False)
            paint_unisons(m, j, color)
    if args.lyrics_under_voice:
        lyrics_under_voice(root.find("Score"), staff)
    score.set_xml(root)
    score.write(args.output)


if __name__ == "__main__":
    main()
