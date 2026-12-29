"""Colouring notes in a MuseScore score, for the spotlighted voice of a video."""
import re
import xml.etree.ElementTree as ET
from fractions import Fraction
from mscz import DURATIONS
from voices import CHORD_REST

NAMED = {"red": "#ff0000", "blue": "#0000ff", "green": "#008000", "orange": "#ff8000"}


def rgb(color):
    """(r, g, b) of a colour name or #rrggbb; ValueError for anything else."""
    m = re.fullmatch(r"#?([0-9a-f]{6})", NAMED.get(color.lower(), color.lower()))
    if m is None:
        raise ValueError(f"{color!r} is not one of {', '.join(NAMED)} or #rrggbb")
    return tuple(int(m.group(1)[k:k + 2], 16) for k in (0, 2, 4))


def set_color(el, color):
    """Give an element a colour, written as MuseScore writes it, after its eid. A lyric
    without an eid gets it after its <no>: MuseScore sets the even lines' style when it
    reads the <no>, which drops a colour read before it."""
    c = el.find("color")
    if c is None:
        c = ET.Element("color")
        at = [i + 1 for i, x in enumerate(el) if x.tag in ("eid", "no")]
        el.insert(max(at, default=0), c)
    c.attrib = dict(zip("rgba", map(str, (*color, 255))))


def paint_notes(chord, notes, color):
    """Colour some notes of a chord (heads, accidentals, dots), not its stem, flag or
    beam, which the chord's other notes share."""
    for note in notes:
        dots = note.findall("NoteDot")
        for _ in range(int(chord.findtext("dots") or 0) - len(dots)):
            note.append(ET.Element("NoteDot"))
        for el in [note] + note.findall("Accidental") + note.findall("NoteDot"):
            set_color(el, color)


def unpaint_notes(notes):
    """Take the colour off notes (heads, accidentals, dots)."""
    for note in notes:
        for el in [note] + note.findall("Accidental") + note.findall("NoteDot"):
            for c in el.findall("color"):
                el.remove(c)


def flagged(chord):
    """Whether a chord is an eighth or shorter (has a flag, or can be beamed)."""
    return DURATIONS.get(chord.findtext("durationType"), 1) <= Fraction(1, 8)


def paint(staff, color, lyrics=True):
    """Colour a staff's (or a voice's) notes (heads, dots, accidentals, stems, flags,
    beams), rests, slurs, ties, fermatas and lyrics; ledger lines, clefs and the rest
    stay black. Stems, flags and dots get an element of their own to hold the colour."""
    for chord in staff.iter("Chord"):
        for tag in ("Stem", "Hook"):
            if tag == "Hook" and not flagged(chord):
                continue
            if chord.find(tag) is None:
                at = next((i for i, c in enumerate(chord) if c.tag == "Note"), len(chord))
                chord.insert(at, ET.Element(tag))
            set_color(chord.find(tag), color)
    for cr in staff.iter():
        if cr.tag not in CHORD_REST:
            continue
        for dotted in cr.findall("Note") if cr.tag == "Chord" else [cr]:
            dots = dotted.findall("NoteDot")
            for _ in range(int(cr.findtext("dots") or 0) - len(dots)):
                dotted.append(ET.Element("NoteDot"))
            for dot in dotted.findall("NoteDot"):
                set_color(dot, color)
    # MuseScore writes a <Beam> only for a beam with properties of its own, before the
    # chord where it starts; one before every chord that can be beamed gets the beam
    # its colour wherever MuseScore starts it (the others are dropped as it lays out)
    for voice in staff.iter("voice"):
        for i in reversed(range(len(voice))):
            if voice[i].tag != "Chord" or not flagged(voice[i]):
                continue
            k = i - 1
            while k >= 0 and voice[k].tag not in CHORD_REST | {"Beam"}:
                k -= 1
            if k < 0 or voice[k].tag != "Beam":
                voice.insert(i, ET.Element("Beam"))
    for el in staff.iter():
        if el.tag in ("Note", "Rest", "Accidental", "Beam", "Slur", "Tie", "Fermata") or (
                lyrics and el.tag == "Lyrics"):
            set_color(el, color)
