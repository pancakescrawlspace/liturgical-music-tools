#!/usr/bin/env python3
"""Transcribe a four-part score (S A on a treble staff, T B on a bass staff, the
lyrics between them) from a Sibelius or Finale vector PDF (Opus or Maestro font) into a
MuseScore score, laid out as the two-staff scores here (Women, Men; two voices
a staff, the lyrics on the soprano).

usage: tools/transcribe-pdf/satb_pdf.py [--show] NAME

NAME.json in transcription/pdf/ has: pdf (relative to the repository
root), out (the .mscz to write, relative to the root), title, subtitle,
composer (lines separated by <br/>), style_from (a score whose style is used),
pages (the pages to read; default all), systems (read only the first so many),
above (a regular expression: the texts above a system that become staff texts;
default the headings «Песнь …», «Припев …» and «rit.»), headings ({text as printed: staff
text}), lyric_font (part of the lyric font's name; default ForKostika),
fix ([staff, voice, measure, note, new pitch or duration], 1-based: a correction
of the reading), bracket (true: a bracket before the two staves, as in the
source), meter ([n, d] or [n, d, "cut"]: the source's visible time signature,
«¢» for "cut", instead of the hidden ones of free meter), tempo ([beat, bpm]: a
hidden tempo marking, mscz-set-tempo.py). The steps: the PDF is read, the voices are checked measure by
measure (each voice the same length), MusicXML is written and imported with
the style, the title frame is filled in and mscz-add-hidden-timesig.py adds the
hidden time signatures. Then: tools/rebuild-score.py on the output.

How the page is read:
- staves are five long horizontal lines, two to a system; the noteheads, clefs
  and accidentals are Opus glyphs, stems and bar lines stroked lines, beams
  filled quadrilaterals, slurs and ties curved shapes;
- a head belongs to the upper voice of its staff (S, T) when its stem goes up,
  to the lower (A, B) when it goes down, to both when it has both stems; a
  stemless (whole) head is shared when alone in its column, otherwise the top
  head is the upper voice's and the rest the lower voice's;
- a stem whose free end touches a beam makes an eighth; a dot right of a head,
  in its column and at most 0.8 space higher or lower, makes it dotted;
- a quarter or half rest («Œ» «Ó») alone in its column rests both voices of its
  staff, beside a note of one voice the other; a fermata «U» goes to the upper
  voice's note or rest nearest under it, «u» to the lower voice's (written below);
- an accidental holds to the bar line, for its staff position, in both voices
  of the staff; the key signature is the accidentals before the first head;
- a curve joins the notes nearest to its two ends in one voice: a tie when they
  have the same pitch and follow each other, a slur otherwise;
- the lyrics are the syllables of the lyric font between the staves, «-» glyphs
  between syllables of a word (in any font: Finale spaces several under a melisma); a «%» is the stress mark on the letter before it
  (a combining acute here); each syllable goes to the soprano note nearest to it.
"""
import argparse, json, os, re, subprocess, sys, tempfile, zipfile
from fractions import Fraction as F

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(ROOT, "transcription", "pdf")   # the note texts: NAME.json
sys.path.insert(0, HERE)
import pdf_trace

MSCORE = "/Applications/MuseScore 4.app/Contents/MacOS/mscore"
HEADS = {0xCF: F(1, 4), 0xFA: F(1, 2), 0x77: F(1)}   # Opus «œ» «˙» «w»: quarter, half, whole
ACC = {0x23: 1, 0x6E: 0, 0x62: -1}                     # «#» «n» «b»
CLEF = {0x26: "G", 0x3F: "F"}                          # «&» «?»
DOT = 0x2E                                             # «.» an augmentation dot
RESTS = {0xCE: F(1, 4), 0xEE: F(1, 2)}                 # «Œ» «Ó»: quarter, half rest
FERMATA = {0x55: 0, 0x75: 1}                           # «U» above a staff (upper voice), «u» below (lower)
LET = "CDEFGAB"
ACUTE = "́"


def code(g):
    """The Sonata/Opus character code: from the private-use area (F0xx), or, where the PDF maps the
    glyphs to Mac Roman characters (CID fonts of newer Sibelius and Finale: «œ» for 0xCF), back from those."""
    u = g["u"] or " "
    if ord(u[0]) >= 0xF000:
        return ord(u[0]) - 0xF000
    try:
        return u.encode("mac_roman")[0]
    except (UnicodeEncodeError, IndexError):
        return ord(u[0])


def is_music(g):
    # with or without a subset prefix; the "Std" (OpenType) names of newer Sibelius too
    return g["font"].split("+")[-1] in ("Opus", "OpusSpecial", "OpusStd", "OpusSpecialStd", "Maestro")


def is_lyric(g, lyric_font):
    return lyric_font in g["font"]


