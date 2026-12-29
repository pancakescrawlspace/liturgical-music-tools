"""Read the notes, slurs and syllables of a unison chant PDF, system by system.

Four engravings are read, all one staff per system, treble clef:
- azbyka.ru's numbered Znamenny series: notes drawn as shapes (no music
  font), measured in staff spaces;
- Finale (the Ascension set): noteheads, clef and dots as glyphs of a music
  font (Inkpen2, Maestro) at U+F000 + their MacRoman code, hyphens as text;
- Sibelius (azbyka.ru's Matins files): the same with the Opus fonts
  (OpusSpecial f and F: black and white heads), stems and bar lines as
  stroked lines;
- LilyPond: glyphs with their names (noteheads.s2 …); only the pitches are
  read this way (see ison_score.py for those scores).
The lyrics are the text below each staff, in whatever font (Church Slavonic
UCS fonts give Latin letters and digits for some letters and accents;
notes_musicxml.py converts them).
"""
import sys
from pdf_trace import pages, trace

STEP = "CDEFGAB"


def near(a, b, t):
    return abs(a - b) <= t


def classify(s, sp):
    """The kind of a drawn shape, from its size in staff spaces."""
    w, h = (s["x1"] - s["x0"]) / sp, (s["y1"] - s["y0"]) / sp
    if s["color"] not in ("0", None):   # the pitch marks (pomety), and red text's hyphens
        return "hyphen" if .5 < w < .7 and h < .2 else "red"
    if w > 50 and h < .2: return "staffline"
    if near(w, 1.37, .1) and near(h, 1.05, .1) and s["nsub"] == 1: return "filled"
    if near(w, 1.41, .1) and near(h, 1.08, .1) and s["nsub"] == 2: return "half"
    if near(w, 1.85, .12) and near(h, 1.08, .1) and s["nsub"] == 2: return "whole"
    # azbyka.ru's gradual (Matins 04) is drawn at other sizes: its own heads, clef and signs
    if near(w, 1.47, .06) and near(h, 1.24, .06) and s["nsub"] == 1: return "filled"
    if near(w, 1.63, .06) and near(h, 1.37, .06) and s["nsub"] == 2: return "half"
    if near(w, 1.98, .06) and near(h, 1.35, .06) and s["nsub"] == 2: return "whole"
    if near(w, 2.65, .1) and near(h, 7.62, .2): return "clef"
    if near(w, .88, .06) and near(h, 2.83, .1): return "flat"
    if near(w, .88, .06) and near(h, 4.48, .1): return "natural"
    if near(w, 2.45, .1) and near(h, 1.91, .1) and s["nsub"] == 2: return "fermata"
    if near(w, .58, .06) and near(h, .44, .06): return "dot"
    # a breve: a whole head between two short strokes, one shape (the Suprasl Ps 103, Vespers 02_2)
    if near(w, 2.77, .08) and near(h, 1.51, .08) and s["nsub"] == 7: return "breve"
    if w < .25 and near(h, 3.34, .4): return "stem"
    if w < .13 and (2.9 < h < 3.85 or 4.15 < h < 4.6): return "stem"   # a longer stem, to a beam
    if .5 < w < .8 and h < .2: return "hyphen"
    if 2 < w < 3.2 and h < .2: return "ledger"   # azbyka.ru 2.15, Finale 2.5-3
    if near(w, .38, .07) and near(h, .38, .07): return "dot"
    if near(w, 2.9, .15) and near(h, 7.5, .3): return "clef"
    if near(w, .93, .08) and near(h, 2.4, .12): return "flat"
    if near(w, .7, .06) and near(h, 2.73, .12) and s["ncurve"] == 0: return "natural"
    if near(w, 2.4, .15) and near(h, 1.51, .1) and s["nsub"] == 2: return "fermata"
    if near(w, 1.01, .06) and near(h, 2.67, .1) and s["ncurve"] > 4: return "flag"
    if near(w, 1.36, .08) and near(h, 4.04, .15) and s["nsub"] == 2: return "halfstem"   # head and stem in one
    if w < .7 and 3.9 < h < 4.6: return "barline"   # Sibelius: a stroked line, its width added
    if s["ncurve"] == 0 and s["npts"] <= 6 and w > 1 and h < 2.5 and s["kind"] == "fill": return "beam"
    if w > 1.6 and .5 < h < 8: return "slur"
    return "?"


