#!/usr/bin/env python3
"""Check that a LilyPond PDF shows the same notes as a MuseScore 4 .mscz.

The .mscz is ground truth. The PDF is read independently of any MusicXML or
.ly file: `mutool draw -F trace` gives every glyph by name (Emmentaler
noteheads, clefs, accidentals, dots) and every path (staff lines, stems,
barlines, slurs). From those it works out, per staff and voice:

  pitch    clef + staff position + key signature + accidentals, which last
           to the barline in their own octave (LilyPond's default style)
  duration notehead type + dots, and for black heads the flags or beams at
           the stem's tip (one per halving: eighth, sixteenth)
  voice    stem up = voice 1, stem down = voice 2; stemless whole notes by
           elimination within their column. A staff with one voice in the
           .mscz (the men in a score for three voices) is all voice 1, its
           stems either way and its slurs on either side
  measure  barlines

and compares each voice note by note (spelling included, so Bb4 != A#4),
plus the number of measures, the total length of every measure and every slur.

Stems must follow the voices: up in voice 1, down in voice 2. A stem
direction forced against its voice in the .mscz (StemDirection down in voice
1 or up in voice 2, where the staff has both voices in that measure) is a
problem, and so is a column in the PDF whose two notes have their stems the
same way. Such a note was usually entered in the wrong voice and moved
later, keeping its stem.

A chord within a voice (the bass's octaves) is compared as a whole: its
heads share one stem. Stemless whole notes can't show their voice, so a
column of three or more is read as voice 1 on top and voice 2 below it; a
score that splits them differently gets a difference reported, not a pass.

Scope is what the church scores use: two staves (treble + bass) with two
voices each (or one), whole notes down to sixteenths with dots,
flags and beams, slurs. Which notes a beam groups isn't compared: the .mscz
doesn't store that (MuseScore beams by the time signature as it lays out).
A staff silent for a whole measure (a measure rest, the men resting
while the women sing) is compared too: its rests in the PDF (whole, breve or
longa rest glyphs) must be in the same measures of the same staves.
Anything else (other rests, ties, tuplets, more staves) stops the check
with exit status 2 rather than giving a false pass.

usage: tools/check-pdf-notes.py score.mscz score.pdf [score2.mscz score2.pdf ...]
exit status: 0 all match, 1 differences found, 2 unsupported input
"""
import collections
import subprocess
import sys
import xml.etree.ElementTree as ET
from fractions import Fraction as F
from mscz import Mscz, dotted

LETTERS = "CDEFGAB"
DUR = {"whole": F(1), "half": F(1, 2), "quarter": F(1, 4), "eighth": F(1, 8), "16th": F(1, 16)}
HEAD_DUR = {"s0": F(1), "s1": F(1, 2), "s2": F(1, 4)}
CLEF_BOTTOM_LINE = {"clefs.G": (2, 4), "clefs.F": (4, 2)}  # (letter index, octave): E4, G2
PAGE_OFFSET = 10000  # stack pages downwards in one coordinate frame
# the glyphs of a measure rest: whole, breve, longa (LilyPond picks by the
# measure's length), and their forms with a ledger line, outside the staff
MEASURE_RESTS = {"rests.0", "rests.M1", "rests.M2", "rests.0o", "rests.M1o", "rests.M2o"}


class Unsupported(Exception):
    pass


def name(letter, alter, octave):
    return letter + {-2: "bb", -1: "b", 0: "", 1: "#", 2: "x"}[alter] + str(octave)


