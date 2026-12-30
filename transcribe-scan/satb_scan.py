#!/usr/bin/env python3
"""Read a scanned four-part score (S A on a treble staff, T B on a bass staff,
the lyrics between them; quarters, halves and wholes, no beams) into the
compact note text of a score module, and build the score from that module.

usage: tools/transcribe-scan/satb_scan.py --read PDF [--key FLATS] [--overlay DIR]
       tools/transcribe-scan/satb_scan.py NAME

--read prints a first reading, one line per measure, for transcription/scan/NAME.py; with
--overlay it also draws the reading over every system (S red, A orange, T blue,
B green, a pitch name by each head) so that it can be compared with the scan.
It needs pdftoppm, ImageMagick (to straighten skewed pages), numpy and scipy.

How the page is read: the staff lines are the rows that are dark over most of
the width, five to a staff, two staves to a system; a filled head is a place
where an ellipse of about a head's size is almost all black once the staff
lines are taken out, a hollow head (half, whole) a white hole of a head's size
inside black; a head has an up stem when the column at its right edge is black
for 2.5 staff spaces above it, a down stem when the column at its left edge is
black for 2.5 below it (a head with both is in both voices of its staff). Up
stems are the upper voice (S, T), down stems the lower (A, B); a whole note
(no stem) is the upper voice's when it is the top head of its column, the
lower voice's otherwise. A bar line is a column black from the top of the
treble staff to the bottom of the bass staff. Not read: accidentals other
than the key (the reading writes the key's pitch), slurs, ties, dots, flags,
fermatas and the text: these are added by hand in the module.

The module (transcription/scan/NAME.py) has OUT, TITLE, SUBTITLE, COMPOSER, STYLE_FROM,
KEY (flats; negative for sharps), MEASURES (the note text) and LYRICS; optionally
FRAMES, {measure number: text}, a text frame after that measure for words not set
to music (its lines as given; tools/rebuild-score.py prints it between the systems);
TITLES, {measure number: text}, a title after that measure for a section with a heading of
its own (centered, in the title's font); SECTIONS, [measure
numbers], a section break after each of those measures, where the source interrupts the music
with text that isn't transcribed; and
BRACKET = True for a bracket before the two staves, as in the source; METER = (4, 4) for a
visible time signature, as in the source (the first measure, if shorter, an upbeat), instead of
the hidden ones of free meter. Every slurred syllable gets an extender line, also one inside a
word: MuseScore draws a melisma line only on a word's last syllable and can't show a hyphen and
a line together, so the word is ended after the held syllable («sme ___ king») and its hyphen
there goes (MELISMA_LINES = False keeps the hyphens there instead, as the tools did before 2026-12-30).
The note text has one line
per measure:

    S: c5 c5 (c5 b4) c5 d5 (d5 c5) b4:2 | A: ... | T: ... | B: f2+f3 ...

A pitch is a letter, an optional accidental (# n b, written only where the
key doesn't give it; with CARRY_ACCIDENTALS = True in the module, also where an
earlier accidental in the measure gives it, as it holds to the bar line in both
voices of the staff) and an octave, or «r» for a rest; «:2» a half, «:b» a breve, «.» after it a dot, «:1» a whole (a quarter
otherwise); «+» joins the heads of a chord in one voice; brackets make a
slur, «~» after a note ties it to the next, «*» at the end of a note puts its heads in
parentheses and gives it no syllable (a chord to recite the following text on), «'» after an
eighth keeps it from being beamed to the next (a system break between them), «=» beams it to
the next even past a pair (eighths are otherwise beamed in pairs: «e4:8 f4:8= g4:8= a4:8»
is one beam of four). A line may begin with «/» (a new
system, as in the source) or «//» (a new page); «^» after a note a fermata; «[Песнь 3-я]» before the notes is a heading.
«|.» (anywhere in the line) gives the measure a final bar, «||» a double bar; «|:» before
the notes (after a heading) starts a repeat, «:|3» (anywhere, after a space) ends it, sung 3
times (2 without the number).
LYRICS is the text, syllables separated by «-» within a word and spaces
between words: one syllable per note of the soprano, a slurred group counting
as one note (a slur may cross bar lines: «(» in one measure, «)» in a later one;
«~» on a measure's last note ties it to the next measure's first); «_» joins two words sung on one note («к_Те-бе»). «@» after a
voice's letter («A@: …») puts that measure's text on that voice instead (where
the soprano rests or has other words); with several marked voices each takes
its syllables in turn, S A T B, and the text lists them in that order;
«@^» puts the voice's text above the staff (a voice with its own words, as the
source prints them).
"""
import argparse, glob, importlib.util, os, re, subprocess, sys, tempfile
from fractions import Fraction as F

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(ROOT, "transcription", "scan")   # the note texts: NAME.py
sys.path.insert(0, os.path.join(ROOT, "tools", "transcribe-pdf"))

