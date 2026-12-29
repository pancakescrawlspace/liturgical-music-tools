#!/usr/bin/env python3
"""Keep only the first N measures of a MuseScore score, in a copy: e.g. a
video of a score without its last system, when that system is sung by
other singers and has a score of its own.

usage: tools/mscz-keep-measures.py IN.mscz OUT.mscz N

Every staff loses its measures after N. A clef at the very end of measure N
(MuseScore stores a clef change before a barline there) belongs to the
measure after it, so it goes too, as do key and time signatures there. The
score is refused if a spanner (tie, slur, hairpin, volta, ...) runs from the
kept measures into the dropped ones.
"""
import sys
from mscz import Mscz


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__.split("\n\n")[1])
    src, dst, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
    score = Mscz(src)
    root = score.xml()
    total = None
    for staff in root.find("Score").findall("Staff"):
        measures = staff.findall("Measure")
        total = len(measures)
        if not 0 < n < total:
            sys.exit(f"{src}: N must be between 1 and {total - 1}")
        for m in measures[:n]:
            for sp in m.iter("Spanner"):
                loc = sp.find("next/location/measures")
                if loc is not None and measures.index(m) + int(loc.text) >= n:
                    sys.exit(f"{src}: a {sp.get('type')} runs past measure {n}")
        for m in measures[n:]:
            staff.remove(m)
        for voice in measures[n - 1].findall("voice"):
            while len(voice) and voice[-1].tag in ("Clef", "KeySig", "TimeSig"):
                voice.remove(voice[-1])
    score.set_xml(root)
    score.write(dst)
    print(f"{src} -> {dst}: measures 1-{n} of {total}")


if __name__ == "__main__":
    main()
