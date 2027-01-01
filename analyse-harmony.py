#!/usr/bin/env python3
"""Print the harmony under every chord of a score: NAME_analysis.pdf, a copy of the score's
PDF with chord names and Roman numerals below the bottom staff.

usage: tools/analyse-harmony.py [--report] [--keep-ly] NAME [NAME ...]

NAME is a score name as for tools/rebuild-score.py, relative to the repository root. The
chords are read from NAME.musicxml and the labels put into a copy of NAME.ly, so rebuild a
changed score first (rebuild-score.py also renews a NAME_analysis.pdf that is already
there). The score's own files are not changed.

  --report    only print the report below, make no PDF
  --keep-ly   also keep the annotated source, NAME_analysis.ly

A chord is everything that sounds when a note begins, held notes included. Every chord is
named by its notes as they are spelled, so a G♯ written for an A♭ makes no F minor triad.
Chords that have no name get a question mark:
  orange   no triad or seventh chord; usually a passing or held note
  red      one letter in two forms at once (C and C♯): probably a mistake
The report lists both with their notes, and the key used. A wrong note that makes another ordinary chord
gets an ordinary label: those mistakes only show when the labels are read.

Settings (both lines or one, how minor keys are numbered, the key) are in the [analysis]
table of tools/analysis-defaults.toml, the folder's defaults.toml and NAME.toml, each on
top of the one before; they are described in the first.

Exit status: 0 done, 2 a score failed.
"""
import argparse, os, re, subprocess, sys, tempfile, tomllib
import xml.etree.ElementTree as ET
from fractions import Fraction

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)


class Failed(Exception):
    pass


# ---------------------------------------------------------------- settings
def settings(name):
    out = {}
    for path in (os.path.join(TOOLS, "analysis-defaults.toml"),
                 os.path.join(os.path.dirname(name) or ".", "defaults.toml"), name + ".toml"):
        if os.path.exists(path):
            with open(path, "rb") as f:
                table = tomllib.load(f).get("analysis", {})
            unknown = set(table) - {"lines", "minor", "repeat_labels", "size", "key", "keys"}
            if unknown:
                raise Failed(f"{path}: unknown setting(s) under [analysis]: {', '.join(sorted(unknown))}")
            out.update(table)
    if not out["lines"] or set(out["lines"]) - {"names", "numerals"}:
        raise Failed('lines must be a list of "names" and/or "numerals"')
    if out["minor"] not in ("own", "relative"):
        raise Failed('minor must be "own" or "relative"')
    return out


