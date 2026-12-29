"""The voices of a MuseScore score: their notes in time, and their names.

A <Staff> holds <Measure>s, each with a <voice> per voice in use; a voice is a
sequence of chords and rests, with clefs, signatures, barlines and annotations
between them, and <location> elements that move the position on. timeline()
turns a <voice> into (position, element) pairs.

The names are those voice-explode-mscz.py gives the staves it makes, and by which
voice-color-mscz.py and the spotlight options take a voice: see staff_names().
"""
import re, sys
from fractions import Fraction
from mscz import DURATIONS, dotted

CHORD_REST = {"Chord", "Rest"}
STAFF_WIDE = {"KeySig", "TimeSig", "Clef", "BarLine"}  # belong to every voice's staff
ANNOTATIONS = {"Spanner", "Fermata", "PlayCountText", "StaffText", "SystemText", "Tempo",
               "RehearsalMark", "Dynamic", "Breath", "Harmony", "Expression", "InstrumentChange",
               "Beam"}  # a beam's properties, before the chord where it starts
GRACE = {"acciaccatura", "appoggiatura", "grace4", "grace16", "grace32",
         "grace8after", "grace16after", "grace32after"}
TREBLE8 = "G8vb"  # the octave treble clef


def duration(cr):
    """The length of a chord or rest as a fraction of a whole note. Tuplets and grace
    notes stop the script: nothing here handles them."""
    if any(c.tag == "Tuplet" for c in cr):
        sys.exit("tuplets are not supported")
    if any(c.tag in GRACE for c in cr):
        sys.exit("grace notes are not supported")
    kind = cr.findtext("durationType")
    if kind == "measure":
        return Fraction(cr.findtext("duration"))
    if kind not in DURATIONS:
        sys.exit(f"unknown duration {kind!r}")
    return dotted(DURATIONS[kind], int(cr.findtext("dots") or 0))


def timeline(voice):
    """(position, element) for each element of a <voice> but <location>, and the
    voice's end position; positions are fractions of a whole note from the start of
    the measure."""
    tick, out = Fraction(0), []
    for el in voice if voice is not None else []:
        if el.tag == "location":
            if el.find("measures") is not None:
                sys.exit("a <location> across measures inside a voice is not supported")
            tick += Fraction(el.findtext("fractions") or "0")
            continue
        if el.tag not in CHORD_REST | STAFF_WIDE | ANNOTATIONS:
            sys.exit(f"<{el.tag}> in a voice is not supported")
        out.append((tick, el))
        if el.tag in CHORD_REST:
            tick += duration(el)
    return out, tick


def voice_count(staff):
    """The most voices any measure of a staff uses."""
    return max([len(m.findall("voice")) for m in staff.iter("Measure")] or [1])


def clef(part, staff):
    """The clef a staff starts with: G, F, G8vb, ..."""
    m = staff.find("Measure")
    for t, el in timeline(m.find("voice") if m is not None else None)[0]:
        if el.tag in CHORD_REST:
            break
        if el.tag == "Clef" and el.findtext("concertClefType"):
            return el.findtext("concertClefType")
    return (part.find("Staff").findtext("defaultClef")
            or part.find("Instrument").findtext("clef") or "G")


def low(part, staff):
    """Whether a staff of two voices holds tenor and bass rather than soprano and alto."""
    return clef(part, staff).startswith("F") or clef(part, staff) == TREBLE8


def instrument_names(part):
    """(name, whether it has a long name, whether it has a short name)."""
    inst = part.find("Instrument")
    long = inst.findtext("longName")
    return long or part.findtext("trackName") or "", long is not None, inst.find("shortName") is not None


def part_name(part):
    """The name a part keeps when its staff has a single voice: its mixer name."""
    return part.findtext("trackName") or instrument_names(part)[0]