# ---------------------------------------------------------------- .mscz
def read_mscz(path):
    """-> ({staff id: [voice 1 notes, voice 2 notes]}, [measure lengths], [problems],
    Counter of measure rests by (staff id, measure index)).
    A note is (measure index, name, duration, slur start, slur end); a chord's name
    is its notes' names, low to high. A measure's
    length is its len attribute, else that of the time signature in force. A measure
    excluded from the measure count (the second half of a measure split for a line
    break, see tools/mscz-split-measures.py) is joined to the one before: their
    barline is invisible, so in the pdf they are one measure. A measure rest is
    read only where its staff has no notes in that measure."""
    score = Mscz(path).xml().find("Score")
    staves, lens, problems = {}, None, []
    rests = collections.Counter()
    for staff in score.findall("Staff"):
        voices = collections.defaultdict(list)
        staff_lens = []
        sig = None
        mi = -1
        for meas in staff.findall("Measure"):
            ts = meas.find("voice/TimeSig")
            if ts is not None:
                sig = F(int(ts.findtext("sigN")), int(ts.findtext("sigD")))
            length = F(meas.get("len")) if meas.get("len") else sig
            if meas.findtext("irregular") == "1" and staff_lens:
                staff_lens[-1] += length
            else:
                mi += 1
                staff_lens.append(length)
            stems = []  # (voice index, forced direction, note name)
            for vi, voice in enumerate(meas.findall("voice")):
                if vi > 1:
                    raise Unsupported(f"more than two voices (m{mi + 1})")
                for el in voice:
                    if (el.tag == "Rest" and el.findtext("durationType") == "measure"
                            and el.findtext("visible") != "0"):
                        rests[int(staff.get("id")), mi] += 1
                        continue
                    if el.tag in ("Rest", "Tuplet"):
                        raise Unsupported(f"{el.tag} in m{mi + 1}")
                    if el.tag != "Chord":
                        continue
                    if el.findtext("visible") == "0":
                        raise Unsupported(f"invisible chord in m{mi + 1}")
                    dtype = el.findtext("durationType")
                    if dtype not in DUR:
                        raise Unsupported(f"{dtype} note in m{mi + 1}")
                    d = dotted(DUR[dtype], int(el.findtext("dots") or 0))
                    names = []
                    for n in el.findall("Note"):
                        if n.find("Tie") is not None or any(s.get("type") == "Tie" for s in n.findall("Spanner")):
                            raise Unsupported(f"tie in m{mi + 1}")
                        pitch, tpc = int(n.findtext("pitch")), int(n.findtext("tpc"))
                        letter, alter = "FCGDAEB"[(tpc - 6) % 7], (tpc - 6) // 7 - 1
                        octave = (pitch - alter) // 12 - 1
                        assert 12 * (octave + 1) + [0, 2, 4, 5, 7, 9, 11][LETTERS.index(letter)] + alter == pitch
                        names.append((pitch, name(letter, alter, octave)))
                    slurs = [s for s in el.findall("Spanner") if s.get("type") == "Slur"]
                    voices[vi].append((mi, " ".join(nm for _, nm in sorted(names)), d,
                                       any(s.find("next") is not None for s in slurs),
                                       any(s.find("prev") is not None for s in slurs)))
                    if el.findtext("StemDirection"):
                        stems.append((vi, el.findtext("StemDirection"), voices[vi][-1][1]))
            two_voices = len([v for v in meas.findall("voice") if v.find("Chord") is not None]) == 2
            if rests[int(staff.get("id")), mi] and meas.find("voice/Chord") is not None:
                raise Unsupported(f"measure rest beside notes in m{mi + 1}")
            for vi, direction, nm in stems:
                if two_voices and direction != ("up", "down")[vi]:
                    problems.append(f"staff {staff.get('id')} voice {vi + 1} m{mi + 1} {nm}: "
                                    f"stem forced {direction} in the mscz")
        staves[int(staff.get("id"))] = [voices[0], voices[1]]
        lens = staff_lens
    if len(staves) != 2:
        raise Unsupported(f"{len(staves)} staves")
    return staves, lens, problems, rests