def _mac(u):
    return bytes([ord(u) - 0xF000]).decode("mac_roman") if u and 0xF000 <= ord(u[0]) < 0xF100 else u


def _music_font(font):
    return "Inkpen" in font or "Maestro" in font or "Opus" in font


VOWELS = "аеёиоуыэюяѣѡѧіїєꙋaehijnswyz0‰AESZэtњHѓћ±"


def read(pdf, log=sys.stderr):
    """[{page, key, notes, slurs, syl, above, bar, repeat, slur_in, slur_out}] per system. A note has x,
    d (diatonic step, C4 = 28), dur (quarters), dot, acc (a flat), nat (a
    natural), ferm (a fermata); a slur is (first, last) note index; a
    syllable has t (text as printed), hyph (a hyphen follows) and note (its
    index); label is a red heading above the system («Лик а:») or None; slur_in and slur_out are the note where a slur from the
    previous system ends and where one into the next begins (or None);
    repeat is {start, end}: repeat signs at the line's ends; cue is red
    text in the lyric line that is not part of a syllable (a refrain to sing) or None; above is the text line printed above the staff that ends in «/»
    (a psalm verse whose first half is read, azbyka.ru) or None; bar is the
    bar line at the end ("light-light", "light-heavy" or None)."""
    systems = []
    for page in range(1, pages(pdf) + 1):
        shapes, glyphs, height = trace(pdf, page)
        lines = sorted({round((s["y0"] + s["y1"]) / 2, 1) for s in shapes
                        if s["x1"] - s["x0"] > 300 and s["y1"] - s["y0"] < 1})
        merged = []
        for y in lines:
            if not merged or y - merged[-1] > 2: merged.append(y)
        gaps = [b - a for a, b in zip(merged, merged[1:]) if b - a < 10]
        SP = sum(gaps) / len(gaps)
        by = {}
        for s in shapes:
            s["cls"] = classify(s, SP); s["xc"] = (s["x0"] + s["x1"]) / 2; s["yc"] = (s["y0"] + s["y1"]) / 2
            if s["cls"] == "halfstem":   # the head is where the curves are
                s["cls"], s["yc"] = "half", s["cy"]
            by.setdefault(s["cls"], []).append(s)
        # the dots of a repeat sign, next to its bar line
        for dt in by.get("dot", []):
            dt["repeat"] = any(near(dt["yc"], b["yc"], 1.2 * SP) and -1.2 * SP < b["x0"] - dt["x1"] < 1.2 * SP
                               for b in by.get("barline", []))
            dt["repeat_side"] = "end" if any(0 < b["x0"] - dt["x1"] < 1.2 * SP and near(dt["yc"], b["yc"], 1.2 * SP)
                                             for b in by.get("barline", [])) else "start"
        heads = {"œ": "filled", "˙": "half", "w": "whole"}
        for g in glyphs:
            if g["color"] != "0": continue
            u, fn = _mac(g["u"]), g["font"]
            box = lambda cls, x0, x1, xc, yc: by.setdefault(cls, []).append(
                dict(cls=cls, x0=x0, x1=x1, xc=xc, yc=yc, y0=yc - .5 * SP, y1=yc + .5 * SP))
            if _music_font(fn) and "Special" not in fn and u in heads:
                w = (1.6 if u == "w" else 1.18) * SP
                box(heads[u], g["x"], g["x"] + w, g["x"] + w / 2, g["y"])
            elif _music_font(fn) and "Special" not in fn and u == "&":
                box("clef", g["x"], g["x"] + 2.5 * SP, g["x"] + SP, g["y"] - SP)
            elif "OpusSpecial" in fn and u in ("f", "F"):   # Sibelius: heads without stems
                box("filled" if u == "f" else "half", g["x"], g["x"] + g["adv"], g["x"] + g["adv"] / 2, g["y"])
            elif "Opus" in fn and "Special" not in fn and u == "U":   # a fermata
                box("fermata", g["x"], g["x"] + g["adv"], g["x"] + g["adv"] / 2, g["y"])
            elif _music_font(fn) and "Special" not in fn and u in ("b", "n"):
                box("flat" if u == "b" else "natural", g["x"], g["x"] + .9 * SP, g["x"] + .45 * SP, g["y"])
            elif "Special" in fn and u == "™":   # Inkpen2Special's and OpusSpecial's augmentation dot
                box("dot", g["x"], g["x"] + .4 * SP, g["x"] + .2 * SP, g["y"])
            elif u == "-":   # a hyphen as text (Finale, Sibelius)
                box("hyphen", g["x"], g["x"] + g["adv"], g["x"] + g["adv"] / 2, g["y"] - .3 * SP)
            elif g.get("name"):   # LilyPond: noteheads.s0/s1/s2, clefs.G
                n = g["name"]
                if n in ("noteheads.s2", "noteheads.s1", "noteheads.s0"):
                    cls = {"s2": "filled", "s1": "half", "s0": "whole"}[n.split(".")[1]]
                    w = (1.6 if cls == "whole" else 1.18) * SP
                    box(cls, g["x"], g["x"] + w, g["x"] + w / 2, g["y"])
                elif n == "clefs.G":
                    box("clef", g["x"], g["x"] + 2.5 * SP, g["x"] + SP, g["y"] - SP)
                elif n == "accidentals.flat":
                    box("flat", g["x"], g["x"] + .9 * SP, g["x"] + .45 * SP, g["y"])
                elif n == "dots.dot":
                    box("dot", g["x"], g["x"] + .4 * SP, g["x"] + .2 * SP, g["y"])
        glyphs = [g for g in glyphs if not _music_font(g["font"]) and not g.get("name", "").startswith(
            ("noteheads", "clefs", "accidentals", "dots", "rests", "flags")) and g["u"] != "-"]
        for s in by.get("?", []):
            print(f"p{page} unknown shape {(s['x1']-s['x0'])/SP:.2f}x{(s['y1']-s['y0'])/SP:.2f}sp "
                  f"at {s['x0']:.0f},{s['y0']:.0f}", file=log)
        ys = []
        for y in sorted({round(s["yc"], 1) for s in by["staffline"]}):
            if not ys or y - ys[-1] > 2: ys.append(y)
        if len(ys) % 5:
            raise SystemExit(f"{pdf} p{page}: {len(ys)} staff lines, not a multiple of 5")
        staves = [ys[i:i + 5] for i in range(0, len(ys), 5)]
        verses = _verse_rows(glyphs, SP)
        # a line of lyrics can end in «/» too: the first text line under a staff is its lyrics
        text_ys = sorted({round(g["y"]) for g in glyphs if g["u"] and g["u"].strip()
                          and "Times" not in g["font"] and "VinerHand" not in g["font"]})
        for st in staves:
            first = next((y for y in text_ys if y > st[4]), None)
            verses = [v for v in verses if v["y"] != first]
        labels = _label_rows(glyphs, min(s["x0"] for s in by["staffline"]), SP)
        for k, st in enumerate(staves):
            prev = staves[k - 1][4] if k else 0
            above = [v for v in verses if prev < v["y"] < st[0]]
            nxt = min([staves[k + 1][0] if k + 1 < len(staves) else height]
                      + [v["y"] - SP for v in verses if v["y"] > st[4]])
            sy = _system(page, k, st, nxt, by, [g for g in glyphs if round(g["y"]) not in labels], log)
            sy["above"] = above[-1]["t"] if above else None
            lab = [t for y, t in sorted(labels.items()) if prev < y < st[0]]
            sy["label"] = lab[-1] if lab else None
            systems.append(sy)
    return systems


