#!/usr/bin/env python3
"""Play the recitation of a chant score faster: quarter notes in a long run sound
shorter (1.5 times as fast), while they stay quarters on the page.

usage: tools/mscz-recitation-tempo.py SCORE.mscz [--more-than N] [--factor F] [out.mscz]

A run is a stretch of consecutive quarter notes in the soprano (voice 1 of the top
staff) of more than N notes (default 10), whatever their pitches: the words recited on
one or two notes before a cadence («Heilige God, Heilige Sterke, ... ontferm U o-ver»).
Each run gets a hidden tempo marking at F times (default 1.5) the tempo in force at
its first note, and the note after it one back to that tempo, so the halves of the cadence keep their
length. MuseScore's playback, videos and MP3s follow them; the layout, the MusicXML's
notes and the PDF stay the same.

Every voice must move in quarters with the soprano through a run, since a tempo
marking speeds up all of them; a run where one doesn't is refused. Runs stop at a
repeat or section boundary, and a repeat that starts in a run gets a marking at its
start, so the tempo is right again after the jump back.

The base tempo is a tempo marking at the start of the score (tools/mscz-set-tempo.py),
or MuseScore's default ♩=120. Hidden tempo markings after the first note are taken to
be this script's and replaced, so it can run again after the score changes; visible
ones are kept. The score is changed in place unless out.mscz is given.
"""
import re
import sys
import xml.etree.ElementTree as ET
from fractions import Fraction as F
from mscz import DURATIONS, Mscz, dotted

DEFAULT = F(2)   # MuseScore's <tempo> is in quarter notes per second: ♩=120


def tempo_xml(per_sec, indent):
    bpm = per_sec * 60
    text = f"{float(bpm):g}"
    return (f"<Tempo>\n{indent}  <tempo>{float(per_sec):g}</tempo>\n{indent}  <followText>1</followText>\n"
            f"{indent}  <visible>0</visible>\n{indent}  <text><sym>metNoteQuarterUp</sym> = {text}</text>\n"
            f"{indent}  </Tempo>\n{indent}")


def length(c):
    if c.findtext("durationType") == "measure":
        return F(c.findtext("duration"))
    return dotted(DURATIONS[c.findtext("durationType")], int(c.findtext("dots") or 0))


def is_hidden_tempo(el):
    return el.tag == "Tempo" and el.findtext("visible") == "0"


def analyse(root, more_than, factor):
    """[(measure index, chord index in voice 1, quarters per second)]: where the top
    staff's voice 1 gets a hidden tempo marking (indices count all <Measure> elements of
    the staff and all <Chord>/<Rest> of its first voice, from 0)."""
    staves = root.find("Score").findall("Staff")
    # every chord or rest of every voice: (start, end, duration type)
    spans = []
    sop = []       # soprano: (start, measure index, chord index, chord)
    tempos = {}    # visible (kept) or first tempo markings: moment -> quarters per second
    boundary = set()   # moments where a run must stop: repeat starts and ends, sections
    repeat_starts = []  # (moment, measure index, end moment of the repeat)
    for si, staff in enumerate(staves):
        t = F(0)
        first = True
        for mi, meas in enumerate(staff.findall("Measure")):
            mlen = None
            for vi, voice in enumerate(meas.findall("voice")):
                tt, k = t, 0
                for el in voice:
                    if el.tag == "Tempo" and si == 0 and vi == 0:
                        if not is_hidden_tempo(el) or first:
                            tempos[tt] = F(el.findtext("tempo"))
                    if el.tag not in ("Chord", "Rest"):
                        continue
                    if el.find("acciaccatura") is not None or el.find("appoggiatura") is not None \
                            or any(c.tag.startswith("grace") for c in el):
                        sys.exit(f"grace notes in measure {mi + 1}: not handled")
                    d = length(el)
                    spans.append((tt, tt + d, el.tag == "Chord" and el.findtext("durationType") == "quarter"
                                  and not el.findtext("dots")))
                    if si == 0 and vi == 0:
                        sop.append((tt, mi, k, el))
                        first = False
                    tt += d
                    k += 1
                if vi == 0:
                    mlen = tt - t
            if si == 0:
                if meas.find("startRepeat") is not None:
                    boundary.add(t)
                    repeat_starts.append([t, mi, None])
                if meas.find("endRepeat") is not None:
                    boundary.add(t + mlen)
                    for r in repeat_starts:
                        if r[2] is None:
                            r[2] = t + mlen
                if any(b.findtext("subtype") == "section" for b in meas.findall("LayoutBreak")):
                    boundary.add(t + mlen)
            t += mlen
    # the runs
    runs, cur = [], []
    for x in sop:
        quarter = x[3].tag == "Chord" and x[3].findtext("durationType") == "quarter" and not x[3].findtext("dots")
        if cur and (not quarter or x[0] in boundary):
            runs.append(cur)
            cur = []
        if quarter:
            cur.append(x)
    if cur:
        runs.append(cur)
    runs = [r for r in runs if len(r) > more_than]
    # every voice in quarters with the soprano through each run
    for r in runs:
        a, b = r[0][0], r[-1][0] + F(1, 4)
        for s, e, quarter in spans:
            if s < b and e > a and not (quarter and a <= s and e <= b):
                sys.exit(f"measure {r[0][1] + 1}: a run of {len(r)} quarters from soprano note "
                         f"{r[0][2] + 1}, but another voice doesn't move in quarters with it")
    # the tempo wanted at each soprano onset
    fast = {x[0] for r in runs for x in r}
    base, wanted = DEFAULT, []
    for x in sop:
        base = next((tempos[m] for m in sorted(tempos, reverse=True) if m <= x[0]), DEFAULT)
        wanted.append(base * factor if x[0] in fast else base)
    if sop[0][0] in fast:   # its marking would pass for the base tempo next time
        sys.exit("a run starts at the score's first note: not handled")
    marks, prev = [], wanted[0]   # the start plays at the base tempo already
    for x, w in zip(sop, wanted):
        if w != prev and x[0] not in tempos:
            marks.append((x[1], x[2], w))
        prev = w
    # a repeat: after the jump back, its start needs the tempo it wants again
    have = {(m, k) for m, k, _ in marks}
    for start, mi, end in repeat_starts:
        i = next(i for i, x in enumerate(sop) if x[0] == start)
        last = max((i for i, x in enumerate(sop) if end is not None and x[0] < end), default=i)
        if wanted[last] != wanted[i] and (sop[i][1], sop[i][2]) not in have and start not in tempos:
            marks.append((sop[i][1], sop[i][2], wanted[i]))
    return sorted(marks), runs