ORDER = "CDEFGAB"
FLAT_ORDER = "BEADGCF"


# ---------------------------------------------------------------- reading

def staff_lines(img):
    import numpy as np
    h, w = img.shape
    dark = img[:, w // 8: w * 7 // 8].mean(axis=1)
    rows = np.where(dark > 0.4)[0]   # (0.6 missed faint or skewed staves in the 1914 Court Obikhod)
    lines = []
    for y in rows:
        if lines and y - lines[-1][-1] <= 3:
            lines[-1].append(y)
        else:
            lines.append([y])
    lines = [(sum(l) / len(l), len(l)) for l in lines if len(l) < 10]   # not a page edge
    # five lines at an even spacing make a staff
    out, i = [], 0
    while i + 5 <= len(lines):
        ys = [y for y, _ in lines[i:i + 5]]
        gaps = [b - a for a, b in zip(ys, ys[1:])]
        if max(gaps) - min(gaps) < 7 and min(gaps) > 10:   # (4 lost skewed staves in the 1914 Court Obikhod)
            out += lines[i:i + 5]
            i += 5
        else:
            i += 1
    return out


def pitch_name(staff_top, y, sp, clef):
    letter, octave = ("F", 5) if clef == "G" else ("A", 3)
    i = ORDER.index(letter) + 7 * octave - round((y - staff_top) / (sp / 2))
    return ORDER[i % 7] + str(i // 7)


def read_system(img, nolines, holes, tre, bas, sp, x_start):
    """heads [(x, y, staff, kind, up, down, pitch)] and bar xs of one system."""
    import numpy as np
    from scipy import ndimage
    h, w = img.shape
    heads = []
    # filled heads: an ellipse of 1.1 x 0.75 spaces almost all black
    ry, rx = int(sp * 0.36), int(sp * 0.52)
    yy, xx = np.mgrid[-ry:ry + 1, -rx:rx + 1]
    ker = ((yy / ry) ** 2 + (xx / rx) ** 2 <= 1).astype(float)
    ker /= ker.sum()
    for st, (staff, clef) in enumerate(((tre, "G"), (bas, "F"))):
        y0, y1 = int(staff[0] - 3.6 * sp), int(staff[4] + 3.6 * sp)
        # thin horizontal strokes (ledger lines, slurs, the rest of the staff lines) out: a
        # ledger line under a head otherwise makes one head look like two a third apart
        band = ndimage.binary_opening(nolines[y0:y1], structure=np.ones((max(3, int(0.4 * sp)), 1))).astype(float)
        dens = ndimage.convolve(band, ker, mode="constant")
        # the places dense enough, one head each (its centre)
        peak = (dens >= ndimage.maximum_filter(dens, size=(int(sp * 0.7), int(sp * 0.7))) - 1e-9) & (dens > 0.85)
        lab, n = ndimage.label(ndimage.binary_dilation(peak, iterations=2))
        for k, sl in enumerate(ndimage.find_objects(lab), 1):
            pk = peak[sl] & (lab[sl] == k)
            ys_, xs_ = np.nonzero(pk)
            x = sl[1].start + xs_.mean()
            if x < x_start:
                continue
            ya, yb = sl[0].start + ys_.min(), sl[0].start + ys_.max()
            if yb - ya >= 1.1 * sp:
                # two heads touching, one above the other (a third, or a
                # fourth): the plateau of a single head is 0.5-0.7 spaces high,
                # of a pair the distance between their centres plus that
                gap = max(1, round((yb - ya - 0.6 * sp) / (sp / 2))) * sp / 2
                mid, half = (ya + yb) / 2 + y0, gap / 2
                heads.append([x, mid - half, st, "filled"])
                heads.append([x, mid + half, st, "filled"])
            else:
                heads.append([x, (ya + yb) / 2 + y0, st, "filled"])
        # hollow heads: the holes of a head's size
        lab, n = ndimage.label(holes[y0:y1])
        for k, sl in enumerate(ndimage.find_objects(lab), 1):
            hh, ww = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
            area = (lab[sl] == k).sum()
            if 0.5 * sp <= ww <= 1.3 * sp and 0.2 * sp <= hh <= 0.8 * sp and ww >= 1.2 * hh \
                    and area >= 0.1 * sp * sp:
                cy, cx = ndimage.center_of_mass(lab[sl] == k)
                x, y = sl[1].start + cx, sl[0].start + cy + y0
                if x >= x_start:
                    heads.append([x, y, st, "hollow"])
    # a hollow head on a line is two holes: join them
    out = [hd for hd in heads if hd[3] == "filled"]
    hollow = []
    for hd in sorted((hd for hd in heads if hd[3] == "hollow"), key=lambda h: (h[2], h[0], h[1])):
        near = next((o for o in hollow if o[2] == hd[2] and abs(o[0] - hd[0]) < 0.5 * sp
                     and abs(o[1] - hd[1]) < 0.6 * sp), None)
        if near:
            near[0], near[1] = (near[0] + hd[0]) / 2, (near[1] + hd[1]) / 2
        else:
            hollow.append(hd)
    out += hollow
    res = []
    for x, y, st, kind in out:
        staff, clef = (tre, "G") if st == 0 else (bas, "F")
        x, y = int(round(x)), int(round(y))
        def run(col, ys):
            # black from the head on (a gap of a pixel or two allowed)
            n = gap = 0
            for yy_ in ys:
                if 0 <= yy_ < h and (nolines[yy_, max(col - 1, 0):col + 2].any()):
                    n += 1 + gap
                    gap = 0
                else:
                    gap += 1
                    if gap > 3:
                        break
            return n
        up = max(run(x + dx, range(y - int(0.2 * sp), y - int(4 * sp), -1)) for dx in
                 range(int(0.4 * sp), int(0.75 * sp))) >= 2.5 * sp
        down = max(run(x - dx, range(y + int(0.2 * sp), y + int(4 * sp))) for dx in
                   range(int(0.4 * sp), int(0.75 * sp))) >= 2.5 * sp
        if st == 0 and y > staff[4] + 1.6 * sp:
            continue   # below B3 on the treble staff: the words
        res.append(dict(x=x, y=y, st=st, kind=kind, up=up, down=down,
                        p=pitch_name(staff[0], y, (staff[4] - staff[0]) / 4, clef)))   # this staff's own spacing
    # bar lines: black through the whole treble staff (here they don't go on
    # into the bass staff), away from the heads (not a stem)
    full = img[int(tre[0]) + 1:int(tre[4])].mean(axis=0) > 0.9
    bars = []
    for x in np.where(full)[0]:
        if x < x_start - 2 * sp or any(abs(x - r["x"]) < 1.0 * sp for r in res if r["st"] == 0):
            continue
        if bars and x - bars[-1] <= sp * 0.6:
            continue
        bars.append(int(x))
    return res, bars


def read_pdf(pdf, overlay=None, flats=0):
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy import ndimage
    systems = []
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", "300", "-gray", "-png", pdf, f"{tmp}/p"], check=True)
        for f in sorted(glob.glob(f"{tmp}/p-*.png")):
            subprocess.run(["magick", f, "-deskew", "40%", "-background", "white", "-flatten", f], check=True)
            pil = Image.open(f).convert("L")
            img = (np.asarray(pil) < 140)
            ls = staff_lines(img)
            ys = [y for y, _ in ls]
            staves = [ys[i:i + 5] for i in range(0, len(ys) - len(ys) % 5, 5)]
            if not staves:
                continue
            sp = (staves[0][4] - staves[0][0]) / 4
            # take the staff lines out where nothing crosses them
            nolines = img.copy()
            t = int(sp * 0.25)
            for y, th in ls:
                a, b = int(y - th / 2 - 1), int(y + th / 2 + 1)
                keep = img[a - t] | img[b + t]
                nolines[a:b + 1, :] &= keep
            holes = ndimage.binary_fill_holes(img) & ~img
            page = int(re.search(r"-(\d+)\.png", f).group(1))
            for k in range(0, len(staves) - 1, 2):
                tre, bas = staves[k], staves[k + 1]
                # the first head is after the clef and key: 5 spaces on
                row = img[int(tre[0]):int(tre[4])].mean(axis=0)
                left = int(np.argmax(row > 0.9))
                # (and two spaces more for each sharp or flat of the key)
                heads, bars = read_system(img, nolines, holes, tre, bas, sp,
                                          left + int((4.5 + 2 * abs(flats)) * sp))
                systems.append(dict(page=page, n=k // 2 + 1, heads=heads, bars=bars, sp=sp))
                if overlay:
                    rgb = pil.convert("RGB")
                    d = ImageDraw.Draw(rgb)
                    for hd in heads:
                        v = voice_of(hd, heads, sp)
                        for vv in v:
                            col = {"S": (230, 0, 0), "A": (255, 140, 0), "T": (0, 90, 255), "B": (0, 170, 0)}[vv]
                            off = 0 if vv in "SA" and len(v) == 1 or vv == v[0] else 14
                            d.text((hd["x"] + 18 + off * 3, hd["y"] - 8), f"{vv}{hd['p']}{'' if hd['kind'] == 'filled' else 'o'}", fill=col)
                        d.ellipse([hd["x"] - 4, hd["y"] - 4, hd["x"] + 4, hd["y"] + 4], outline=(255, 0, 255))
                    for x in bars:
                        d.line([(x, tre[0] - 30), (x, tre[0] - 5)], fill=(255, 0, 255), width=4)
                    top, bot = int(tre[0] - 4.5 * sp), int(bas[4] + 4.5 * sp)
                    w = rgb.width
                    for half, (x0, x1) in enumerate(((0, w // 2 + 120), (w // 2 - 120, w))):
                        rgb.crop((x0, top, x1, bot)).save(f"{overlay}/s{page}-{k // 2 + 1}{'ab'[half]}.png")
    return systems


def voice_of(hd, heads, sp):
    upper, lower = ("S", "A") if hd["st"] == 0 else ("T", "B")
    # two (or more) heads in one column of a staff: the top one is the upper
    # voice's, the bottom one the lower's, whatever stems they seem to have
    col = [o for o in heads if o["st"] == hd["st"] and abs(o["x"] - hd["x"]) < 0.8 * sp]
    if len(col) >= 2:
        ys = [o["y"] for o in col]
        if hd["y"] <= min(ys):
            return [upper]
        if hd["y"] >= max(ys):
            return [lower]
        return []
    v = []
    if hd["up"]:
        v.append(upper)
    if hd["down"]:
        v.append(lower)
    if not v:   # a whole note: the top of its column is the upper voice
        col = [o for o in heads if o["st"] == hd["st"] and abs(o["x"] - hd["x"]) < 0.8 * sp]
        v.append(upper if hd["y"] <= min(o["y"] for o in col) else lower)
    return v


def to_text(systems, flats):
    out = []
    for sy in systems:
        sp = sy["sp"]
        edges = [b for b in sy["bars"]] + [10 ** 9]
        meas = [[] for _ in edges]
        for hd in sy["heads"]:
            m = sum(hd["x"] > b for b in edges[:-1])
            meas[m].append(hd)
        first = True
        for hs in meas:
            if not hs:
                continue
            parts = []
            for vv in "SATB":
                cols = []
                for hd in sorted(hs, key=lambda h: h["x"]):
                    if vv not in voice_of(hd, hs, sp):
                        continue
                    if cols and abs(cols[-1][0]["x"] - hd["x"]) < 0.8 * sp:
                        cols[-1].append(hd)
                    else:
                        cols.append([hd])
                toks = []
                for c in cols:
                    c.sort(key=lambda h: -h["y"])
                    dur = ":1" if c[0]["kind"] == "hollow" and not (c[0]["up"] or c[0]["down"]) else \
                        ":2" if c[0]["kind"] == "hollow" else ""
                    toks.append("+".join(h["p"].lower() for h in c) + dur)
                parts.append(f"{vv}: " + " ".join(toks))
            out.append(("/ " if first else "") + " | ".join(parts) + f"   # p{sy['page']} s{sy['n']}")
            first = False
    return "\n".join(out)


# ---------------------------------------------------------------- building

TOKEN = re.compile(r"(\()?(r|[a-g][#nb]?\d(?:\+[a-g][#nb]?\d)*)(?::(\d|b)(\.)?)?(~)?(\^)?(\))?(\*)?(')?(=)?")


def parse_voice(s, flats):
    """[{p: [(letter, alter, octave, shown)], dur, slur_start, slur_end, tie, fermata}]"""
    keyed = set(FLAT_ORDER[:flats] if flats >= 0 else FLAT_ORDER[::-1][:-flats])   # negative: sharps
    evs = []
    for tok in s.split():
        m = TOKEN.fullmatch(tok)
        if not m:
            raise SystemExit(f"bad token {tok!r} in {s!r}")
        ps = []
        for h in ([] if m.group(2) == "r" else m.group(2).split("+")):
            letter, acc, octave = h[0].upper(), h[1:-1], int(h[-1])
            alter = {"#": 1, "n": 0, "b": -1}[acc] if acc else ((-1 if flats >= 0 else 1) if letter in keyed else 0)
            ps.append((letter, alter, octave, bool(acc)))
        dur = F(2) if m.group(3) == "b" else F(1, int(m.group(3) or 4))
        evs.append(dict(p=ps, dur=dur * F(3, 2) if m.group(4) else dur, dot=bool(m.group(4)),
                        slur_start=bool(m.group(1)), slur_end=bool(m.group(7)), tie=bool(m.group(5)),
                        fermata=bool(m.group(6)), unsung=bool(m.group(8)), nobeam=bool(m.group(9)), beam_on=bool(m.group(10))))
    return evs


def carry_accidentals(ev):
    """An accidental holds to the bar line, for its staff position, in both voices of the staff."""
    for st in (0, 1):
        heads = []
        for v in (0, 1):
            t = F(0)
            for i, e in ev.get((st, v), []):
                heads += [(t, k, e) for k in range(len(e["p"]))]
                t += e["dur"]
        held = {}
        for t, k, e in sorted(heads, key=lambda h: h[0]):
            letter, alter, octave, shown = e["p"][k]
            if shown:
                held[(letter, octave)] = alter
            elif (letter, octave) in held:
                e["p"][k] = (letter, held[(letter, octave)], octave, False)


def build(mod):
    lines = [re.split(r"\s#\s", l + " ")[0].rstrip() for l in mod.MEASURES.strip().splitlines()]   # «#» alone starts a comment
    lines = [l for l in lines if l.strip()]
    sylls = []
    for word in mod.LYRICS.split():
        parts = word.split("-")
        for i, p in enumerate(parts):
            if p:
                sylls.append(dict(t=p.replace("_", "\u00a0"), hy=i < len(parts) - 1))
    ms, si = [], 0
    in_slur, prev_hy = {}, {}   # per voice
    open_slur, open_tie = {}, {}   # per voice: carried over the bar line
    for n, line in enumerate(lines, 1):
        newsys, newpage = line.startswith("/"), line.startswith("//")
        line = line.lstrip("/ ").strip()
        bar, repeat_end = None, None
        rm = re.search(r"\s*(?<!\S):\|(\d*)(?=\s|$)", line)
        if rm:
            repeat_end, line = int(rm.group(1) or 2), line[:rm.start()] + line[rm.end():]
        if re.search(r"\|\.(\s|$)", line):
            bar, line = "light-heavy", re.sub(r"\s*\|\.(?=\s|$)", "", line)
        elif re.search(r"\|\|(\s|$)", line):
            bar, line = "light-light", re.sub(r"\s*\|\|(?=\s|$)", "", line)
        heading = None
        hm = re.match(r"\[([^\]]+)\]\s*", line)
        if hm:
            heading, line = hm.group(1), line[hm.end():]
        repeat_start = line.startswith("|:")
        line = line[2:].lstrip() if repeat_start else line
        ev, curves, sung, above_v = {}, [], [], set()
        for part in line.split("|"):
            vv, s = part.split(":", 1)
            vv = vv.strip()
            if vv.endswith("^"):
                vv = vv[:-1]
                above_v.add(vv.rstrip("@"))
            if vv.endswith("@"):
                vv = vv[:-1]
                sung.append({"S": (0, 0), "A": (0, 1), "T": (1, 0), "B": (1, 1)}[vv])
            st, v = {"S": (0, 0), "A": (0, 1), "T": (1, 0), "B": (1, 1)}[vv]
            evs = parse_voice(s, mod.KEY)
            ev[(st, v)] = [(i, dict(e, x=0)) for i, e in enumerate(evs)]
        if getattr(mod, "CARRY_ACCIDENTALS", False):
            carry_accidentals(ev)
        lens = {k: sum(e["dur"] for _, e in es) for k, es in ev.items()}
        if len(set(lens.values())) > 1:
            print(f"m{n}: voices of unequal length: " + ", ".join(
                f"{'SATB'[k[0] * 2 + k[1]]} {float(l) * 4:g}" for k, l in sorted(lens.items())), file=sys.stderr)
        lyr_v = {}
        for sv in sorted(sung) or [(0, 0)]:
            lyr = lyr_v[sv] = {}
            for i, e in ev[sv]:
                if not e["p"] or e["unsung"]:
                    continue
                if not in_slur.get(sv):
                    if si >= len(sylls):
                        raise SystemExit(f"m{n}: more sung notes than syllables")
                    s = dict(sylls[si])
                    if e["slur_start"] and s["hy"] and getattr(mod, "MELISMA_LINES", True):
                        s["hy"] = False   # held inside a word: an extender line, the word ended here
                    s["syllabic"] = {(False, False): "single", (False, True): "begin",
                                     (True, True): "middle", (True, False): "end"}[(prev_hy.get(sv, False), s["hy"])]
                    prev_hy[sv] = s["hy"]
                    s["mel"] = e["slur_start"] and not s["hy"]
                    if "SATB"[sv[0] * 2 + sv[1]] in above_v:
                        s["above"] = True
                    lyr[i] = s
                    si += 1
                if e["slur_start"]:
                    in_slur[sv] = True
                if e["slur_end"]:
                    in_slur[sv] = False
        lyr = lyr_v.get((0, 0), {})
        for (st, v), es in ev.items():
            # a slur open at the bar line, or a tie on a measure's last note, goes on into the
            # next measure: its start and stop are written in their own measures (None: elsewhere)
            start = None
            sounding = [i for i, e in es if e["p"]]
            if open_tie.pop((st, v), False) and sounding:
                curves.append((st, v, None, sounding[0], "tie"))
            for i, e in es:
                if e["slur_start"]:
                    start = i
                if e["slur_end"] and start is not None:
                    curves.append((st, v, start, i, "slur"))
                    start = None
                elif e["slur_end"] and open_slur.pop((st, v), False):
                    curves.append((st, v, None, i, "slur"))
                if e["tie"]:
                    if sounding and i == sounding[-1]:
                        curves.append((st, v, i, None, "tie"))
                        open_tie[(st, v)] = True
                    else:
                        curves.append((st, v, i, i + 1, "tie"))
            if start is not None:
                curves.append((st, v, start, None, "slur"))
                open_slur[(st, v)] = True
        above = [(-1, 0, heading, "Bold")] if heading else []
        extra = dict(lyr_v=lyr_v) if sung else {}
        ms.append(dict(ev=ev, bar=bar, newsys=newsys and n > 1, newpage=newpage and n > 1, sys=0, lyr=lyr, above=above, **extra,
                       curves=curves, fifths=-mod.KEY, repeat_start=repeat_start, repeat_end=repeat_end))
    if si != len(sylls):
        raise SystemExit(f"{len(sylls) - si} syllables left over: {' '.join(s['t'] for s in sylls[si:si + 8])} …")
    return ms


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--read", metavar="PDF")
    ap.add_argument("--key", type=int, default=0, help="flats in the key (for --read)")
    ap.add_argument("--overlay", metavar="DIR")
    ap.add_argument("--show", action="store_true", help="check the module and print the measure count only")
    ap.add_argument("name", nargs="?")
    args = ap.parse_args()
    if args.read:
        print(to_text(read_pdf(args.read, args.overlay, args.key), args.key))
        return
    spec = importlib.util.spec_from_file_location(args.name, os.path.join(DATA, args.name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    ms = build(mod)
    if args.show:
        print(f"{args.name}: {len(ms)} measures")
        return
    import satb_pdf
    cfg = dict(title=mod.TITLE, subtitle=mod.SUBTITLE, composer=mod.COMPOSER, style_from=mod.STYLE_FROM,
               frames=getattr(mod, "FRAMES", {}), titles=getattr(mod, "TITLES", {}),
               sections=getattr(mod, "SECTIONS", ()),
               bracket=getattr(mod, "BRACKET", False))
    satb_pdf.write_score(satb_pdf.musicxml(ms, cfg), cfg, os.path.join(ROOT, mod.OUT))
    if getattr(mod, "METER", None):
        visible_meter(os.path.join(ROOT, mod.OUT), *mod.METER)
    print(f"{args.name}: {len(ms)} measures -> {mod.OUT}")


def visible_meter(path, n, d, subtype=0):
    """The score's time signatures, hidden ones for every change of measure length
    (mscz-add-hidden-timesig.py), made a metered score's: the first a visible n/d (subtype
    1: drawn «C», 2: «¢»), its measure, if shorter, an upbeat (irregular: out of the measure
    count); later ones that only bring back n/d left out."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    from mscz import Mscz
    ts = re.compile(r"<TimeSig>\n<visible>0</visible>\n<showCourtesySig>0</showCourtesySig>\n"
                    r"<sigN>(\d+)</sigN>\n<sigD>(\d+)</sigD>\n</TimeSig>\n")

    def staff(chunk):
        first, prev = True, (str(n), str(d))

        def measure(m):
            nonlocal first, prev
            head, body = m.group(1), m.group(2)
            if first:
                first = False
                sym = f"<subtype>{subtype}</subtype>\n" if subtype else ""
                body = ts.sub(f"<TimeSig>\n{sym}<sigN>{n}</sigN>\n<sigD>{d}</sigD>\n</TimeSig>\n", body, count=1)
                ln = re.search(r'len="(\d+)/(\d+)"', head)
                if ln and F(int(ln.group(1)), int(ln.group(2))) < F(n, d):
                    body = re.sub(r"^(\n\s*<eid>[^<]*</eid>)?", lambda e: (e.group(0) or "") + "\n<irregular>1</irregular>",
                                  body, count=1)
                return head + body
            t = ts.search(body)
            if t and t.groups() == prev:
                body = body[:t.start()] + body[t.end():]
            elif t:
                prev = t.groups()
            return head + body

        return re.sub(r"(<Measure[^>]*>)(.*?</Measure>)", measure, chunk, flags=re.S)

    score = Mscz(path)
    score.set_text("<Staff id=".join(staff(c) for c in score.text().split("<Staff id=")))
    score.write(path)


if __name__ == "__main__":
    main()