def _verse_rows(glyphs, sp):
    """The text lines that end in «/»: {y, t}, t with the black glyphs only
    (the red verse numbers left out), words split at gaps, not at spaces."""
    rows = {}
    for g in glyphs:
        if "Times" not in g["font"] and g["u"]:
            rows.setdefault(round(g["y"]), []).append(g)
    out = []
    for y, gs in sorted(rows.items()):
        gs = sorted(gs, key=lambda g: g["x"])
        if not "".join(g["u"] for g in gs).rstrip().endswith("/"):
            continue
        t, xe = "", None
        for g in gs:
            if g["color"] != "0" or not g["u"].strip():
                continue
            if xe is not None and g["adv"] >= .1 and g["x"] - xe > .4 * sp:
                t += " "
            t += g["u"]
            if g["adv"] >= .1: xe = g["x"] + g["adv"]
        out.append(dict(y=y, t=t))
    return out


def _label_rows(glyphs, left, sp):
    """{y: text} of the red lines that begin at the staff's left end: a choir
    or a refrain heading above the next system («Ли́къ а҃:», «Припѣ́въ:»)."""
    rows = {}
    for g in glyphs:
        if g["u"] and g["u"].strip() and "Times" not in g["font"] and "VinerHand" not in g["font"]:
            rows.setdefault(round(g["y"]), []).append(g)
    out = {}
    black = [g["y"] for gs in rows.values() for g in gs if g["color"] == "0"]
    for y, gs in rows.items():
        gs = sorted(gs, key=lambda g: g["x"])
        if any(abs(b - y) < 2 for b in black):   # red words in a black line («На і҃: Изведи…»)
            continue
        if all(g["color"] != "0" for g in gs) and gs[0]["x"] < left + 6 * sp and len(gs) >= 3 \
                and not "".join(g["u"] for g in gs).endswith("/"):
            t, xe = "", None
            for g in gs:
                if xe is not None and g["adv"] >= .1 and g["x"] - xe > .4 * sp: t += " "
                t += g["u"]
                if g["adv"] >= .1: xe = g["x"] + g["adv"]
            out[y] = t
    return out