# ---------------------------------------------------------------- PDF
def read_trace(pdf):
    """The PDF's glyphs and paths from mutool's trace, all pages stacked into one
    coordinate frame: (glyphs, staff lines, stems, barlines, slur curves, beam candidates)."""
    trace = subprocess.run(["mutool", "draw", "-q", "-F", "trace", "-o", "-", pdf],
                           check=True, capture_output=True).stdout
    root = ET.fromstring(trace)
    glyphs, hlines, stems, bars, curves, beams = [], [], [], [], [], []
    for page, pg in enumerate(root.iter("page")):
        dy = -page * PAGE_OFFSET
        for el in pg.iter():
            if el.tag == "span":
                for g in el.iter("g"):
                    glyphs.append((g.get("glyph"), float(g.get("x")), float(g.get("y")) + dy))
            elif el.tag in ("stroke_path", "fill_path"):
                # LilyPond paths are in units of 0.1 pt, flipped like the text, so
                # x/10, y/10 lands in the same frame as the glyph positions
                if el.get("transform").split()[:4] != [".1", "0", "0", "-.1"]:
                    raise Unsupported(f"unexpected path transform {el.get('transform')}")
                pts = [(float(p.get("x")) / 10, float(p.get("y")) / 10 + dy)
                       for p in el if p.tag in ("moveto", "lineto")]
                cps = [p for p in el if p.tag == "curveto"]
                if cps:
                    if el.tag == "fill_path":  # slur: from the moveto to the end of the first curve
                        curves.append((pts[0], (float(cps[0].get("x3")) / 10, float(cps[0].get("y3")) / 10 + dy)))
                    continue
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                w, h = max(xs) - min(xs), max(ys) - min(ys)
                if el.tag == "stroke_path" and len(pts) == 2 and h < 0.01 and w > 3:
                    hlines.append((min(xs), max(xs), ys[0], el.get("linewidth")))
                elif el.tag == "fill_path" and len(pts) == 4 and w < 0.27 and 3 < h < 50:  # chords make longer stems
                    stems.append((min(xs), min(ys), max(ys)))
                elif el.tag == "stroke_path" and len(pts) == 2 and w < 0.01 and h > 3:
                    bars.append((xs[0], min(ys), max(ys)))
                elif el.tag == "fill_path" and len(pts) == 4 and w > 1:
                    # beam candidate: a parallelogram with two vertical sides, as
                    # (left x, right x, (low, high) y at the left, (low, high) y at the right)
                    ends = sorted(pts)
                    if abs(ends[0][0] - ends[1][0]) < 0.01 and abs(ends[2][0] - ends[3][0]) < 0.01:
                        beams.append((ends[0][0], ends[2][0], tuple(sorted((ends[0][1], ends[1][1]))),
                                      tuple(sorted((ends[2][1], ends[3][1])))))
    bad = sorted(set(g for g, _, _ in glyphs if g.split(".")[0] in ("rests", "timesig", "ties")
                     and g not in MEASURE_RESTS))
    if bad:
        raise Unsupported(f"glyphs not handled: {bad}")
    # staff lines: the line width of the longest horizontal line
    staff_lw = max(hlines, key=lambda l: l[1] - l[0])[3]
    hlines = [l[:3] for l in hlines if l[3] == staff_lw]
    # and five or more to the same extent: a box round a text (the readers' lines in
    # a long recitation) has two horizontal lines of that width
    extent = collections.Counter((round(a, 1), round(b, 1)) for a, b, _ in hlines)
    hlines = [l for l in hlines if extent[round(l[0], 1), round(l[1], 1)] >= 5]
    return glyphs, hlines, stems, bars, curves, beams


def find_staves(hlines):
    """The staves, top to bottom, from the staff lines: groups of five equally spaced
    lines. -> ([staff dicts], staff space)"""
    ys = sorted(set(round(y, 2) for _, _, y in hlines), reverse=True)
    if len(ys) % 5:
        raise Unsupported(f"{len(ys)} staff lines")
    staves = []
    for i in range(0, len(ys), 5):
        five = ys[i:i + 5]
        sp = (five[0] - five[4]) / 4
        assert all(abs((five[j] - five[j + 1]) - sp) < 0.05 for j in range(4)), five
        x0 = min(a for a, b, y in hlines if abs(y - five[0]) < 0.01)
        staves.append(dict(top=five[0], bottom=five[4], x0=x0, key={}, keyaccs=[]))
    return staves, (staves[0]["top"] - staves[0]["bottom"]) / 4


def staff_of(staves, y):
    return min(staves, key=lambda s: abs((s["top"] + s["bottom"]) / 2 - y))


def find_systems(staves, glyphs, sp):
    """Each staff's clef; the systems as (treble staff, bass staff) pairs."""
    for st in staves:
        cl = [g for g, x, y in glyphs if g.startswith("clefs.")
              and st["bottom"] - sp < y < st["top"] + sp and x < st["x0"] + 6 * sp]
        assert len(cl) == 1, cl
        st["clef"] = cl[0]
    systems = list(zip(staves[0::2], staves[1::2]))
    if any((t["clef"], b["clef"]) != ("clefs.G", "clefs.F") for t, b in systems):
        raise Unsupported("systems are not treble + bass staff pairs")
    return systems


