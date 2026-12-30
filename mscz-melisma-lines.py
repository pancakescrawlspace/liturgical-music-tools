#!/usr/bin/env python3
"""Give every melisma in a MuseScore 4 .mscz an extender line instead of hyphens.

A syllable inside a word (syllabic begin or middle) that is sung on several notes, the
next ones without a syllable, shows hyphens up to the next syllable: MuseScore draws a
melisma line only on a word's last syllable. Here such a word is ended after the held
syllable, which gets a melisma line to its last note, and the next syllable starts a new
word: «sme - - king» becomes «sme ___ king». The word's hyphen there goes; MuseScore
can't show both. Notes tied to the one before don't count as further notes (a syllable
on tied notes is one sung note).

Every staff, voice and verse is done. Each split is printed as a line for
split-words.txt («sme|king»), which lets lyrics.py join the word again in a voice
that sings that syllable on one note. Only the <Lyrics> elements that change are
touched; the rest of the file stays as it is.

usage: tools/mscz-melisma-lines.py [--check] score.mscz [out.mscz]

--check only reports (exit status 1 if there is a melisma to convert). The score is
changed in place unless out.mscz is given.
"""
import re
import sys
from fractions import Fraction
from mscz import Mscz
from voices import timeline

SPLIT_HELD = {"begin": "single", "middle": "end"}  # the held syllable ends its word
SPLIT_NEXT = {"middle": "begin", "end": "single"}  # the next one starts a new word


def tied_on(chord):
    """A chord all of whose notes are tied from the one before."""
    notes = chord.findall("Note")
    return bool(notes) and all(
        any(s.get("type") == "Tie" and s.find("prev") is not None for s in n.findall("Spanner"))
        for n in notes)


def voices_of(staff):
    """Per voice: [(position from the start of the score, chord or rest)]."""
    out, start = {}, Fraction(0)
    for m in staff.findall("Measure"):
        ends = [Fraction(0)]
        for v, voice in enumerate(m.findall("voice")):
            tl, end = timeline(voice)
            ends.append(end)
            out.setdefault(v, []).extend((start + t, el) for t, el in tl if el.tag in ("Chord", "Rest"))
        start += max(ends)
    return out.values()


def melismas(root):
    """[(lyric element, new syllabic, new ticks_f or None)] and the splits, as
    [(lyrics of the left part, lyrics of the right part)], for every melisma inside a
    word."""
    changes, splits = {}, []
    for staff in root.find("Score").findall("Staff"):
        for items in voices_of(staff):
            verses = {}
            for k, (t, el) in enumerate(items):
                for ly in el.findall("Lyrics") if el.tag == "Chord" else []:
                    verses.setdefault(ly.findtext("no", "0"), []).append((k, ly))
            for no, seq in verses.items():
                syl = [ly.findtext("syllabic", "single") for _, ly in seq]
                cut = set()
                for n, (k, ly) in enumerate(seq):
                    if syl[n] not in SPLIT_HELD:
                        continue
                    nxt = seq[n + 1][0] if n + 1 < len(seq) else len(items)
                    held = []
                    for t, el in items[k + 1:nxt]:
                        if el.tag == "Rest":
                            break
                        held.append((t, el))
                    if not any(not tied_on(el) for _, el in held):
                        continue
                    syl[n] = SPLIT_HELD[syl[n]]
                    changes[id(ly)] = [ly, syl[n], held[-1][0] - items[k][0]]
                    if n + 1 < len(seq) and syl[n + 1] in SPLIT_NEXT:
                        syl[n + 1] = SPLIT_NEXT[syl[n + 1]]
                        nly = seq[n + 1][1]
                        changes.setdefault(id(nly), [nly, None, None])[1] = syl[n + 1]
                    cut.add(n)
                # the words now, for the split lines
                words, cur = [], []
                for n, (k, ly) in enumerate(seq):
                    cur.append(n)
                    if syl[n] in ("single", "end"):
                        words.append(cur)
                        cur = []
                text = lambda ns: "-".join(seq[n][1].findtext("text") or "" for n in ns)
                for w, ns in enumerate(words):
                    if ns[-1] in cut and w + 1 < len(words):
                        splits.append((text(ns), text(words[w + 1])))
    return list(changes.values()), splits


def fraction(f):
    return f"{f.numerator}/{f.denominator}"


def edit_block(block, syllabic, ticks):
    """A <Lyrics>...</Lyrics> text with a new syllabic (None: unchanged) and ticks_f."""
    indent = re.match(r"<Lyrics>\n(\s*)", block).group(1)
    if syllabic is not None:
        block = re.sub(r"\n\s*<syllabic>[^<]*</syllabic>", "", block)
        if syllabic != "single":
            block = block.replace("<Lyrics>\n", f"<Lyrics>\n{indent}<syllabic>{syllabic}</syllabic>\n", 1)
    if ticks is not None:
        if "<ticks_f>" in block:
            block = re.sub(r"<ticks_f>[^<]*</ticks_f>", f"<ticks_f>{fraction(ticks)}</ticks_f>", block)
        else:
            at = re.search(r"<syllabic>[^<]*</syllabic>\n", block)
            pos = at.end() if at else len("<Lyrics>\n")
            block = block[:pos] + f"{indent}<ticks_f>{fraction(ticks)}</ticks_f>\n" + block[pos:]
    return block


def clean(word):
    return word.strip(".,:;!?«»\"'()")


def main(args):
    check = "--check" in args
    args = [a for a in args if a != "--check"]
    if len(args) not in (1, 2):
        sys.exit(__doc__)
    src, dst = args[0], (args[1] if len(args) == 2 else args[0])
    score = Mscz(src)
    root, text = score.xml(), score.text()
    changes, splits = melismas(root)
    print(f"{src}: {len(splits)} melisma(s) inside a word")
    for a, b in splits:
        print(f"  {clean(a)}|{clean(b)}")
    if check or not changes:
        return 1 if check and changes else 0
    order = {id(ly): k for k, ly in enumerate(root.iter("Lyrics"))}
    blocks = list(re.finditer(r"<Lyrics>\n.*?</Lyrics>", text, re.S))
    if len(blocks) != len(order):
        sys.exit(f"{src}: {len(blocks)} <Lyrics> in the text, {len(order)} in the tree")
    new = {order[id(ly)]: edit_block(blocks[order[id(ly)]].group(0), syl, ticks) for ly, syl, ticks in changes}
    out, last = [], 0
    for k, b in enumerate(blocks):
        if k in new:
            out += [text[last:b.start()], new[k]]
            last = b.end()
    out.append(text[last:])
    score.set_text("".join(out))
    score.write(dst)
    print(f"  -> {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