def read_page(pdf, page, lyric_font, above_re, log):
    shapes, glyphs, _ = pdf_trace.trace(pdf, page)
    lines = sorted({round((s["y0"] + s["y1"]) / 2, 2) for s in shapes
                    if s["x1"] - s["x0"] > 300 and s["y1"] - s["y0"] < 1})
    staves = [lines[i:i + 5] for i in range(0, len(lines) - len(lines) % 5, 5)]
    if len(lines) % 10:
        raise SystemExit(f"page {page}: {len(lines)} staff lines, not whole systems")
    sp = (staves[0][4] - staves[0][0]) / 4
    stems = [s for s in shapes if s["kind"] == "stro" and s["x1"] - s["x0"] < 1.5
             and 1.5 * sp < s["y1"] - s["y0"] < 8 * sp]   # Finale: up to 6.4 spaces through a chord
    beams = [s for s in shapes if s["kind"] == "fill" and s["ncurve"] == 0 and s["npts"] >= 4
             and 0.4 * sp < s["y1"] - s["y0"] < 1.6 * sp and s["x1"] - s["x0"] > 2 * sp]
    bars = [s for s in shapes if s["kind"] == "stro" and s["y1"] - s["y0"] > 10 * sp and s["x1"] - s["x0"] < 3]
    # a curve is drawn twice, outlined and filled: keep the stroked one
    curves = [s for s in shapes if s["kind"] == "stro" and s["ncurve"] and s["x1"] - s["x0"] > sp]
    systems = []
    for k in range(0, len(staves), 2):
        tr, bs = staves[k], staves[k + 1]
        top = tr[0] - 5 * sp
        bot = bs[4] + 5 * sp
        nxt = staves[k + 2][0] - 5 * sp if k + 2 < len(staves) else 1e9
        prv = staves[k - 1][4] + 5 * sp if k else -1e9
        sysg = [g for g in glyphs if max(top, (prv + tr[0]) / 2) < g["y"] < min(bot, (bs[4] + nxt) / 2)]
        systems.append(read_system(tr, bs, sp, sysg, stems, beams, bars, curves, lyric_font, page, log))
        # the text above the system (headings, tempo words)
        lo = staves[k - 1][4] if k else 0
        above = [g for g in glyphs if not is_music(g) and not is_lyric(g, lyric_font) and lo + 2 * sp < g["y"] < tr[0] - 0.5 * sp]
        systems[-1]["above"] = [t for t in text_runs(above) if re.match(above_re, t[2])]
    return systems


def text_runs(gs):
    """[(x, y, text, font)]: runs of glyphs on one baseline, words split at gaps."""
    out = []
    for g in sorted(gs, key=lambda g: (round(g["y"]), g["x"])):
        if out and abs(out[-1][1] - g["y"]) < 2 and g["x"] - out[-1][4] < 6:
            x, y, t, f, end = out[-1]
            gap = " " if g["x"] - end > 1.5 and not t.endswith(" ") else ""
            out[-1] = (x, y, t + gap + g["u"], f, g["x"] + g["adv"])
        else:
            out.append((g["x"], g["y"], g["u"], g["font"], g["x"] + g["adv"]))
    return [(x, y, re.sub(r"\s+", " ", t).strip(), f) for x, y, t, f, _ in out if t.strip()]