def find_heads(glyphs, staves, sp):
    """A dict per notehead: its type (s0 whole, s1 half, s2 black), place, staff and
    position on it (half staff spaces above the bottom line); the rest is filled in
    by the steps below."""
    heads = []
    for g, x, y in glyphs:
        if g.startswith("noteheads."):
            st = staff_of(staves, y)
            pos = round((y - st["bottom"]) / (sp / 2))
            assert abs((y - st["bottom"]) / (sp / 2) - pos) < 0.05
            heads.append(dict(type=g.split(".")[1], x=x, y=y, st=st, pos=pos,
                              acc=None, dot=0, voices=set(), flag=None, halvings={}, chord=[]))
    return heads


def attach_stems(heads, stems, flags, beams, sp):
    """The voice of each stemmed head (stem up: 1, down: 2), the other heads of its
    chord, and its halvings: one per flag or beam at the stem's tip."""
    used_beams, used_flags = set(), set()
    for sx, sy0, sy1 in stems:
        cand = []
        for h in heads:
            if h["type"] != "s0" and h["x"] - 0.3 <= sx <= h["x"] + 2 * sp:
                if abs(sy0 - h["y"]) < 0.6 * sp:
                    cand.append((abs(sy0 - h["y"]), h, 1))
                if abs(sy1 - h["y"]) < 0.6 * sp:
                    cand.append((abs(sy1 - h["y"]), h, 2))
        assert cand, ("stem without notehead", sx, sy0)
        # a unison is drawn as two identical heads: give each stem its own head
        cand.sort(key=lambda c: (round(c[0], 2), bool(c[1]["voices"])))
        _, h, v = cand[0]
        assert (sx > h["x"] + 0.5 * sp) if v == 1 else (abs(sx - h["x"]) < 0.3), ("stem on wrong side", sx, h["x"])
        h["voices"].add(v)
        # the other heads of a chord lie along the stem, in line with the first
        for o in heads:
            if (o is not h and o["type"] == h["type"] and abs(o["x"] - h["x"]) < 0.3
                    and sy0 - 0.3 * sp < o["y"] < sy1 + 0.3 * sp
                    and abs(o["y"] - h["y"]) > 0.25 * sp):  # a unison's heads differ only by rounding
                o["member_of"] = h
                h["chord"].append(o)
        # flags or beams at the stem's tip halve the duration, once each
        tip = sy1 if v == 1 else sy0
        n = 0
        for i, (g, fx, fy) in enumerate(flags):
            if g[6] == "ud"[v - 1] and 0 <= fx - sx < 0.25 * sp and abs(fy - tip) < 0.3 * sp:  # at the stem's right edge
                n += int(g[7:]) - 2  # flags.u3 = eighth, flags.u4 = sixteenth
                used_flags.add(i)
        for i, (x0, x1, (l0, l1), (r0, r1)) in enumerate(beams):
            if x0 - 0.3 <= sx <= x1 + 0.3:
                t = (sx - x0) / (x1 - x0)
                lo, hi = l0 + t * (r0 - l0), l1 + t * (r1 - l1)
                # the beam crosses the stem within its outer 2 sp
                near = (tip - 2 * sp, tip + 0.3 * sp) if v == 1 else (tip - 0.3 * sp, tip + 2 * sp)
                if hi > near[0] and lo < near[1] and hi > sy0 - 0.3 * sp and lo < sy1 + 0.3 * sp:
                    n += 1
                    used_beams.add(i)
        if n and h["type"] != "s2":
            raise Unsupported(f"flag or beam on a {h['type']} notehead (tremolo?)")
        h["halvings"][v] = n
    assert len(used_flags) == len(flags), ("flag without stem", [f for i, f in enumerate(flags) if i not in used_flags])
    assert len(used_beams) == len(beams), ("beam without stem", [b for i, b in enumerate(beams) if i not in used_beams])


def flag_same_way_columns(heads):
    """Two heads of one column with their stems the same way: an error, reported by
    check(); the higher is taken as voice 1 so that the comparison can go on."""
    for h in heads:
        col = [o for o in heads if o is not h and o["st"] is h["st"] and abs(o["x"] - h["x"]) < 0.5
               and len(h["voices"]) == 1 and o["voices"] == h["voices"] and o["y"] != h["y"]]
        if col:
            assert len(col) == 1
            hi, lo = sorted((h, col[0]), key=lambda o: -o["y"])
            way = "up" if h["voices"] == {1} else "down"
            hi["voices"], lo["voices"] = {1}, {2}
            hi["flag"] = lo["flag"] = f"stem {way}, the same way as the other note in its column"
    for h in heads:
        assert h["type"] == "s0" or h["voices"] or "member_of" in h, ("notehead without stem", h["x"], h["y"])


