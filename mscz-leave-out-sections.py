#!/usr/bin/env python3
"""Leave sections out of a MuseScore score, in a copy: e.g. a video of
a canon without a katavasia that breaks off where its source does.

usage: tools/mscz-leave-out-sections.py IN.mscz OUT.mscz N[,N...]

The sections are counted from 1, as the section breaks divide the score (a
section break on a measure of the top staff ends a section, as
tools/rebuild-score.py counts them). Every staff loses the measures of those
sections, and the section breaks go with them; frames (title, text) stay.
A clef, key or time signature at the very end of the measure before a section
belongs to the section's first measure, so it goes too when nothing follows
the section. The copy is refused if a spanner (tie, slur, hairpin, volta, ...)
runs into or out of a section left out, or if leaving it out would change the
clef, key, time signature or tempo where the next kept measure starts.
"""
import sys
from mscz import Mscz

STATE = {"Clef": "concertClefType", "KeySig": "concertKey", "TimeSig": None, "Tempo": "tempo"}
NOTES = ("Chord", "Rest")


def sections(measures):
    """[(first, last)] measure indices (0-based) of each section."""
    out, start = [], 0
    for i, m in enumerate(measures):
        if any(b.findtext("subtype") == "section" for b in m.findall("LayoutBreak")) \
                or i == len(measures) - 1:
            out.append((start, i))
            start = i + 1
    return out


def value(el):
    if el.tag == "TimeSig":
        return el.findtext("sigN") + "/" + el.findtext("sigD")
    if el.tag == "KeySig":
        return el.findtext("concertKey") or el.findtext("accidental")
    return el.findtext(STATE[el.tag])


def state_at(measures, upto):
    """The clef, key, time signature and tempo of a staff where the first note of
    measures[upto] starts: everything before it, in order, the last of each kind."""
    state = {}
    for i, m in enumerate(measures[:upto + 1]):
        for voice in m.findall("voice")[:1]:
            for el in voice:
                if i == upto and el.tag in NOTES:
                    break
                if el.tag in STATE:
                    state[el.tag] = value(el)
    return state


def heading(measure):
    for tag in ("SystemText", "StaffText"):
        el = measure.find(f"voice/{tag}/text")
        if el is not None:
            return "".join(el.itertext())
    return None


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__.split("\n\n")[1])
    src, dst = sys.argv[1], sys.argv[2]
    wanted = sorted({int(n) for n in sys.argv[3].split(",")})
    score = Mscz(src)
    root = score.xml()
    staves = root.find("Score").findall("Staff")
    secs = sections(staves[0].findall("Measure"))
    bad = [n for n in wanted if not 1 <= n <= len(secs)]
    if bad or len(wanted) == len(secs):
        sys.exit(f"{src}: the sections are 1-{len(secs)}, and at least one must stay"
                 + (f" (not {', '.join(map(str, bad))})" if bad else ""))
    drop = {i for n in wanted for i in range(secs[n - 1][0], secs[n - 1][1] + 1)}
    for s, staff in enumerate(staves, 1):
        measures = staff.findall("Measure")
        for i, m in enumerate(measures):
            for sp in m.iter("Spanner"):
                loc = sp.find("next/location/measures")
                end = i + int(loc.text) if loc is not None else i
                if (i in drop) != (end in drop):
                    sys.exit(f"{src}: a {sp.get('type')} runs from m{i + 1} to m{end + 1}, "
                             f"across the edge of a section left out")
        kept = [m for i, m in enumerate(measures) if i not in drop]
        for n in wanted:
            first, last = secs[n - 1]
            if last + 1 < len(measures):   # the next kept measure must start as before
                after = last + 1
                while after in drop and after + 1 < len(measures):
                    after += 1
                if after in drop:
                    continue
                before = state_at(measures, after)
                now = state_at(kept, kept.index(measures[after]))
                diff = [k for k in STATE if before.get(k) != now.get(k)]
                if diff:
                    sys.exit(f"{src}: leaving out section {n} changes the "
                             f"{', '.join(diff)} of staff {s} at m{after + 1}")
        for i in sorted(drop, reverse=True):
            staff.remove(measures[i])
        # a section left out at the end: the clef, key or time signature at the end
        # of the measure before it belonged to it
        if max(drop) == len(measures) - 1:
            for voice in kept[-1].findall("voice"):
                while len(voice) and voice[-1].tag in ("Clef", "KeySig", "TimeSig"):
                    voice.remove(voice[-1])
    score.set_xml(root)
    score.write(dst)
    names = Mscz(src).xml().find("Score").findall("Staff")[0].findall("Measure")   # the source's
    for n in wanted:
        first, last = secs[n - 1]
        h = heading(names[first])
        print(f"{src} -> {dst}: left out section {n} of {len(secs)}, m{first + 1}-{last + 1}"
              + (f" ({h})" if h else ""))


if __name__ == "__main__":
    main()