def read_system(tr, bs, sp, gs, stems, beams, bars, curves, lyric_font, page, log):
    ytop, ybot = tr[0] - 6 * sp, bs[4] + 6 * sp
    stems = [s for s in stems if ytop < s["y0"] < ybot]
    beams = [s for s in beams if ytop < s["y0"] < ybot]
    # a curve by the height of its ends: a slur arching high over the staff reaches past ytop
    curves = [s for s in curves if ytop < (s["y1"] if s["cy"] < (s["y0"] + s["y1"]) / 2 else s["y0"]) < ybot]
    staff = {0: tr, 1: bs}
    mus = [g for g in gs if is_music(g)]

    def staff_of(y):
        return 0 if abs(y - (tr[0] + tr[4]) / 2) < abs(y - (bs[0] + bs[4]) / 2) else 1
    clefs = {}
    for g in mus:
        if code(g) in CLEF:
            clefs[staff_of(g["y"])] = CLEF[code(g)]
    heads = [dict(x=g["x"], y=g["y"], w=g["adv"], dur=HEADS[code(g)], st=staff_of(g["y"]), up=[], down=[])
             for g in mus if code(g) in HEADS]
    first = {st: min(h["x"] for h in heads if h["st"] == st) for st in (0, 1)}
    # augmentation dots: in the column of heads nearest on the dot's left, to the head at most
    # 0.8 space higher or lower (a head on a line has its dot in the space above)
    for g in mus:
        if code(g) != DOT:
            continue
        left = [h for h in heads if h["st"] == staff_of(g["y"]) and 0 < g["x"] - h["x"] < 2.6 * sp]
        if not left:
            continue
        cx = max(h["x"] for h in left)
        col = [h for h in left if cx - h["x"] < 1.5 * sp and abs(g["y"] - h["y"]) < 0.8 * sp and not h.get("dot")]
        if col:
            h = min(col, key=lambda h: abs(g["y"] - h["y"]))
            h["dot"], h["dur"] = True, h["dur"] * F(3, 2)

    def step(st, y):
        return round((staff[st][4] + 0.24 - y) / (sp / 2))

    def pitch(st, s):
        base = {"G": 2 + 4 * 7, "F": 4 + 2 * 7}[clefs[st]]   # E4 or G2 on the bottom line
        d = base + s
        return LET[d % 7], d // 7
    key, accs = {}, []
    for g in mus:
        if code(g) in ACC:
            st = staff_of(g["y"])
            letter, _ = pitch(st, step(st, g["y"]))
            if g["x"] < first[st] - 1.5 * sp:
                key[(st, letter)] = ACC[code(g)]
            else:
                accs.append((g["x"], st, step(st, g["y"]), ACC[code(g)]))
    fifths = sum(key.get((0, l), 0) for l in LET)
    # stems to heads
    for s in stems:
        ln = s["y1"] - s["y0"]
        for h in heads:
            if h["dur"] == 1:
                continue
            # up: the stem on the head's right edge, its lower end at the head
            if abs(s["x0"] - (h["x"] + h["w"] - 1.5)) < 1.0 and -1.5 < h["y"] - s["y1"] < 1.5 + 0 * ln:
                h["up"].append(s)
            elif abs(s["x0"] - h["x"] + 0.24) < 1.0 and -1.5 < s["y0"] - h["y"] < 1.5:
                h["down"].append(s)
    # a second head on the same stem (a chord in one voice): on the stem's line, within its length
    for s in stems:
        owners = [h for h in heads if s in h["up"] or s in h["down"]]
        if not owners:
            continue
        upward = s in owners[0]["up"]
        for h in heads:
            if h in owners or h["dur"] == 1:
                continue
            on_line = abs(s["x0"] - (h["x"] + h["w"] - 1.5)) < 1.0 or abs(s["x0"] - h["x"] + 0.24) < 1.0
            if on_line and s["y0"] - 0.5 < h["y"] < s["y1"] + 0.5:
                (h["up"] if upward else h["down"]).append(s)

    def eighth(h):
        for s in h["up"] + h["down"]:
            end = s["y0"] if s in h["up"] else s["y1"]
            if any(b["x0"] - 1 < s["x0"] < b["x1"] + 1 and b["y0"] - 1 < end < b["y1"] + 1 for b in beams):
                return True
        return False
    # events per voice: (x, [steps], dur)
    ev = {(st, v): [] for st in (0, 1) for v in (0, 1)}
    for st in (0, 1):
        hs = [h for h in heads if h["st"] == st]
        groups = {}
        for h in hs:
            dur = F(1, 8) if h["dur"] == F(1, 4) and eighth(h) else h["dur"]
            if h["dur"] == 1:
                continue
            if not h["up"] and not h["down"]:
                log(f"p{page}: a head without a stem at x={h['x']:.1f}")
            for v, ss in ((0, h["up"]), (1, h["down"])):
                for s in ss:
                    groups.setdefault((v, id(s)), dict(x=[], s=[], dur=dur, dot=h.get("dot", False)))
                    groups[(v, id(s))]["x"].append(h["x"]); groups[(v, id(s))]["s"].append(step(st, h["y"]))
        for (v, _), g in groups.items():
            ev[(st, v)].append(dict(x=min(g["x"]), s=sorted(set(g["s"]), reverse=True), dur=g["dur"], dot=g["dot"]))
        # whole notes, by column
        wh = sorted((h for h in hs if h["dur"] == 1), key=lambda h: h["x"])
        cols = []
        for h in wh:
            if cols and abs(cols[-1][0]["x"] - h["x"]) < 2 * sp:   # a head a second off sits a head width aside
                cols[-1].append(h)
            else:
                cols.append([h])
        for col in cols:
            ss = sorted((step(st, h["y"]) for h in col), reverse=True)
            x = min(h["x"] for h in col)
            if len(ss) == 1:   # shared, unless the other voice has a stemmed note there
                for v in (0, 1):
                    if not any(abs(e["x"] - x) < 3 for e in ev[(st, v)]):
                        ev[(st, v)].append(dict(x=x, s=ss, dur=F(1)))
            else:
                ev[(st, 0)].append(dict(x=x, s=ss[:1], dur=F(1)))
                ev[(st, 1)].append(dict(x=x, s=ss[1:], dur=F(1)))
        # rests: one alone in its column rests both voices; beside a note of one voice, the other
        for g in mus:
            if code(g) not in RESTS or staff_of(g["y"]) != st:
                continue
            free = [v for v in (0, 1) if not any(abs(e["x"] - g["x"]) < 1.5 * sp for e in ev[(st, v)])]
            if not free:
                log(f"p{page}: a rest at x={g['x']:.1f} beside notes of both voices")
            for v in free:
                ev[(st, v)].append(dict(x=g["x"], s=[], dur=RESTS[code(g)], dot=False))
    # merge a voice's events at one x (a chord drawn with two stems), then sort
    for k in ev:
        out = []
        for e in sorted(ev[k], key=lambda e: e["x"]):
            if out and abs(out[-1]["x"] - e["x"]) < 1 and out[-1]["dur"] == e["dur"]:
                out[-1]["s"] = sorted(set(out[-1]["s"] + e["s"]), reverse=True)
            else:
                out.append(e)
        ev[k] = out
    # bar lines: after the first note's x
    bx = sorted({round(b["x0"], 1) for b in bars if tr[0] - 1 < b["y0"] < tr[0] + 1 and b["x0"] > min(first.values())})
    barlist = []
    for x in bx:
        thick = any(round(b["x0"], 1) == x and b["x1"] - b["x0"] > 1.5 for b in bars)
        if barlist and x - barlist[-1][0] < 5:
            barlist[-1] = (x, "light-heavy" if thick else "light-light")
        else:
            barlist.append((x, "light-heavy" if thick else "regular"))
    # pitches, with accidentals to the bar line
    for st in (0, 1):
        allev = sorted(((e["x"], v, e) for v in (0, 1) for e in ev[(st, v)]), key=lambda t: t[0])
        local, bar_i = {}, 0
        for x, v, e in allev:
            while bar_i < len(barlist) and barlist[bar_i][0] < x:
                local, bar_i = {}, bar_i + 1
            names = []
            for s in e["s"]:
                for ax, ast, astep, a in accs:
                    if ast == st and astep == s and 0 < x - ax < 2.5 * sp:
                        local[s] = a
                letter, octave = pitch(st, s)
                alt = local.get(s, key.get((st, letter), 0))
                names.append((letter, alt, octave, s in local and any(
                    ast == st and astep == s and 0 < x - ax < 2.5 * sp for ax, ast, astep, a in accs)))
            e["p"] = names
            e["bar"] = bar_i
    # fermatas: «U» on the upper voice's note or rest nearest below it, «u» on the lower voice's
    for g in mus:
        if code(g) in FERMATA:
            es = ev[(staff_of(g["y"]), FERMATA[code(g)])]
            if es:
                e = min(es, key=lambda e: abs(e["x"] - g["x"]))
                if abs(e["x"] - g["x"]) < 2 * sp:
                    e["fermata"] = "below" if FERMATA[code(g)] else True
    # curves: the two notes of one voice nearest to its ends
    ties_slurs = []
    for c in curves:
        up = c["cy"] < (c["y0"] + c["y1"]) / 2
        yend = c["y1"] if up else c["y0"]
        best = None
        for (st, v), es in ev.items():
            for i, a in enumerate(es):
                if not a["s"]:   # a rest
                    continue
                for j in range(i + 1, min(i + 6, len(es))):
                    b = es[j]
                    if not b["s"]:
                        continue
                    ya = min(staff[st][4] + 0.24 - s * sp / 2 for s in a["s"]) if up else max(staff[st][4] + 0.24 - s * sp / 2 for s in a["s"])
                    yb = min(staff[st][4] + 0.24 - s * sp / 2 for s in b["s"]) if up else max(staff[st][4] + 0.24 - s * sp / 2 for s in b["s"])
                    d = abs(a["x"] + 3.75 - c["x0"]) + abs(b["x"] + 3.75 - c["x1"]) + 0.5 * (abs(ya - yend) + abs(yb - yend))
                    if best is None or d < best[0]:
                        best = (d, st, v, i, j)
        if best is None or best[0] > 6 * sp:
            log(f"p{page}: a curve at x={c['x0']:.1f}-{c['x1']:.1f}, y={c['y0']:.1f} joins no notes")
            continue
        _, st, v, i, j = best
        a, b = ev[(st, v)][i], ev[(st, v)][j]
        tie = j == i + 1 and a["s"] == b["s"]
        ties_slurs.append((st, v, i, j, "tie" if tie else "slur"))
        if not tie:   # a slur over a whole note shared by both voices: on the upper voice only
            pass
    # lyrics
    lyr = sorted((g for g in gs if is_lyric(g, lyric_font) or (g["u"] == "-" and tr[4] < g["y"] < bs[0])),
                 key=lambda g: g["x"])
    lyr = [g for g in lyr if tr[4] < g["y"] < bs[0]]
    syls = []
    for g in lyr:
        if g["u"] == "-":   # a hyphen, in the lyric font or not (Finale: spaced ones under a melisma)
            if syls:
                syls[-1]["hy"] = True
            continue
        if syls and not syls[-1].get("hy") and g["x"] - syls[-1]["x1"] < 1.0:
            syls[-1]["t"] += g["u"]; syls[-1]["x1"] = g["x"] + g["adv"]
        elif syls and syls[-1].get("hy") is True and g["x"] - syls[-1]["x1"] < 1.0:
            syls[-1]["t"] += g["u"]; syls[-1]["x1"] = g["x"] + g["adv"]
        else:
            syls.append(dict(t=g["u"], x0=g["x"], x1=g["x"] + g["adv"], hy=False))
    for s in syls:
        s["t"] = s["t"].replace("%", ACUTE).replace(" ", " ").strip()
    return dict(ev=ev, curves=ties_slurs, syls=syls, bars=barlist, fifths=fifths, clefs=clefs, sp=sp)