def _system(page, k, st, nxt, by, glyphs, log):
    top, bot = st[0], st[4]
    sp = (bot - top) / 4
    inst = lambda s: top - 4 * sp < s["yc"] < bot + 4 * sp
    flats = [s for s in by.get("flat", []) if inst(s)]
    clefx = [c["x1"] for c in by.get("clef", []) if inst(c)][0]
    key = -len([f for f in flats if f["x0"] < clefx + 3 * sp])
    notes = []
    for hd in sorted((s for c in ("filled", "half", "whole", "breve") for s in by.get(c, []) if inst(s)),
                     key=lambda s: s["xc"]):
        d = 38 - round((hd["yc"] - top) / (sp / 2))   # 38: F5, the top line
        dur = {"filled": 1, "half": 2, "whole": 4, "breve": 8}[hd["cls"]]
        dot = any(near(dt["yc"], hd["yc"], sp * .6) and -.2 * sp < dt["x0"] - hd["x1"] < 1.5 * sp
                  and not dt.get("repeat") for dt in by.get("dot", []))
        acc = any(f["x0"] >= clefx + 3 * sp and 0 < hd["x0"] - f["x1"] < 1.6 * sp for f in flats)
        nat = any(inst(f) and near(f["yc"], hd["yc"], sp * .6) and 0 < hd["x0"] - f["x1"] < 1.6 * sp
                  for f in by.get("natural", []))
        ferm = any(inst(f) and near(f["xc"], hd["xc"], sp) for f in by.get("fermata", []))
        if dur == 1 and any(b["x0"] - .8 * sp <= hd["xc"] <= b["x1"] + .8 * sp and inst(b)
                            for b in by.get("beam", [])):
            dur = .5
        if dur == 1 and any(inst(f) and (abs(f["x0"] - hd["x1"]) < .4 * sp or abs(f["x0"] - hd["x0"]) < .4 * sp)
                            and abs(f["yc"] - hd["yc"]) < 4 * sp for f in by.get("flag", [])):
            dur = .5
        notes.append(dict(x=hd["xc"], d=d, dur=dur * (1.5 if dot else 1), dot=dot, acc=acc, nat=nat,
                          ferm=ferm))
    # slurs (azbyka.ru draws each three times): each end to the nearest note
    uniq = []
    for s in sorted((s for s in by.get("slur", []) if top - 5 * sp < s["yc"] < bot + 5 * sp),
                    key=lambda s: (s["x0"], s["y0"])):
        if not any(near(s["x0"], u["x0"], 1.5) and near(s["x1"], u["x1"], 1.5) for u in uniq):
            uniq.append(s)
    slurs, slur_in, slur_out = [], None, None
    for s in uniq:
        a = min(range(len(notes)), key=lambda i: abs(notes[i]["x"] - s["x0"]))
        b = min(range(len(notes)), key=lambda i: abs(notes[i]["x"] - s["x1"]))
        # a slur across the line break: it ends beyond the last note, or begins before the first
        if b == len(notes) - 1 and s["x1"] - notes[b]["x"] > 2 * sp and abs(notes[a]["x"] - s["x0"]) <= 2 * sp:
            slur_out = a; continue
        if a == 0 and notes[0]["x"] - s["x0"] > 2 * sp and abs(notes[b]["x"] - s["x1"]) <= 2 * sp:
            slur_in = b; continue
        if a >= b or max(abs(notes[a]["x"] - s["x0"]), abs(notes[b]["x"] - s["x1"])) > 2 * sp:
            print(f"p{page} st{k}: slur at x {s['x0']:.0f}-{s['x1']:.0f} left out (notes {a}-{b})", file=log)
            continue
        slurs.append((a, b))
    # syllables: the text glyphs below the staff, split at spaces, gaps, hyphens and punctuation
    band = lambda g: bot + sp < g["y"] < min(nxt - sp, bot + 12 * sp)
    gl = [g for g in glyphs if band(g) and "VinerHand" not in g["font"]   # the pitch marks, red or black
          and ("Times" not in g["font"] or g["size"] > 10)]
    first = min((g["y"] for g in gl if g["adv"] >= .1 and g["u"].strip()), default=0)
    below = sorted((g for g in gl if first + 1.5 * sp <= g["y"] < first + 4 * sp and g["color"] != "0"),
                   key=lambda g: g["x"])   # a cue may sit a little lower
    gl = sorted((g for g in gl if g["y"] < first + 1.5 * sp), key=lambda g: g["x"])
    # red text: an initial («А҃-лли-лу-і-а») is part of the lyrics, red words on their own
    # (a refrain to be sung, «Сла́ва Ти, Го́споди:») are a cue
    runs, cur = [], []
    for g in gl:   # runs of red glyphs, broken by black ones
        if g["color"] != "0": cur.append(g)
        elif g["u"].strip(): cur = []
        if len(cur) == 1: runs.append(cur)
    runs.append(below)
    cue = [g for r in runs if sum(1 for g in r if g["adv"] >= .1 and g["u"].strip()) >= 3 for g in r]
    gl = [g for g in gl if g not in cue]
    cue_text = None
    if cue:
        cue_all = sorted(cue, key=lambda g: g["x"])
        cue_text = " ".join("".join(g["u"] for g in cue_all).split())
    hy = [s for s in by.get("hyphen", []) if bot < s["yc"] < min(nxt, bot + 12 * sp)]
    toks, cur = [], None
    for g in gl:
        if g["u"] == " ":
            cur = None; continue
        diac = g["adv"] < .1   # combining accents have no width
        if cur and not diac and (g["x"] - cur["xe"] > .5 * sp or
                                 (cur["t"][-1:] in ",.:;" and g["u"] not in ",.:;")):
            cur = None
        if cur and any(cur["xe"] - 1 < h["x0"] and h["x1"] < g["x"] + 1 for h in hy):
            cur = None
        if cur is None:
            cur = dict(t="", xs=g["x"], xe=g["x"]); toks.append(cur)
        cur["t"] += g["u"]
        if not diac: cur["xe"] = max(cur["xe"], g["x"] + g["adv"])
    for t in [t for t in toks if t["t"].strip() and all(c in "123456789" for c in t["t"].strip())]:
        # a stray accent («3», «1»: UCS writes accents as digits) joins the syllable before it
        i = toks.index(t)
        if i:
            toks[i - 1]["t"] += t["t"]; toks[i - 1]["xe"] = t["xe"]; toks.remove(t)
    for t in [t for t in toks if t["t"].strip() == "/"]:   # a half-verse mark joins the syllable before it
        i = toks.index(t)
        if i:
            toks[i - 1]["t"] += "/"; toks.remove(t)
    for i, t in enumerate(toks):
        nxtx = toks[i + 1]["xs"] if i + 1 < len(toks) else 1e9
        t["hyph"] = any(t["xe"] - 1 < h["x0"] and h["x1"] < nxtx + 1 for h in hy)
        xc = (t["xs"] + t["xe"]) / 2
        t["note"] = min(range(len(notes)), key=lambda j: abs(notes[j]["x"] - xc))
    # two syllables on one note: a vowel-less preposition («съ») joins the next syllable,
    # otherwise one of them moves to a free neighbouring note on its side
    for _ in range(3):
        used = {}
        for t in toks: used.setdefault(t["note"], []).append(t)
        for j, ts in used.items():
            if len(ts) < 2: continue
            a, b = sorted(ts, key=lambda t: t["xs"])[:2]
            if b["t"][:1] in "ьъ" and not any(ch.lower() in VOWELS for ch in b["t"]):
                a["t"] += b["t"]; a["hyph"] = b["hyph"]; a["xe"] = b["xe"]; toks.remove(b)
                print(f"p{page} st{k}: «{a['t']}» joined", file=log)
                break
            if not any(ch.lower() in VOWELS for ch in a["t"]):
                b["t"] = a["t"] + " " + b["t"]; b["xs"] = a["xs"]; toks.remove(a)
                print(f"p{page} st{k}: «{b['t']}» on one note", file=log)
                break
            if j + 1 < len(notes) and j + 1 not in used: b["note"] = j + 1
            elif j - 1 >= 0 and j - 1 not in used: a["note"] = j - 1
            print(f"p{page} st{k}: two syllables on note {j}: {a['t']} / {b['t']}", file=log)
    # the bar line at the end: two of them (thin, or thin and thick) at the staff's right end
    right = max(s["x1"] for s in by["staffline"] if near(s["yc"], top, 2))
    bars = [b for b in by.get("barline", []) if near(b["yc"], (top + bot) / 2, sp) and right - b["x1"] < 1.5 * sp]
    bar = None
    if len(bars) >= 2:
        bar = "light-heavy" if max(b["x1"] - b["x0"] for b in bars) > .3 * sp else "light-light"
    rdots = [d for d in by.get("dot", []) if d.get("repeat") and top - sp < d["yc"] < bot + sp]
    rep = dict(start=any(d["repeat_side"] == "start" for d in rdots),
               end=any(d["repeat_side"] == "end" for d in rdots))
    if rep["end"]: bar = "light-heavy"
    return dict(page=page, key=key, notes=notes, slurs=slurs, syl=toks, bar=bar, repeat=rep,
                slur_in=slur_in, slur_out=slur_out, cue=cue_text)


def show(systems, out=sys.stdout):
    """The reading, one line per system: pitch/quarters, (slurs), [syllables]."""
    for k, sy in enumerate(systems):
        print(f"== system {k + 1} (p{sy['page']}) key {sy['key']}" + (f" bar {sy['bar']}" if sy["bar"] else ""),
              file=out)
        if sy.get("label"): print(f"   label: {sy['label']}", file=out)
        if sy["above"]: print(f"   above: {sy['above']}", file=out)
        if sy.get("cue"): print(f"   cue: {sy['cue']}", file=out)
        at = {t["note"]: t for t in sy["syl"]}
        cells = []
        for i, n in enumerate(sy["notes"]):
            c = f"{STEP[n['d'] % 7]}{n['d'] // 7}{'b' if n['acc'] else ''}{'n' if n['nat'] else ''}/{n['dur']:g}"
            if n["ferm"]: c += "^"
            if any(a == i for a, b in sy["slurs"]): c = "(" + c
            if any(b == i for a, b in sy["slurs"]): c += ")"
            if i in at: c += f"[{at[i]['t']}{'-' if at[i]['hyph'] else ''}]"
            cells.append(c)
        print(" ".join(cells), file=out)
