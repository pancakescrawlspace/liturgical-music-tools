#!/usr/bin/env python3
"""Set the font size of the lyrics in some measures of a MuseScore 4 .mscz, for
a measure too crowded for its syllables (as in a video, where the reflow puts
each long measure on a line of its own). The size is each syllable's own
property, so the style is untouched.

usage: tools/mscz-lyrics-size.py score.mscz MEASURES SIZE [out.mscz]

MEASURES are measure numbers counted from 1 (every measure in the file,
including any excluded from the count), comma separated; SIZE is in points
(the house style's lyrics are 14). The score is changed in place unless
out.mscz is given.
"""
import re
import sys
from mscz import Mscz


def patch(mscx, measures, size):
    """The score (text) with the lyrics of the given measures, numbered per staff,
    at size pt; also the number of syllables changed."""
    out, n = [], 0
    # the measures of every staff, numbered per staff
    for chunk in re.split(r'(?=<Staff id=")', mscx):
        count = 0

        def measure(m):
            nonlocal count, n
            count += 1
            if count not in measures:
                return m.group(0)
            body = re.sub(r"<Lyrics>\n(\s*)<size>[^<]*</size>\n", r"<Lyrics>\n\1", m.group(0))
            body, k = re.subn(r"(<Lyrics>\n(\s*))", lambda x: x.group(1) + f"<size>{size}</size>\n" + x.group(2), body)
            n += k
            return body
        out.append(re.sub(r"<Measure[^>]*>.*?</Measure>", measure, chunk, flags=re.S))
    return "".join(out), n


def main(src, measures, size, dst=None):
    dst = dst or src
    measures = {int(m) for m in measures.split(",")}
    score = Mscz(src)
    text, n = patch(score.text(), measures, size)
    if not n:
        sys.exit(f"{src}: no lyrics in measure(s) {sorted(measures)}")
    print(f"{src} -> {dst}: {n} syllables at {size} pt")
    score.set_text(text)
    score.write(dst)


if __name__ == "__main__":
    if len(sys.argv) not in (4, 5):
        sys.exit(__doc__)
    main(*sys.argv[1:])