def assign_lyrics(sy, log):
    sop = sy["ev"][(0, 0)]
    used = {}
    for s in sy["syls"]:
        cx = (s["x0"] + s["x1"]) / 2
        i = min((i for i in range(len(sop)) if sop[i]["s"]),   # notes, not rests
                key=lambda i: min(abs(sop[i]["x"] + 3.75 - cx), abs(sop[i]["x"] - s["x0"])))
        if i in used:
            log(f"two syllables on one soprano note: {used[i]['t']!r} {s['t']!r}")
        used[i] = s
    return used


def measures(systems, log):
    """[measure: {voice key: [events]}, bar style, system start, heading, syllables]"""
    out = []
    for k, sy in enumerate(systems):
        nb = len(sy["bars"])
        ends_with_bar = nb and all(e["bar"] < nb for es in sy["ev"].values() for e in es)
        lyr = assign_lyrics(sy, log)
        for m in range(nb + (0 if ends_with_bar else 1)):
            meas = {key: [(i, e) for i, e in enumerate(es) if e["bar"] == m] for key, es in sy["ev"].items()}
            if not any(meas.values()):
                continue
            bar = sy["bars"][m][1] if m < nb else None
            out.append(dict(ev=meas, bar=bar, newsys=m == 0 and k > 0, sys=k, lyr=lyr,
                            above=[t for t in sy["above"] if sum(b[0] < t[0] for b in sy["bars"]) == m],
                            curves=sy["curves"], fifths=sy["fifths"]))
    for n, m in enumerate(out, 1):
        lens = {key: sum(e["dur"] for _, e in es) for key, es in m["ev"].items()}
        if len(set(lens.values())) > 1:
            log(f"m{n} (system {m['sys'] + 1}): voices of unequal length: "
                + ", ".join(f"{'SATB'[st * 2 + v]} {float(l) * 4:g}" for (st, v), l in lens.items()))
    return out