def attach_dots(glyphs, heads, staves, bars, sp):
    """Each augmentation dot to the notehead left of it; a repeat sign's dots are skipped."""
    for g, x, y in glyphs:
        if g == "dots.dot":
            st = staff_of(staves, y)
            cand = [h for h in heads if h["st"] is st and 0 < x - h["x"] < 3.5 * sp and abs(y - h["y"]) <= 0.75 * sp]
            if not cand and any(abs(bx - x) < 2 * sp and y0 < y < y1 for bx, y0, y1 in bars):
                continue  # a repeat sign's dot
            assert cand, ("dot without notehead", x, y)
            h = min(cand, key=lambda h: (abs(y - h["y"]), x - h["x"]))
            # a unison's two identical heads share one dot
            for o in cand:
                if o is h or (o["type"] == h["type"] and abs(o["x"] - h["x"]) < 0.3 and abs(o["y"] - h["y"]) < 0.01):
                    o["dot"] += 1


def find_barlines(staves, heads, rests, bars, sp):
    """Each staff's barlines that span one staff; a double or final bar counts once,
    and a start repeat before a system's first note (or measure rest) ends no measure."""
    for st in staves:
        xs = [h["x"] for h in heads if h["st"] is st] + [r["x"] for r in rests if r["st"] is st]
        if not xs:
            raise Unsupported("a staff without notes or measure rests in one of its systems")
        first = min(xs)
        xs = sorted(x for x, y0, y1 in bars
                    if y0 <= st["bottom"] + 0.2 and y1 >= st["top"] - 0.2 and y1 - y0 < 5 * sp and x > first)
        st["bars"] = [x for i, x in enumerate(xs) if i == 0 or x - xs[i - 1] >= 1.5 * sp]


def attach_accidentals(glyphs, heads, rests, staves, sp):
    """An accidental belongs to the next head at the same position, else to the key
    signature (before the staff's first note or measure rest)."""
    for g, x, y in glyphs:
        if g.startswith("accidentals."):
            st = staff_of(staves, y)
            pos = round((y - st["bottom"]) / (sp / 2))
            kind = {"flat": -1, "natural": 0, "sharp": 1}[g.split(".")[1]]
            cand = [h for h in heads if h["st"] is st and h["pos"] == pos and 0 < h["x"] - x < 3 * sp]
            if cand:
                h = min(cand, key=lambda h: h["x"] - x)
                assert h["acc"] is None
                h["acc"] = kind
            else:
                assert x < min([h["x"] for h in heads if h["st"] is st] + [r["x"] for r in rests if r["st"] is st]), \
                    ("accidental without notehead", x, y)
                li = CLEF_BOTTOM_LINE[st["clef"]][0]
                st["key"][LETTERS[(li + pos) % 7]] = kind