def patch(mscx, marks):
    """The score (text) with this script's earlier markings out and the new ones in."""
    p = mscx.index("</Part>")
    m = re.search(r'<Staff id="1">.*?</Staff>', mscx[p:], flags=re.S)
    s0, s1 = p + m.start(), p + m.end()
    staff = mscx[s0:s1]
    measures = list(re.finditer(r"<Measure[^>]*>.*?</Measure>", staff, flags=re.S))
    want = {}
    for mi, k, w in marks:
        want.setdefault(mi, []).append((k, w))
    out, last, first = [], 0, True
    for mi, mm in enumerate(measures):
        meas = mm.group(0)
        v = re.search(r"<voice>.*?</voice>", meas, flags=re.S)
        voice = v.group(0)
        # earlier hidden markings, but not one before the score's first note
        def drop(t):
            nonlocal first
            if first and not re.search(r"<(Chord|Rest)>", voice[:voice.index(t.group(0))]):
                return t.group(0)
            return "" if "<visible>0</visible>" in t.group(0) else t.group(0)
        voice = re.sub(r"[ \t]*<Tempo>.*?</Tempo>\n?", drop, voice, flags=re.S)
        if re.search(r"<(Chord|Rest)>", voice):
            first = False
        chords = list(re.finditer(r"(?<=\n)([ \t]*)<(Chord|Rest)>", voice))
        for k, w in sorted(want.get(mi, []), reverse=True):
            c = chords[k]
            voice = voice[:c.end(1)] + tempo_xml(w, c.group(1)) + voice[c.end(1):]
        meas = meas[:v.start()] + voice + meas[v.end():]
        out.append(staff[last:mm.start()] + meas)
        last = mm.end()
    out.append(staff[last:])
    return mscx[:s0] + "".join(out) + mscx[s1:]


def main(args):
    more_than, factor, files = 10, F(3, 2), []
    while args:
        a = args.pop(0)
        if a == "--more-than":
            more_than = int(args.pop(0))
        elif a == "--factor":   # 2 played the recitation as eighths: too steep (2026-11-22)
            factor = F(args.pop(0))
        else:
            files.append(a)
    if len(files) not in (1, 2) or not files[0].endswith(".mscz"):
        sys.exit(__doc__.split("\n\n")[1])
    src, dst = files[0], files[-1]
    score = Mscz(src)
    # this script's earlier markings out first, so they don't count as the base tempo
    clean = patch(score.text(), [])
    marks, runs = analyse(ET.fromstring(clean.encode("utf-8")), more_than, factor)
    score.set_text(patch(clean, marks))
    # check: the markings went where they were meant to
    check, _ = analyse(ET.fromstring(score.mscx), more_than, factor)
    assert check == marks, (check, marks)
    # the measure numbers MuseScore shows (a split measure's second half has none)
    shown, n = [], 0
    for meas in ET.fromstring(score.mscx).find("Score").find("Staff").findall("Measure"):
        n += meas.findtext("irregular") != "1"
        shown.append(n)
    for r in runs:
        print(f"  m{shown[r[0][1]]} note {r[0][2] + 1}: {len(r)} quarters {float(factor):g} times as fast")
    for mi, k, w in marks:
        print(f"  hidden ♩={float(w * 60):g} at m{shown[mi]} note {k + 1}")
    score.write(dst)
    print(f"{src} -> {dst}")


if __name__ == "__main__":
    main(sys.argv[1:])