TYPE = {F(1, 8): "eighth", F(1, 4): "quarter", F(1, 2): "half", F(1): "whole", F(2): "breve"}


def musicxml(ms, cfg):
    div = 2   # divisions per quarter
    parts = [("P1", "Women", 0, "G", 2), ("P2", "Men", 1, "F", 4)]
    # a bracket before the two staves, when the source has one (LilyPond: a StaffGroup)
    group = (('<part-group type="start" number="1"><group-symbol>bracket</group-symbol></part-group>',
              '<part-group type="stop" number="1"/>') if cfg.get("bracket") else ("", ""))
    X = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
         '"http://www.musicxml.org/dtds/partwise.dtd">',
         '<score-partwise version="4.0">', f"<work><work-title>{cfg['title']}</work-title></work>",
         '<part-list>' + group[0] + "".join(f'<score-part id="{p}"><part-name print-object="no">{n}</part-name></score-part>'
                                            for p, n, *_ in parts) + group[1] + '</part-list>']
    for pid, _, st, sign, line in parts:
        X.append(f'<part id="{pid}">')
        open_slur = {}
        for n, m in enumerate(ms, 1):
            X.append(f'<measure number="{n}">')
            if m.get("newpage"):
                X.append('<print new-page="yes"/>')
            elif m["newsys"]:
                X.append('<print new-system="yes"/>')
            if n == 1:
                X.append(f'<attributes><divisions>{div}</divisions><key><fifths>{m["fifths"]}</fifths></key>'
                         f'<clef><sign>{sign}</sign><line>{line}</line></clef></attributes>')
            if m.get("repeat_start"):
                X.append('<barline location="left"><bar-style>heavy-light</bar-style><repeat direction="forward"/></barline>')
            # a staff text goes before the soprano note under it (a heading: the first)
            texts = {}
            if st == 0:
                sop = m["ev"][(0, 0)]
                for x, y, t, font in m["above"]:
                    t = cfg.get("headings", {}).get(t, t)
                    style = ' font-weight="bold"' if "Bold" in font else ' font-style="italic"' if "Italic" in font else ""
                    at = next((i for i, e in sop if e["x"] > x - 4), sop[0][0])
                    texts.setdefault(at, []).append(f'<direction placement="above"><direction-type><words{style}>{t}</words>'
                                                    '</direction-type></direction>')
            total = None
            for v in (0, 1):
                es = m["ev"][(st, v)]
                if v == 1 and total:
                    X.append(f"<backup><duration>{total}</duration></backup>")
                total = 0
                eighths = [k for k, (i, e) in enumerate(es) if e["dur"] == F(1, 8)]
                # beam groups: consecutive eighths in pairs (1st with 2nd, 3rd with 4th ...); an
                # eighth marked «nobeam» ends its group, one marked «beam_on» joins the next to it
                # even past a pair (satb_scan.py's «'» and «=»)
                beam, size = {}, 0
                for k in eighths:
                    joins = (k + 1 in eighths and not es[k][1].get("nobeam")
                             and (es[k][1].get("beam_on") or size % 2 == 0))
                    if joins:
                        beam[k] = "continue" if size else "begin"
                        size += 1
                    else:
                        if size:
                            beam[k] = "end"
                        size = 0
                for k, (i, e) in enumerate(es):
                    d = int(e["dur"] * 4 * div)
                    total += d
                    rel = [(a, b, kind) for (cst, cv, a, b, kind) in m["curves"] if cst == st and cv == v]
                    if v == 0:
                        X += texts.get(i, [])
                    if not e["p"]:   # a rest
                        ferm = (f'<notations><fermata type="{"upright" if v == 0 else "inverted"}"/></notations>'
                                if e.get("fermata") else "")
                        kind = (f"<type>{TYPE[e['dur'] * 2 / 3]}</type><dot/>" if e["dur"] not in TYPE   # a dotted rest
                                else f"<type>{TYPE[e['dur']]}</type>")
                        X.append(f"<note><rest/><duration>{d}</duration><voice>{v + 1}</voice>{kind}{ferm}</note>")
                        continue
                    for c, (letter, alt, octave, shown) in enumerate(e["p"]):
                        X.append("<note>" + ("<chord/>" if c else ""))
                        X.append(f"<pitch><step>{letter}</step>" + (f"<alter>{alt}</alter>" if alt else "")
                                 + f"<octave>{octave}</octave></pitch>")
                        tie = "".join(f'<tie type="{t}"/>' for t, hit in
                                      (("stop", any(b == i and kd == "tie" for a, b, kd in rel)),
                                       ("start", any(a == i and kd == "tie" for a, b, kd in rel))) if hit)
                        X.append(f"<duration>{d}</duration>{tie}<voice>{v + 1}</voice>"
                                 + (f"<type>{TYPE[e['dur'] * 2 / 3]}</type><dot/>" if e.get("dot") else f"<type>{TYPE[e['dur']]}</type>")
                                 + (f"<accidental>{ {1: 'sharp', 0: 'natural', -1: 'flat'}[alt] }</accidental>" if shown else "")
                                 + f"<stem>{'up' if v == 0 else 'down'}</stem>"
                                 + ('<notehead parentheses="yes">normal</notehead>' if e.get("unsung") else ""))
                        if k in beam and not c:
                            X.append(f'<beam number="1">{beam[k]}</beam>')
                        nots = ([f'<fermata type="{"inverted" if e["fermata"] == "below" else "upright"}"/>']
                                if e.get("fermata") and not c else [])   # "below": a «u» in a PDF
                        for a, b, kd in rel:
                            if kd == "tie":
                                if a == i: nots.append('<tied type="start"/>')
                                if b == i: nots.append('<tied type="stop"/>')
                            elif not c:
                                # numbered by voice: two slurs open at once on a staff (one crossing
                                # a bar line) must not be taken for one
                                if a == i: nots.append(f'<slur type="start" number="{v + 1}"/>')
                                if b == i: nots.append(f'<slur type="stop" number="{v + 1}"/>')
                        if nots:
                            X.append("<notations>" + "".join(nots) + "</notations>")
                        if "lyr_v" in m:
                            if not c:
                                X += lyric(dict(lyr=m["lyr_v"].get((st, v), {})), i)
                        elif st == 0 and v == 0 and not c:
                            X += lyric(m, i)
                        X.append("</note>")
            if m.get("repeat_end"):
                X.append('<barline location="right"><bar-style>light-heavy</bar-style>'
                         f'<repeat direction="backward" times="{m["repeat_end"]}"/></barline>')
            elif m["bar"] and m["bar"] != "regular":
                X.append(f'<barline location="right"><bar-style>{m["bar"]}</bar-style></barline>')
            X.append("</measure>")
        X.append("</part>")
    X.append("</score-partwise>")
    return "\n".join(X)