def assign_voices(systems, heads, rests, single, sp):
    """Measure, name and duration of every head, the notes of each voice, and the
    measure of every measure rest.
    -> ({staff number: {voice: [head]}}, number of measures,
        Counter of measure rests by (staff number, measure index))"""
    voices = {1: {1: [], 2: []}, 2: {1: [], 2: []}}  # staff -> voice -> [(measure, head)]
    rest_measures = collections.Counter()
    first_measure = 0
    for t, b in systems:
        if len(t["bars"]) != len(b["bars"]):
            raise Unsupported("staves of one system have different barlines")
        for stn, st in ((1, t), (2, b)):
            for r in rests:
                if r["st"] is st:
                    rest_measures[stn, first_measure + sum(1 for x in st["bars"] if x < r["x"])] += 1
            li, oc = CLEF_BOTTOM_LINE[st["clef"]]
            sh = sorted((h for h in heads if h["st"] is st), key=lambda h: h["x"])
            carried = {}
            for h in sh:
                h["m"] = first_measure + sum(1 for x in st["bars"] if x < h["x"])
                d = li + h["pos"]
                letter, octave = LETTERS[d % 7], oc + d // 7
                k = (h["m"], letter, octave)
                if h["acc"] is not None:
                    carried[k] = h["acc"]
                h["name"] = name(letter, carried.get(k, st["key"].get(letter, 0)), octave)
                h["dur"] = dotted(HEAD_DUR[h["type"]], h["dot"])
            if stn in single:  # one voice: every head is voice 1, its stem up or down
                for h in sh:
                    way = next(iter(h["voices"]), 1)
                    h["halvings"] = {1: h["halvings"].get(way, 0)}
                    h["voices"] = {1} if "member_of" not in h else set()
                for h in sh:  # whole notes in one column are a chord
                    if h["type"] == "s0" and "member_of" not in h:
                        for o in sh:
                            if (o is not h and o["type"] == "s0" and "member_of" not in o
                                    and abs(o["x"] - h["x"]) < 0.3):
                                o["member_of"], o["voices"] = h, set()
                                h["chord"].append(o)
            for h in sh if stn not in single else []:  # whole notes have no stem
                if h["type"] != "s0":
                    continue
                wholes = [o for o in sh if o is not h and o["type"] == "s0" and abs(o["x"] - h["x"]) < 2.5 * sp]
                stemmed = set().union(*(o["voices"] for o in sh if o["type"] != "s0" and abs(o["x"] - h["x"]) < 1.5 * sp))
                if len(wholes) >= 2:  # a chord: voice 1 on top, the rest voice 2
                    assert not stemmed
                    col = sorted(wholes + [h], key=lambda o: -o["y"])
                    h["voices"] = {1} if h is col[0] else {2}
                    if h is col[1]:
                        h["chord"] = col[2:]
                        for o in col[2:]:
                            o["member_of"] = h
                elif wholes:
                    assert not stemmed
                    o = wholes[0]
                    if abs(o["y"] - h["y"]) < 0.01:  # unison: printed side by side
                        h["voices"] = {1} if h["x"] < o["x"] else {2}
                    else:
                        h["voices"] = {1} if h["y"] > o["y"] else {2}
                elif stemmed:
                    assert len(stemmed) == 1
                    h["voices"] = {3 - min(stemmed)}
                else:
                    h["voices"] = {1, 2}
                    h["flag"] = "lone whole note, taken as both voices"
            for h in sh:
                h["durs"] = {v: h["dur"] / 2 ** h["halvings"].get(v, 0) for v in h["voices"]}
                if h["chord"]:
                    for o in h["chord"]:
                        if o["dur"] != h["dur"]:
                            h["flag"] = f"chord member {o['name']} is {o['dur']}"
                    h["name"] = " ".join(o["name"] for o in sorted(h["chord"] + [h], key=lambda o: o["y"]))
            for v in (1, 2):
                voices[stn][v] += [h for h in sh if v in h["voices"] and "member_of" not in h]
        first_measure += len(t["bars"])
    return voices, first_measure, rest_measures


def read_pdf(pdf, single=()):
    """The notes of the PDF. single: the staves (1, 2) with one voice, whose stems go
    either way. -> (voices as assign_voices gives them, number of measures, key
    signatures, slur curves, staff space, measure rests as assign_voices gives them)"""
    glyphs, hlines, stems, bars, curves, beams = read_trace(pdf)
    staves, sp = find_staves(hlines)
    # beams are about half a staff space thick; thinner shapes are ledger lines and lyric lines
    beams = [b for b in beams if 0.35 * sp < b[2][1] - b[2][0] < 0.65 * sp
             and abs((b[2][1] - b[2][0]) - (b[3][1] - b[3][0])) < 0.01]
    flags = [(g, x, y) for g, x, y in glyphs if g.startswith("flags.")]
    systems = find_systems(staves, glyphs, sp)
    heads = find_heads(glyphs, staves, sp)
    rests = [dict(x=x, st=staff_of(staves, y)) for g, x, y in glyphs if g in MEASURE_RESTS]
    attach_stems(heads, stems, flags, beams, sp)
    flag_same_way_columns(heads)
    attach_dots(glyphs, heads, staves, bars, sp)
    find_barlines(staves, heads, rests, bars, sp)
    attach_accidentals(glyphs, heads, rests, staves, sp)
    voices, nmeasures, rest_measures = assign_voices(systems, heads, rests, single, sp)
    keys = sorted(set(tuple(sorted(st["key"].items())) for st in staves))
    return voices, nmeasures, keys, curves, sp, rest_measures


