#!/usr/bin/env python3
"""Give a MuseScore 4 .mscz a hidden tempo marking at its start, so it plays
(and its videos and MP3s run) at that tempo instead of MuseScore's default
♩=120, without changing the layout. A tempo marking already at the start is
replaced; any later ones are left alone.

usage: tools/mscz-set-tempo.py score.mscz BEAT BPM [out.mscz]

BEAT is quarter or half, BPM the beats per minute: «half 120» is 𝅗𝅥=120.
The score is changed in place unless out.mscz is given.
"""
import re
import sys
from mscz import Mscz

BEATS = {"quarter": ("metNoteQuarterUp", 1), "half": ("metNoteHalfUp", 2)}


def tempo_xml(beat, bpm):
    sym, quarters = BEATS[beat]
    # <tempo> is in quarter notes per second
    per_sec = f"{bpm * quarters / 60:.6g}"
    return ("<Tempo>\n<tempo>" + per_sec + "</tempo>\n<followText>1</followText>\n"
            "<visible>0</visible>\n<text><sym>" + sym + "</sym> = " + f"{bpm:g}" + "</text>\n</Tempo>\n")


def patch(mscx, beat, bpm):
    # the first measure of the first staff in the score (not the one in <Part>)
    """The score (text) with a hidden tempo marking before the first note or rest
    of its first measure, in place of one already there."""
    m = re.search(r'(<Staff id="1">\s*)(<VBox>.*?</VBox>\s*)?<Measure[^>]*>.*?</Measure>',
                  mscx[mscx.index("</Part>"):], flags=re.S)
    if not m:
        sys.exit("no first measure found")
    start = mscx.index("</Part>") + m.start()
    end = mscx.index("</Part>") + m.end()
    measure = mscx[start:end]
    measure = re.sub(r"[ \t]*<Tempo>.*?</Tempo>\n?", "", measure, count=1, flags=re.S)
    # before the first note or rest of voice 1, after its clef, key and time signatures
    measure, n = re.subn(r"(\n\s*)(<Chord>|<Rest>)", lambda x: x.group(1) + tempo_xml(beat, bpm) + x.group(1).lstrip("\n") + x.group(2),
                         measure, count=1)
    if not n:
        sys.exit("no note or rest in the first measure")
    return mscx[:start] + measure + mscx[end:]


def main(src, beat, bpm, dst=None):
    if beat not in BEATS:
        sys.exit(f"BEAT must be one of {', '.join(BEATS)}")
    bpm = float(bpm)
    dst = dst or src
    score = Mscz(src)
    score.set_text(patch(score.text(), beat, bpm))
    score.write(dst)
    print(f"{src} -> {dst}: {beat} = {bpm:g}")


if __name__ == "__main__":
    if len(sys.argv) not in (4, 5):
        sys.exit(__doc__)
    main(*sys.argv[1:])