ABOVE = "§^"   # marks a syllable printed above the staff (removed again by write_score)


def lyric(m, i):
    s = m["lyr"].get(i)
    if s is None:
        return []
    mark = ABOVE if s.get("above") else ""   # MuseScore drops placement="above": write_score sets it
    return [f'<lyric number="1"><syllabic>{s["syllabic"]}</syllabic><text>{mark}{s["t"]}</text>'
            + ('<extend type="start"/>' if s.get("mel") else "") + "</lyric>"]


def syllabics(systems):
    """syllabic per syllable, words running on across systems; a melisma when the next syllable is not on the next note.
    A melisma always gets an extender line, also inside a word: MuseScore draws the line only on
    a word's last syllable, so the word ends after the held syllable («sme ___ king») and its
    hyphen there goes. Notes tied to the one before don't make a melisma inside a word."""
    prev_hy = False
    for sy in systems:
        sop = sy["ev"][(0, 0)]
        tied = {j for st, v, i, j, kind in sy.get("curves", []) if (st, v) == (0, 0) and kind == "tie"}
        lyr = assign_lyrics(sy, lambda *a: None)
        idx = sorted(lyr)
        for n, i in enumerate(idx):
            s = lyr[i]
            nxt = idx[n + 1] if n + 1 < len(idx) else len(sop)
            more = [k for k in range(i + 1, nxt) if sop[k]["s"]]   # more notes, rests aside
            if s["hy"] and any(k not in tied for k in more):
                s["hy"] = False   # held inside a word: an extender line, the word ended here
            s["syllabic"] = {(False, False): "single", (False, True): "begin",
                             (True, True): "middle", (True, False): "end"}[(prev_hy, s["hy"])]
            prev_hy = s["hy"]
            s["mel"] = bool(more) and not s["hy"]
        sy["lyr_cache"] = lyr