# ---------------------------------------------------------------- compare
def check(mscz, pdf):
    """Compare one score with its PDF and print what differs; True if nothing does."""
    print(f"{mscz}  vs  {pdf}")
    ms, lens, problems, ms_rests = read_mscz(mscz)
    single = {stn for stn, sid in ((1, 1), (2, 2)) if not ms[sid][1]}
    pv, nmeasures, keys, curves, sp, pdf_rests = read_pdf(pdf, single)
    if nmeasures != len(lens):
        problems.append(f"{len(lens)} measures in mscz, {nmeasures} in pdf")
    # staff ids and staff numbers are both 1 (top) and 2 (bottom)
    for (stn, m) in sorted(set(ms_rests) | set(pdf_rests)):
        if ms_rests[stn, m] != pdf_rests[stn, m]:
            problems.append(f"staff {stn} m{m + 1}: {ms_rests[stn, m]} measure rest(s) in mscz, "
                            f"{pdf_rests[stn, m]} in pdf")
    total = nslurs = 0
    unused = list(curves)
    for stn, sid in ((1, 1), (2, 2)):
        for v in (1,) if stn in single else (1, 2):
            a, b = ms[sid][v - 1], pv[stn][v]
            where = f"staff {stn} voice {v}"
            total += len(a)
            if len(a) != len(b):
                problems.append(f"{where}: {len(a)} notes in mscz, {len(b)} in pdf")
            for i, ((mm, nm, d, _, _), h) in enumerate(zip(a, b)):
                if (mm, nm, d) != (h["m"], h["name"], h["durs"][v]):
                    problems.append(f"{where} note {i + 1}: mscz m{mm + 1} {nm} {d}, pdf m{h['m'] + 1} {h['name']} {h['durs'][v]}")
                if h["flag"]:
                    problems.append(f"{where} m{h['m'] + 1} {h['name']}: in the pdf, {h['flag']}")
            sums = collections.Counter()
            for h in b:
                sums[h["m"]] += h["durs"][v]
            for m, ln in enumerate(lens):
                if sums[m] != ln and not ms_rests[sid, m]:
                    problems.append(f"{where} m{m + 1}: pdf notes add up to {sums[m]}, measure is {ln}")
            # slurs: pair starts and ends within the voice, then find the curve between the two heads
            open_, pairs = [], []
            for i, (mm, _, _, start, end) in enumerate(a):
                if end:
                    if not open_:
                        raise Unsupported(f"{where} m{mm + 1}: slur end without a slur start in that voice")
                    pairs.append((open_.pop(), i))
                if start:
                    open_.append(i)
            nslurs += len(pairs)
            sides = (1, -1) if stn in single else (1,) if v == 1 else (-1,)  # one voice: either side
            for i, j in pairs:
                label = f"{where} slur {a[i][1]} (m{a[i][0] + 1}) -> {a[j][1]} (m{a[j][0] + 1})"
                if j >= len(b):
                    problems.append(f"{label}: notes missing in pdf")
                    continue
                h0, h1 = b[i], b[j]
                found = []
                for side in sides:
                    # measured from the chord's head on the slur's side (a chord in octaves is 3.5 sp high)
                    y0, y1 = (side * max(side * o["y"] for o in [h] + h.get("chord", [])) for h in (h0, h1))
                    # a slur over a stem ends just beyond its tip, about 4 sp from the head
                    found += [c for c in unused
                              if h0["x"] - sp < c[0][0] < h0["x"] + 2.5 * sp and h1["x"] - 1.5 * sp < c[1][0] < h1["x"] + 2 * sp
                              and 0 < side * (c[0][1] - y0) < 5 * sp and 0 < side * (c[1][1] - y1) < 5 * sp]
                if len(found) == 1:
                    unused.remove(found[0])
                else:
                    problems.append(f"{label}: {len(found)} matching curves in pdf")
    for c in unused:
        problems.append(f"curve in pdf at x={c[0][0]:.1f} matches no slur in mscz")
    nrests = f", {sum(ms_rests.values())} measure rest(s)" if ms_rests else ""
    print(f"  {total} notes, {nslurs} slurs, {nmeasures} measures{nrests}; key signature in pdf: {keys}")
    for p in problems:
        print("  PROBLEM:", p)
    print("  OK" if not problems else f"  {len(problems)} problem(s)")
    return not problems


def main(args):
    if not args or len(args) % 2:
        sys.exit(__doc__.strip().split("\n\n")[-1])
    status = 0
    for mscz, pdf in zip(args[0::2], args[1::2]):
        try:
            if not check(mscz, pdf):
                status = max(status, 1)
        except Unsupported as e:
            print(f"  UNSUPPORTED: {e}")
            status = 2
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