# ---------------------------------------------------------------- notes
# A note's name is a place on the line of fifths: F -1, C 0, G 1, ... B 5, F♯ 6; B♭ -2.
# Intervals between names are then plain differences: a fifth 1, a major third 4, a minor
# third -3, and enharmonic notes (G♯ 8, A♭ -4) stay different.
FIFTHS = {"F": -1, "C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5}
SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def letter(f):
    """A place on the line of fifths as (letter, number of sharps; flats negative)."""
    return "FCGDAEB"[(f + 1) % 7], (f + 1) // 7


def plain(f):
    l, a = letter(f)
    return l + ("♯" * a if a > 0 else "♭" * -a)


def parse_key(text):
    """"Ab" -> (-4, False), "f" -> (-1, True): the tonic and whether it is minor."""
    m = re.fullmatch(r"([A-Ga-g])(##?|bb?|♯|♭)?", text.strip())
    if not m:
        raise Failed(f"key {text!r}: write a letter with # or b, a small one for minor (Ab, f, c#)")
    acc = (m.group(2) or "").replace("♯", "#").replace("♭", "b")
    return FIFTHS[m.group(1).upper()] + 7 * (acc.count("#") - acc.count("b")), m.group(1).islower()


def key_name(key):
    return f"{plain(key[0])} {'minor' if key[1] else 'major'}"


class Measure:
    def __init__(self, start, number, shown):
        self.start, self.number, self.shown = start, number, shown
        self.end = start
        self.soprano = []   # where voice 1 of the top part has a note or rest


def read_score(musicxml):
    """(measures, notes, signatures): notes as (start, end, fifths, height, begins) in
    quarter notes, begins = False where a tie continues it; signatures as [(start, sharps)].
    measure.number counts the full measures through the whole score, as line_breaks_inside
    does; measure.shown is the printed number, which starts again at a section."""
    root = ET.parse(musicxml).getroot()
    measures, notes, signatures = [], [], []
    for p, part in enumerate(root.findall("part")):
        divisions, start, number = 1, Fraction(0), 0
        for i, el in enumerate(part.findall("measure")):
            if el.get("implicit") != "yes":
                number += 1
            if p == 0:
                measures.append(Measure(start, number, el.get("number")))
            meas = measures[i]
            if meas.start != start:
                raise Failed(f"m{meas.number} starts at another moment in part {p + 1}")
            pos = end = last = start
            for x in el:
                if x.tag == "attributes":
                    divisions = int(x.findtext("divisions") or divisions)
                    if p == 0 and x.find("key/fifths") is not None:
                        signatures.append((pos, int(x.findtext("key/fifths"))))
                elif x.tag in ("backup", "forward"):
                    step = Fraction(int(x.findtext("duration")), divisions)
                    pos += step if x.tag == "forward" else -step
                elif x.tag == "note" and x.find("grace") is None:
                    length = Fraction(int(x.findtext("duration")), divisions)
                    if x.find("chord") is None:
                        last, pos = pos, pos + length
                        if p == 0 and x.findtext("voice", "1") == "1" and x.findtext("staff", "1") == "1":
                            meas.soprano.append(last)
                    pitch = x.find("pitch")
                    if pitch is not None:
                        step, alter = pitch.findtext("step"), int(float(pitch.findtext("alter") or 0))
                        tied = any(t.get("type") == "stop" for t in x.findall("tie"))
                        notes.append((last, last + length, FIFTHS[step] + 7 * alter,
                                      12 * int(pitch.findtext("octave")) + SEMITONES[step] + alter, not tied))
                end = max(end, pos)
            meas.end = max(meas.end, end)
            start = end
    return measures, notes, signatures


class Chord:
    def __init__(self, at, measure, notes):
        self.at, self.measure = at, measure
        self.notes = []   # the different notes from the bass up, on the line of fifths
        for n in sorted(notes, key=lambda n: n[3]):
            if n[2] not in self.notes:
                self.notes.append(n[2])
        self.found = identify(self.notes)
        self.clash = len({letter(f)[0] for f in self.notes}) < len(self.notes)

    def where(self):
        m = self.measure
        beat = self.at - m.start + 1
        return (f"m{m.number}" + (f" (printed {m.shown})" if m.shown != str(m.number) else "")
                + f" beat {float(beat):g}")


def chords(measures, notes):
    """The chords in order, one wherever a note begins. Single notes and octaves are no
    chords."""
    out = []
    for at in sorted({n[0] for n in notes if n[4]}):
        sounding = [n for n in notes if n[0] <= at < n[1]]
        measure = [m for m in measures if m.start <= at][-1]
        chord = Chord(at, measure, sounding)
        if len(chord.notes) > 1:
            out.append(chord)
    return out


# ---------------------------------------------------------------- the chords' names
# quality: the notes counted from the root. Complete chords before incomplete ones.
TYPES = [("", {0, 4, 1}), ("m", {0, -3, 1}), ("dim", {0, -3, -6}), ("aug", {0, 4, 8}),
         ("7", {0, 4, 1, -2}), ("m7", {0, -3, 1, -2}), ("maj7", {0, 4, 1, 5}),
         ("ø7", {0, -3, -6, -2}), ("dim7", {0, -3, -6, -9}),
         ("7", {0, 4, -2}), ("m7", {0, -3, -2}), ("7no3", {0, 1, -2}),
         ("", {0, 4}), ("m", {0, -3}), ("no3", {0, 1})]
SEVENTHS = {"7", "m7", "maj7", "ø7", "dim7", "7no3"}


def identify(notes):
    """(root, quality) of a chord, or None. The bass is tried as the root first."""
    for quality, shape in TYPES:
        for root in notes:
            if {n - root for n in notes} == shape:
                return root, quality
    if {n - notes[0] for n in notes} == {0, 1, -1}:   # a suspension over its own root
        return notes[0], "sus4"
    return None


def inversion(bass, quality):
    """The figures of a chord whose bass is that interval from its root."""
    member = {0: 0, 4: 1, -3: 1, 1: 2, -6: 2, 8: 2}.get(bass, 3)   # root, third, fifth, seventh
    return ([["7"], ["6", "5"], ["4", "3"], ["4", "2"]] if quality in SEVENTHS
            else [[], ["6"], ["6", "4"]])[member]


DEGREES = {"major": {0: "I", 2: "II", 4: "III", -1: "IV", 1: "V", 3: "VI", 5: "VII"},
           "minor": {0: "I", 2: "II", -3: "III", -1: "IV", 1: "V", -4: "VI", -2: "VII"}}
# the triads of a key that another chord can lead to, small where they are minor
TARGETS = {"major": {2: "ii", 4: "iii", -1: "IV", 1: "V", 3: "vi"},
           "minor": {-3: "III", -1: "iv", 1: "V", -4: "VI", -2: "VII"}}


def degree(d, mode):
    """The degree d fifths from the tonic, with an accidental if it isn't in the scale."""
    table, accidental = DEGREES[mode], 0
    while d not in table:
        step = 1 if d > max(table) else -1
        d, accidental = d - 7 * step, accidental + step
    return accidental, table[d]


def numeral(root, quality, bass, key):
    """(accidental, numeral, sign, figures, target) of a chord in a key."""
    tonic, is_minor = key
    mode = "minor" if is_minor else "major"
    d = root - tonic
    figures = inversion(bass - root, quality)
    if quality in ("7no3", "no3", "sus4"):
        # without a third it is neither major nor minor: written as the key has it
        accidental, n = degree(d, mode)
        small = n in (("I", "II", "IV") if is_minor else ("II", "III", "VI", "VII"))
        return accidental, n.lower() if small else n, "", figures + [quality.lstrip("7")], None
    small = quality in ("m", "m7", "dim", "dim7", "ø7")
    sign = {"dim": "o", "dim7": "o", "ø7": "ø", "aug": "+", "maj7": "M"}.get(quality, "")
    # a major triad or dominant seventh that the key doesn't have: the V of another degree
    own = {"major": {"": {0, 1, -1}, "7": {1}}, "minor": {"": {1, -2, -3, -4}, "7": {1}}}[mode]
    if quality in own and d not in own[quality] and d - 1 in TARGETS[mode]:
        return 0, "V", "", figures, TARGETS[mode][d - 1]
    # a diminished chord on another degree's leading note
    diatonic = {5, 2} if is_minor else {5}
    if quality in ("dim", "dim7", "ø7") and d not in diatonic and d - 5 in TARGETS[mode]:
        return 0, "vii", sign, figures, TARGETS[mode][d - 5]
    accidental, n = degree(d, mode)
    if is_minor and small and quality != "m" and quality != "m7" and d == 5:
        accidental = 0   # the leading note's chord in minor is written vii°
    return accidental, n.lower() if small else n, sign, figures, None


# ---------------------------------------------------------------- the key
def find_keys(conf, measures, signatures, found):
    """[(start, key)], and a remark about the choice."""
    signature = signatures[0][1] if signatures else 0
    remark, keys = "", []
    if "key" in conf:
        keys.append((Fraction(0), parse_key(conf["key"])))
    else:
        last = next((c for c in reversed(found) if c.found), None)
        for start, sharps in signatures or [(Fraction(0), 0)]:
            if not keys or keys[-1][1][0] != sharps:   # a section repeats its key signature
                keys.append((start, (sharps, False)))
        sharps = keys[-1][1][0]
        # many tones end on the relative minor's chord after a piece in the major, so the
        # last chord alone doesn't make the key minor: its tonic must also sound longer
        length = {}
        for c, end in zip(found, [c.at for c in found[1:]] + [measures[-1].end]):
            if c.found:
                length[c.found] = length.get(c.found, 0) + end - c.at
        if (last and last.found == (sharps + 3, "m") and len(keys) == 1
                and length.get((sharps + 3, "m"), 0) > length.get((sharps, ""), 0)):
            keys = [(Fraction(0), (sharps + 3, True))]
            remark = "the last chord, and it sounds longer than the major tonic"
        elif last and last.found[0] != sharps:
            root, quality = last.found
            remark = f"from the key signature, but the last chord is {plain(root)}{quality}: check"
        else:
            remark = "from the key signature"
    for spec in conf.get("keys", []):
        m = re.fullmatch(r"(\d+)(?::(\d+))?\s+(\S+)", spec)
        meas = m and next((x for x in measures if x.number == int(m.group(1))), None)
        k = int(m.group(2) or 1) if m else 0
        if not meas or not 1 <= k <= max(1, len(meas.soprano)):
            raise Failed(f'keys: {spec!r} isn\'t "M KEY" or "M:K KEY" with M a measure and K a soprano note')
        at = meas.start if k == 1 else meas.soprano[k - 1]
        keys = [x for x in keys if x[0] != at] + [(at, parse_key(m.group(3)))]
    keys.sort()
    if conf["minor"] == "relative":   # count from the relative major: F minor as A♭
        keys = [(at, (tonic - 3, False) if is_minor else (tonic, False)) for at, (tonic, is_minor) in keys]
    return [k for i, k in enumerate(keys) if not i or k[1] != keys[i - 1][1]], remark


def key_at(keys, at):
    return [k for start, k in keys if start <= at][-1]


# ---------------------------------------------------------------- LilyPond
DEFINITIONS = r"""
%% added by tools/analyse-harmony.py
#(define-markup-command (harmFigures layout props figures) (markup-list?)
   (interpret-markup layout props
     #{ \markup \raise #0.6 \fontsize #-4 \override #'(baseline-skip . 1.1) \column #figures #}))
harmonyLine = \with {
  \override LyricText.self-alignment-X = #LEFT
  \override LyricSpace.minimum-distance = #0.8
  \override VerticalAxisGroup.staff-affinity = #UP
  \override VerticalAxisGroup.nonstaff-relatedstaff-spacing.padding = #1
}
"""


def accidentals(n):
    sign = "\\sharp" if n > 0 else "\\flat"
    return "".join(f" \\raise #{0.6 if n > 0 else 0.3} \\fontsize #-3 {sign}" for _ in range(abs(n)))


def name_ly(f):
    l, a = letter(f)
    return f'"{l}"' + accidentals(a)


def name_markup(chord):
    root, quality = chord.found
    bass = chord.notes[0]
    return ("\\markup \\concat { " + name_ly(root)
            + (f' "{quality.replace("no3", "(no3)")}"' if quality else "")
            + (f' "/" {name_ly(bass)}' if bass != root else "") + " }")


def unnamed_markup(chord):
    colour = "#(x11-color 'red)" if chord.clash else "#(x11-color 'DarkOrange)"
    return f'\\markup \\with-color {colour} \\bold "?"'


def numeral_markup(chord, key):
    accidental, n, sign, figures, target = numeral(*chord.found, chord.notes[0], key)
    out = accidentals(accidental) + f' "{n}"'
    if sign:
        out += {"o": ' \\raise #0.6 \\fontsize #-4 "o"', "ø": ' \\raise #0.6 \\fontsize #-4 "ø"'}.get(sign, f' "{sign}"')
    if figures:
        out += " \\harmFigures { " + " ".join(f'"{f}"' for f in figures) + " }"
    if target:
        out += f' "/{target}"'
    return "\\markup \\concat {" + out + " }"


def key_markup(key):
    """The key before its first numeral, as usual in analyses: "A:" is major, "a:" minor."""
    l, a = letter(key[0])
    return (f'\\markup \\concat {{ \\bold \\concat {{ "{l.lower() if key[1] else l}"{accidentals(a)} ":" }} " " ')


def moment(q):
    q = Fraction(q) / 4
    return f"1*{q.numerator}/{q.denominator}"


def harmony_line(kind, found, keys, conf, measures):
    """One line of labels as a \\lyricmode variable; its | at the end of every measure let
    LilyPond warn if the labels get out of step with the notes."""
    labels, before, before_key = {}, None, None
    for c in found:
        key = key_at(keys, c.at)
        if kind == "names":
            label = name_markup(c) if c.found else unnamed_markup(c)
        elif c.found:
            label = numeral_markup(c, key)
        else:
            label = unnamed_markup(c) if "names" not in conf["lines"] else None
        same = label == before and key == before_key
        if kind == "numerals" and label and key != before_key:
            label_out, before_key = key_markup(key) + label.removeprefix("\\markup ") + " }", key
        else:
            label_out = label
        if label and (conf["repeat_labels"] or not same):
            labels[c.at] = label_out
        before = label
    lines = []
    for m in measures:
        points = [m.start] + [at for at in sorted(labels) if m.start < at < m.end] + [m.end]
        lines.append("  " + " ".join(
            (labels.get(a, "\\skip ") + moment(b - a)) for a, b in zip(points, points[1:]) if b > a) + " |")
    return "\\lyricmode {\n" + "\n".join(lines) + "\n}\n"


def annotated(ly, lines, size):
    """The score's .ly with the lines of labels below the bottom staff of every \\score (a
    score with text frames or sections is repeated, each copy showing its own measures)."""
    if "\\breve*1/4" in ly:
        raise Failed("breves_like_halves shortens the breves in the .ly; not supported here")
    # taller systems: the pages of the original no longer fit
    ly = re.sub(r"^ *\\paper \{ page-count = \d+ \}\n", "", ly, flags=re.M).replace("\\pageBreak", "\\break")
    contexts = "".join(f"    \\new Lyrics \\with {{ \\harmonyLine \\override LyricText.font-size = #{size} }} "
                       f"\\harmony{k.capitalize()}\n" for k in lines)
    starts = [m.start() for m in re.finditer(r"^\\score\b", ly, re.M)]
    if not starts:
        raise Failed("no \\score in the .ly")
    for start in reversed(starts):
        layout = re.compile(r"^[ \t]*\\layout", re.M).search(ly, start)
        end = ly.rfind(">>", start, layout.start() if layout else len(ly))
        if end < 0:
            raise Failed("no << >> in a \\score of the .ly")
        end = ly.rfind("\n", 0, end) + 1
        ly = ly[:end] + contexts + ly[end:]
    variables = DEFINITIONS + "".join(f"harmony{k.capitalize()} = {text}" for k, text in lines.items()) + "\n"
    return ly[:starts[0]] + variables + ly[starts[0]:]


def too_wide(pdf):
    """Whether a line of the PDF runs into the right margin (LilyPond doesn't warn): any
    ink less than 24 pt from the edge (the margin is 28). Measured on the pages drawn at
    72 dpi, a pixel per point: the boxes that mutool can list are too wide by the mitre of
    thick strokes, such as the final barline's."""
    r = subprocess.run(["mutool", "draw", "-q", "-r", "72", "-c", "gray", "-F", "pgm", "-o", "-", pdf],
                       capture_output=True)
    data, pos, pages = r.stdout, 0, 0
    while (m := re.compile(rb"P5\s+(\d+)\s+(\d+)\s+255\s").search(data, pos)) is not None and m.start() == pos:
        width, height = int(m.group(1)), int(m.group(2))
        pos, pages = m.end() + width * height, pages + 1
        for row in range(m.end(), pos, width):
            if min(data[row + width - 24:row + width]) < 200:
                return True
    if not pages or pos != len(data):
        raise Failed("mutool can't draw the PDF: " + r.stderr.decode(errors="replace").strip()[:200])
    return False


def engrave(ly, out, src):
    """The PDF of an annotated .ly. The labels can need more room than a line has, whose
    measures are fixed by the score's line breaks: then all of it gets smaller, one
    step at a time, until every line fits. Returns the staff size (LilyPond's is 20)."""
    for size in range(20, 11, -1):
        text = ly
        if size < 20:
            text = ly.replace('\\include "church_style.ily"',
                              f'#(set-global-staff-size {size})\n\\include "church_style.ily"', 1)
        with open(src, "w") as f:
            f.write(text)
        r = subprocess.run(["lilypond", "-I", ROOT, "-I", os.path.dirname(os.path.abspath(out)), "-o", out, src],
                           capture_output=True, text=True)
        # "insane spring": where a copy of a score split at text frames stops; harmless
        problems = [l for l in r.stderr.splitlines()
                    if re.search(r"error|barcheck|bar check", l, re.I) and "insane spring" not in l]
        for l in problems[:10]:
            print("  lilypond: " + l)
        if r.returncode or problems:
            raise Failed("lilypond failed" if r.returncode else "the labels are out of step with the notes")
        if not too_wide(out + ".pdf"):
            return size
    raise Failed("a line runs off the page, even with the staves at 60%")


# ---------------------------------------------------------------- one score
def analyse(name, report_only, keep_ly):
    name = re.sub(r"\.mscz$", "", name)
    print(f"== {name}")
    for ext in (".musicxml", ".ly"):
        if not os.path.exists(name + ext):
            raise Failed(f"{name + ext} not found; make it with tools/rebuild-score.py {name}")
    conf = settings(name)
    measures, notes, signatures = read_score(name + ".musicxml")
    found = chords(measures, notes)
    if not found:
        print("  one voice only: no chords to name")
        return
    keys, remark = find_keys(conf, measures, signatures, found)
    print("  key: " + ", ".join((f"from m{[m for m in measures if m.start <= at][-1].number} " if at else "") + key_name(k)
                                for at, k in keys) + (f" ({remark})" if remark else ""))
    unnamed = [c for c in found if not c.found]
    clashes = [c for c in found if c.clash]
    print(f"  {len(found)} chords, {len(unnamed)} without a name, {len(clashes)} of those with a clash")
    for c in unnamed:
        print(f"  {'CLASH' if c.clash else 'other'} {c.where()}: {'-'.join(plain(f) for f in c.notes)}")
    if report_only:
        return
    with open(name + ".ly") as f:
        ly = f.read()
    ly = annotated(ly, {k: harmony_line(k, found, keys, conf, measures) for k in conf["lines"]}, conf["size"])
    out = name + "_analysis"
    with tempfile.TemporaryDirectory() as tmp:
        src = out + ".ly" if keep_ly else os.path.join(tmp, os.path.basename(out) + ".ly")
        size = engrave(ly, out, src)
    print(f"  {out}.pdf" + (f" (staves at {5 * size}%, to fit the labels)" if size < 20 else ""))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="+", metavar="NAME")
    parser.add_argument("--report", action="store_true", help="print the report only")
    parser.add_argument("--keep-ly", action="store_true", help="keep NAME_analysis.ly")
    args = parser.parse_args()
    os.chdir(ROOT)
    status = 0
    for name in args.names:
        try:
            analyse(name, args.report, args.keep_ly)
        except Failed as e:
            print(f"  FAILED: {e}")
            status = 2
        sys.stdout.flush()
    return status


if __name__ == "__main__":
    sys.exit(main())