def text_frames(s, frames, titles=None):
    """Text frames after measures of the first staff: {measure number: text}; titles, the
    same for a section's title (MuseScore's Title style, centered, as the score's own)."""
    from xml.sax.saxutils import escape
    staff = re.search(r'\n    <Staff id="1">.*?\n +</Staff>', s, re.S)   # the score's, not the part's
    body = staff.group(0)
    ends = [m.end() for m in re.finditer(r"</Measure>\n", body)]
    boxes = {}
    for n, text in frames.items():
        lines = text.strip().count("\n") + 1
        boxes[n] = (f"      <VBox>\n        <height>{2 + 2.6 * lines:g}</height>\n        <Text>\n          <style>frame</style>\n"
                    f"          <text>{escape(text.strip())}</text>\n          </Text>\n        </VBox>\n")
    for n, text in (titles or {}).items():
        boxes[n] = boxes.get(n, "") + (f"      <VBox>\n        <height>8</height>\n        <Text>\n          <style>title</style>\n"
                                       f"          <text>{escape(text.strip())}</text>\n          </Text>\n        </VBox>\n")
    for n in sorted(boxes, reverse=True):
        body = body[:ends[n - 1]] + boxes[n] + body[ends[n - 1]:]
    return s[:staff.start()] + body + s[staff.end():]


def section_breaks(s, sections):
    """A section break after each of these measures (numbers, of the first staff), where MuseScore
    writes it: at the start of the measure, in place of a line or page break there."""
    if not sections:
        return s
    staff = re.search(r'\n    <Staff id="1">.*?\n +</Staff>', s, re.S)   # the score's, not the part's
    body = staff.group(0)
    spans = [m.span() for m in re.finditer(r"<Measure\b[^>]*>.*?</Measure>", body, re.S)]
    for n in sorted(set(sections), reverse=True):
        a, b = spans[n - 1]
        m = body[a:b]
        if re.search(r"<subtype>(line|page)</subtype>", m):
            m = re.sub(r"<subtype>(line|page)</subtype>", "<subtype>section</subtype>", m, count=1)
        else:
            m = re.sub(r"^(<Measure\b[^>]*>\n(?:\s*<eid>[^<]*</eid>\n)?)",
                       lambda mm: mm.group(1) + "        <LayoutBreak>\n          <subtype>section</subtype>\n          </LayoutBreak>\n",
                       m, count=1)
        body = body[:a] + m + body[b:]
    return s[:staff.start()] + body + s[staff.end():]


