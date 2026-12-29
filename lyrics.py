"""Lyrics copied from one voice to another in a MuseScore score, for
voice-explode-mscz.py and voice-color-mscz.py: a copied syllable's melisma line is
fitted to the notes of the voice it was copied to, and a word is split or joined
again accordingly (split-words.txt says which splits are inside a word).
"""
import copy, os
import xml.etree.ElementTree as ET
from fractions import Fraction
from voices import CHORD_REST, timeline


def strip_eids(el):
    for parent in el.iter():
        for c in parent.findall("eid"):
            parent.remove(c)


def set_child(parent, tag, text, before=None):
    el = parent.find(tag)
    if el is None:
        el = ET.Element(tag)
        at = next((i for i, c in enumerate(parent) if c.tag == before), len(parent))
        parent.insert(at, el)
    el.text = text


def add_lyrics(chord, lyrics):
    """Copies of lyrics on chord; returns them."""
    at = next((i for i, c in enumerate(chord) if c.tag in ("Spanner", "Note")), len(chord))
    out = []
    for ly in reversed(lyrics):
        new = copy.deepcopy(ly)
        strip_eids(new)
        chord.insert(at, new)
        out.append(new)
    return out


SPLIT_MELISMA = {"begin": "single", "middle": "end"}  # a word cut after the melisma syllable
SPLIT_NEXT = {"end": "single", "middle": "begin"}     # and before the next syllable
JOIN_MELISMA = {v: k for k, v in SPLIT_MELISMA.items()}
JOIN_NEXT = {v: k for k, v in SPLIT_NEXT.items()}
# the repository's own list (in its root, next to tools/), if it has one
SPLIT_WORDS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "split-words.txt")


def letters(text):
    return "".join(c for c in (text or "") if c.isalpha()).lower()


def split_words():
    """The splits in split-words.txt, as "sme|king" in letters only."""
    if not os.path.exists(SPLIT_WORDS):
        return set()
    with open(SPLIT_WORDS, encoding="utf-8") as f:
        lines = (line.split("#")[0].strip() for line in f)
        return {"|".join(letters(p) for p in line.split("|")) for line in lines if "|" in line}


def set_syllabic(ly, value):
    """Set a lyric's syllabic; single is written as no <syllabic>."""
    el = ly.find("syllabic")
    if value == "single":
        if el is not None:
            ly.remove(el)
    elif el is None:
        el = ET.Element("syllabic")
        el.text = value
        ly.insert(0, el)
    else:
        el.text = value


def melismas(staff, copied):
    """Fit the melisma lines of the copied lyrics to the notes of the voice they were
    copied to: each one up to the last note before the voice's next syllable."""
    items, tick = [], Fraction(0)
    for m in staff.findall("Measure"):
        tl, end = timeline(m.find("voice"))
        items += [(tick + t, el) for t, el in tl if el.tag in CHORD_REST]
        tick += end

    def verse(el, no):
        return next((ly for ly in el.findall("Lyrics") if ly.findtext("no", "0") == no), None)
    # each verse's syllables in order, with their syllabic before any change
    syllables = {}
    for _, el in items:
        for ly in el.findall("Lyrics"):
            syllables.setdefault(ly.findtext("no", "0"), []).append(
                (ly, ly.findtext("syllabic", "single")))
    joins = []
    for i, (start, el) in enumerate(items):
        for ly in el.findall("Lyrics"):
            if id(ly) not in copied:
                continue
            no, j = ly.findtext("no", "0"), i + 1
            while j < len(items) and items[j][1].tag == "Chord" and verse(items[j][1], no) is None:
                j += 1
            held = items[i + 1:j]
            if j == len(items) or items[j][1].tag == "Rest":  # no next syllable: bare notes only
                k = next((k for k, (_, c) in enumerate(held) if c.find("Lyrics") is not None),
                         len(held))
                held = held[:k]
            old = ly.find("ticks_f")
            if not held:
                if old is not None:
                    ly.remove(old)
                    joins.append((no, ly))
                continue
            length = held[-1][0] - start
            if old is None or Fraction(old.text) != length:  # else keep its "2/4"
                set_child(ly, "ticks_f", f"{length.numerator}/{length.denominator}",
                          before="text")
            syllabic = ly.findtext("syllabic", "single")
            if syllabic in SPLIT_MELISMA:
                set_syllabic(ly, SPLIT_MELISMA[syllabic])
                after = verse(items[j][1], no) if j < len(items) else None
                if after is not None and after.findtext("syllabic", "single") in SPLIT_NEXT:
                    set_syllabic(after, SPLIT_NEXT[after.findtext("syllabic", "single")])
    # the melisma has gone: join the word again where split-words.txt says so
    known = split_words() if joins else set()
    for no, ly in joins:
        seq = syllables[no]
        k = next(k for k, (s, _) in enumerate(seq) if s is ly)
        if k + 1 == len(seq) or seq[k][1] not in JOIN_MELISMA or seq[k + 1][1] not in JOIN_NEXT:
            continue
        a = k
        while a > 0 and seq[a][1] in ("middle", "end"):
            a -= 1
        b = k + 1
        while b + 1 < len(seq) and seq[b][1] in ("begin", "middle"):
            b += 1
        word = (letters("".join(s.findtext("text") or "" for s, _ in seq[a:k + 1])) + "|"
                + letters("".join(s.findtext("text") or "" for s, _ in seq[k + 1:b + 1])))
        if word in known:  # from the syllabic now: "boor" in "ge|boor|te" is joined twice
            nxt = seq[k + 1][0]
            set_syllabic(ly, JOIN_MELISMA.get(ly.findtext("syllabic", "single"), "middle"))
            set_syllabic(nxt, JOIN_NEXT.get(nxt.findtext("syllabic", "single"), "middle"))


def lyrics_by_moment(staves):
    """{(measure index, position): the lyrics there}, of the first voice in the score
    that has any at that moment."""
    lyric_at = {}
    for s in staves:
        for mi, m in enumerate(s.iter("Measure")):
            for v in m.findall("voice"):
                for t, el in timeline(v)[0]:
                    if el.tag == "Chord" and el.find("Lyrics") is not None:
                        lyric_at.setdefault((mi, t), el.findall("Lyrics"))
    return lyric_at


def copy_lyrics(staff, lyric_at):
    """Give the notes without lyrics of a single-voice staff copies of the others'."""
    copied = set()
    for mi, m in enumerate(staff.findall("Measure")):
        for t, el in timeline(m.find("voice"))[0]:
            if el.tag == "Chord" and el.find("Lyrics") is None:
                copied.update(id(ly) for ly in add_lyrics(el, lyric_at.get((mi, t), [])))
    melismas(staff, copied)