def staff_names(exploded, override, singles):
    """Names for the voices of the staves with several, as a list per staff.
    exploded: (part, staff, number of voices) of those staves; singles: the names of
    the single-voice staves, which keep them; override: --names, top to bottom.

    A part name that splits on "/" or "," into one name per voice ("Alto, Tenor") is
    split. Otherwise two staves of two voices are Soprano, Alto, Tenor, Bass; three
    voices on two staves (Women and Men) make the two-voice staff Soprano and Alto,
    or Tenor and Bass by its clef; anything else gets numbers ("Women 1")."""
    splits = []
    for part, _, n in exploded:
        name = instrument_names(part)[0]
        parts = re.split(r"\s*[/,]\s*", name) if name else []
        splits.append(parts if len(parts) == n else None)
    satb = [n for _, _, n in exploded] == [2, 2] and splits == [None, None]
    # three voices on two staves: the two by the clef, SA or TB, if no name occurs twice
    trio = (len(exploded) == 1 and len(singles) == 1 and exploded[0][2] == 2
            and not splits[0] and singles[0].lower() not in ("soprano", "alto", "tenor", "bass"))
    names = []
    for i, (part, staff, n) in enumerate(exploded):
        name = instrument_names(part)[0]
        if satb:
            names.append(["Soprano", "Alto", "Tenor", "Bass"][2 * i:2 * i + 2])
        elif trio:
            names.append(["Tenor", "Bass"] if low(part, staff) else ["Soprano", "Alto"])
        elif splits[i]:
            names.append(splits[i])
        else:
            names.append([f"{name} {j + 1}" if name else f"Voice {j + 1}" for j in range(n)])
    if override:
        total = sum(len(n) for n in names)
        if len(override) != total:
            sys.exit(f"--names: {total} exploded staves, {len(override)} names given")
        it = iter(override)
        names = [[next(it) for _ in n] for n in names]
    return names


def parse_voicing(specs):
    """--voicing: in some measures a voice's notes are elsewhere than in its own staff
    and voice, e.g. a measure where the women's staff has soprano and alto as
    chords in voice 1 and the tenor in voice 2, and the men rest. Each spec is
    "M[,M...]:VOICE=S.V[:top|:lower]": in measure M (counting every measure in the file
    from 1), VOICE's notes and rests are those of staff S, voice V (both from 1); with
    :top only the highest note of each chord, with :lower the others, a single note
    counting as both (a unison).
    -> {(measure index, voice name in lower case): (staff index, voice index, part)}"""
    out = {}
    for spec in specs or []:
        m = re.fullmatch(r"\s*(\d+(?:\s*,\s*\d+)*)\s*:\s*([^=]+?)\s*=\s*(\d+)\.(\d+)(?::(top|lower))?\s*", spec)
        if not m or "0" in (m.group(3), m.group(4)):
            sys.exit(f"--voicing {spec!r}: expected M:VOICE=STAFF.VOICE[:top|:lower], e.g. 5:alto=1.1:lower")
        for meas in re.split(r"\s*,\s*", m.group(1)):
            out[int(meas) - 1, m.group(2).lower()] = (int(m.group(3)) - 1, int(m.group(4)) - 1, m.group(5))
    return out


def chord_notes(chord, part):
    """A chord's <Note>s in a voicing part (parse_voicing): top, its highest note;
    lower, the others, or the note itself if it is single; None, all of them."""
    notes = sorted(chord.findall("Note"), key=lambda n: int(n.findtext("pitch")))
    if part == "top":
        return notes[-1:]
    if part == "lower":
        return notes[:-1] or notes
    return notes


def voicing_source(staves, voicing, mi, name):
    """Where the voicing (parse_voicing) puts voice name's notes in measure mi:
    (the <Measure>, the voice's index in it, part), or None where it doesn't move them.
    staves: the score's <Staff> elements."""
    if (mi, name.lower()) not in voicing:
        return None
    s, v, part = voicing[mi, name.lower()]
    measures = staves[s].findall("Measure") if s < len(staves) else []
    if mi >= len(measures) or v >= len(measures[mi].findall("voice")):
        sys.exit(f"--voicing: measure {mi + 1} has no staff {s + 1} voice {v + 1}")
    return measures[mi], v, part


def voice_staves(score, override=None):
    """{lower-case voice name: (staff, voice index)} for a score whose parts have one
    staff each, the voices named as by staff_names()."""
    parts, staves = score.findall("Part"), score.findall("Staff")
    if any(len(p.findall("Staff")) != 1 for p in parts) or len(parts) != len(staves):
        sys.exit("only parts with a single staff are supported")
    counts = [voice_count(s) for s in staves]
    names = iter(staff_names([(p, s, n) for p, s, n in zip(parts, staves, counts) if n > 1],
                             override, [part_name(p) for p, n in zip(parts, counts) if n == 1]))
    out = {}
    for part, staff, n in zip(parts, staves, counts):
        for j, name in enumerate(next(names) if n > 1 else [part_name(part)]):
            out[name.lower()] = (staff, j)
    return out