def write_score(xml, cfg, out):
    """MusicXML -> out (.mscz) with the style of cfg["style_from"], the title frame and hidden time signatures."""
    with tempfile.TemporaryDirectory() as tmp:
        src, mscz = os.path.join(tmp, "score.musicxml"), os.path.join(tmp, "score.mscz")
        with open(src, "w", encoding="utf-8") as f:
            f.write(xml)
        style = os.path.join(tmp, "style.mss")
        with zipfile.ZipFile(os.path.join(ROOT, cfg["style_from"])) as z:
            with open(style, "wb") as f:
                f.write(z.read("score_style.mss"))
        subprocess.run([MSCORE, "-S", style, "-o", mscz, src], capture_output=True)
        if not os.path.exists(mscz) or not os.path.getsize(mscz):
            raise SystemExit("MuseScore wrote no score")
        with zipfile.ZipFile(mscz) as z:
            items = [(i, z.read(i.filename)) for i in z.infolist()]
        fixed = []
        for info, data in items:
            if info.filename.endswith(".mscx"):
                s = data.decode("utf-8")
                s = re.sub(r"(<style>title</style>\s*<text>)[^<]*(</text>)",
                           lambda mm: mm.group(1) + cfg["title"] + mm.group(2), s, count=1)
                tail = ""
                if cfg.get("subtitle"):
                    tail += f"\n        <Text>\n          <style>subtitle</style>\n          <text>{cfg['subtitle']}</text>\n          </Text>"
                if cfg.get("composer"):
                    tail += f"\n        <Text>\n          <style>composer</style>\n          <text>{cfg['composer']}</text>\n          </Text>"
                s = re.sub(r"(<style>title</style>\s*<text>[^<]*</text>\s*</Text>)", lambda mm: mm.group(1) + tail, s, count=1)
                s = text_frames(s, cfg.get("frames", {}), cfg.get("titles", {}))
                s = section_breaks(s, cfg.get("sections", ()))
                s = re.sub(r"(<Lyrics>)((?:(?!</Lyrics>).)*?<text>)" + re.escape(ABOVE), r"\1\n<placement>above</placement>\2", s, flags=re.S)
                s = s.replace("<longName>Women</longName>", "<longName></longName>").replace(
                    "<longName>Men</longName>", "<longName></longName>")
                data = s.encode("utf-8")
            fixed.append((info, data))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for info, data in fixed:
                z.writestr(info, data)
    subprocess.run([sys.executable, os.path.join(ROOT, "tools", "mscz-add-hidden-timesig.py"), out], check=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--show", action="store_true", help="print the reading, write nothing")
    ap.add_argument("name")
    args = ap.parse_args()
    with open(os.path.join(DATA, args.name + ".json"), encoding="utf-8") as f:
        cfg = json.load(f)
    log = lambda s: print(s, file=sys.stderr)
    pdf = os.path.join(ROOT, cfg["pdf"])
    systems = []
    for p in cfg.get("pages") or range(1, pdf_trace.pages(pdf) + 1):
        systems += read_page(pdf, p, cfg.get("lyric_font", "ForKostika"), cfg.get("above", "^(Песнь|Припев|rit)"), log)
    if cfg.get("systems"):
        systems = systems[:cfg["systems"]]
    syllabics(systems)
    ms = measures(systems, log)
    for m in ms:   # the syllables with their syllabic and melisma
        m["lyr"] = systems[m["sys"]]["lyr_cache"]
    for st, v, mn, nn, new in cfg.get("fix", []):
        e = ms[mn - 1]["ev"][(st - 1, v - 1)][nn - 1][1]
        e.update(new)
    if args.show:
        for n, m in enumerate(ms, 1):
            print(f"m{n} (system {m['sys'] + 1}, bar {m['bar']})" + "".join(f"  [{t}]" for _, _, t, _ in m["above"]))
            for (st, v), es in sorted(m["ev"].items()):
                print(f"  {'SATB'[st * 2 + v]}: " + " ".join(
                    ("+".join(f"{l}{ {1: '#', 0: '', -1: 'b'}[a] }{o}" for l, a, o, _ in e["p"]) or "r")
                    + f"/{int(1 / (e['dur'] * 2 / 3 if e.get('dot') else e['dur']))}" + ("." if e.get("dot") else "")
                    + ("^" if e.get("fermata") else "") for _, e in es))
            print("  lyrics: " + " ".join(m["lyr"][i]["t"] + ("-" if m["lyr"][i]["hy"] else "") + ("_" if m["lyr"][i].get("mel") else "")
                                          for i, _ in m["ev"][(0, 0)] if i in m["lyr"]))
        return
    out = os.path.join(ROOT, cfg["out"])
    write_score(musicxml(ms, cfg), cfg, out)
    if cfg.get("meter"):   # [n, d] or [n, d, "cut"]: the source's visible time signature
        sys.path.insert(0, os.path.join(ROOT, "tools", "transcribe-scan"))
        from satb_scan import visible_meter
        visible_meter(out, *cfg["meter"][:2], subtype={"cut": 2, "common": 1}.get((cfg["meter"] + [""])[2], 0))
    if cfg.get("tempo"):   # a hidden tempo marking, e.g. ["half", 120]
        subprocess.run([sys.executable, os.path.join(ROOT, "tools", "mscz-set-tempo.py"), out,
                        *map(str, cfg["tempo"])], check=True)
    print(f"{args.name}: {len(ms)} measures -> {cfg['out']}")


if __name__ == "__main__":
    main()
