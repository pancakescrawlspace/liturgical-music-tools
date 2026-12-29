#!/usr/bin/env python3
"""Read a Finale .mus file (the binary «ENIGMA BINARY FILE» of Finale 2010 and
earlier) into the note text of a transcribe-scan/satb_scan.py score module.

usage: tools/finale-mus.py FILE.mus            # MEASURES and LYRICS for transcription/scan/NAME.py
       tools/finale-mus.py --dump FILE.mus     # the records, by block and tag

Only what a four-part choral setting needs was worked out, from one file
(references/moleben_kanon/harmonizations/ikliros_greek_anon.mus, checked note
for note against its page 1): the voices are staff 1 layers 1 and 2 (S A) and
staff 2 layers 1 and 2 (T B); quarters, halves, dotted halves, wholes and
rests; slurs; verse 1 of the lyrics; the key; the final bar lines. Not read:
ties, accidentals outside the key (none in that file, so their encoding is a
guess: a warning is printed), tuplets, text expressions (the «Песнь 3»
headings are text blocks whose measure wasn't found) and the layout.

The format, as far as it is known:

- a 0x200-byte header («ENIGMA BINARY FILE», the Finale version), then blocks
  of u16 type, u32 length (counting this 6-byte header), u32 checksum (?) and
  zlib data; a trailer that isn't zlib (font names) ends the file;
- block 0, «others»: records of u16 tag, u16 cmper, u16 inci, u32 length, the
  data, 4 zero bytes. Tag 0x92 is a frame (cmper = frame id; u32 first and
  u32 last entry), 0xb0 inci 0 a measure (cmper = measure; h[1] the key as a
  signed byte, flats negative; h[2] beats, h[3] the beat in EDUs; bit 15 of
  h[4] a final bar line), 0xd9 a smart shape (cmper = id; h[0] the type, 0x0f
  a slur; u32 at bytes 10 and 40 the first and last entry);
- block 1, «details»: records of u16 tag, u16 cmper1, u32 cmper2, u32 length,
  the data, 4 zero bytes. Tag 0x414 is the frame of a staff in a measure
  (cmper1 = staff, cmper2 = measure; h[0] the clef, h[3] and h[4] the frames of
  layers 1 and 2), 0x41a a lyric (cmper2 = entry; h[0] the verse, h[1] the
  syllable, counted from 1 in the verse text);
- block 2, the entries: u32 number, u16 0, u32 previous, u32 next, u16
  duration in EDUs (1024 a quarter), i16 a manual offset, u16 flags (0x800 a
  note, 0 a rest), u32 more flags, u16 note count, then 12 bytes a note: i16
  the scale step from the key's tonic in the octave above middle C, times 16
  (the low 4 bits the alteration, presumably), then 10 bytes of flags;
- block 3, the texts, cp1251: «^block(N)…^end» text blocks, «^verse(N)…^end»
  the lyrics, «^font(…)» and such inline.
"""
import re, struct, sys, zlib
from collections import Counter, defaultdict

LETTERS = "cdefgab"
DUR = {1024: "", 2048: ":2", 3072: ":2.", 4096: ":1", 6144: ":1.", 8192: ":b"}


def clean(t):
    """Drop the inline codes: ^font(…), ^size(…), and the one-character ^… ones."""
    return re.sub(r"\^\w+\([^)]*\)|\^[^\w\s]", "", t)


def blocks(path):
    """The zlib-compressed blocks of a Finale .mus file, decompressed."""
    d = open(path, "rb").read()
    if not d.startswith(b"ENIGMA BINARY FILE"):
        raise SystemExit(f"{path}: not a Finale .mus file")
    out, o = [], 0x200
    while o + 10 < len(d) and d[o + 10:o + 11] == b"\x78":
        ln = struct.unpack_from("<I", d, o + 2)[0]
        out.append(zlib.decompress(d[o + 10:o + ln]))
        o += ln
    return out


def records(b, hdr):
    """[(tag, cmper1, cmper2, data)]; hdr 10 for block 0, 12 for block 1."""
    o, out = 0, []
    while o < len(b):
        tag, c1, c2, ln = struct.unpack_from("<HHHI" if hdr == 10 else "<HHII", b, o)
        out.append((tag, c1, c2, b[o + hdr:o + hdr + ln]))
        o += hdr + ln + 4
    return out


def entries(b):
    """{entry number: its next entry, duration, whether it is a note (not a rest), and
    the steps of its notes} from the entries block."""
    o, E = 0, {}
    while o < len(b):
        num, _, prev, nxt, dura, posi, f1, flags, cnt = struct.unpack_from("<IHIIHhHIH", b, o)
        steps = [struct.unpack_from("<h", b, o + 26 + 12 * i)[0] for i in range(cnt)]
        E[num] = dict(next=nxt, dura=dura, note=bool(f1 & 0x800), steps=steps)
        o += 26 + 12 * cnt
    return E


def pitch(v, fifths):
    step, alt = v >> 4, v & 15
    if alt:
        print(f"warning: alteration {alt} read as {'#' if alt < 8 else 'b'} (not verified)", file=sys.stderr)
    s = step + (4 * fifths) % 7   # the tonic's letter, in the octave above middle C
    acc = "" if not alt else "#" * alt if alt < 8 else "b" * (16 - alt)
    return LETTERS[s % 7] + acc + str(4 + s // 7)


def read(path):
    """([measure: key, final barline, the events per voice], [(syllable, ends a word)],
    [the text blocks]) of a .mus file."""
    b = blocks(path)
    r0, r1, E = records(b[0], 10), records(b[1], 12), entries(b[2])
    text = b[3].decode("cp1251")
    frames = {c1: struct.unpack_from("<II", d) for t, c1, c2, d in r0 if t == 0x92}
    meas = {c1: struct.unpack_from("<5h", d) for t, c1, c2, d in r0 if t == 0xb0 and c2 == 0}
    gf = {(c1, c2): struct.unpack_from("<5h", d) for t, c1, c2, d in r1 if t == 0x414}
    lyr = {c2: struct.unpack_from("<2H", d) for t, c1, c2, d in r1 if t == 0x41a}
    slur_start, slur_end = set(), set()
    for t, c1, c2, d in r0:
        if t == 0xd9 and struct.unpack_from("<h", d)[0] == 0x0f:
            slur_start.add(struct.unpack_from("<I", d, 10)[0])
            slur_end.add(struct.unpack_from("<I", d, 40)[0])
    verse = re.search(r"\^verse\(1\)(.*?)\^end", text, re.S).group(1)
    verse = clean(verse)
    sylls = []   # (syllable, ends a word)
    for w in verse.split():
        parts = [p for p in w.split("-") if p]
        sylls += [(p, i == len(parts) - 1 and not w.endswith("-")) for i, p in enumerate(parts)]
    tblocks = re.findall(r"\^block\((\d+)\)(.*?)\^end", text, re.S)

    measures = []
    for m in sorted(meas):
        fifths = struct.unpack("b", struct.pack("B", meas[m][1] & 0xff))[0]
        voices = {}
        for (st, layer), name in (((1, 3), "S"), ((1, 4), "A"), ((2, 3), "T"), ((2, 4), "B")):
            fr = gf.get((st, m), (0,) * 5)[layer]
            if not fr:
                raise SystemExit(f"m{m}: no frame for {name}")
            n, last = frames[fr]
            t, evs = 0, []
            while True:
                e = E[n]
                p = pitch(e["steps"][0], fifths) if e["note"] else "r"
                if e["note"] and len(e["steps"]) > 1:
                    p = "+".join(pitch(v, fifths) for v in e["steps"])
                if e["dura"] not in DUR:
                    raise SystemExit(f"m{m} {name}: duration {e['dura']} not handled")
                tok = ("(" if n in slur_start else "") + p + DUR[e["dura"]] + (")" if n in slur_end else "")
                evs.append(dict(t=t, tok=tok, syl=lyr.get(n, (0, 0))[1] if lyr.get(n, (0,))[0] == 1 else 0))
                t += e["dura"]
                if n == last:
                    break
                n = e["next"]
            voices[name] = evs
        measures.append(dict(m=m, fifths=fifths, final=bool(meas[m][4] & 0x8000), voices=voices))
    measures[-1]["final"] = True
    return measures, sylls, tblocks


def lyrics(measures, sylls):
    """The syllable numbers in singing order: per onset, the voice with the most
    lyrics first; a syllable found only in another voice fills a gap. A filled
    syllable that is the one the main voice skipped (n-1, ?, n+1) takes that
    number, since such strays tend to come from another place in the verse."""
    count = Counter(v for ms in measures for v, evs in ms["voices"].items() for e in evs if e["syl"])
    order = [v for v, _ in count.most_common()]
    nums = []
    for ms in measures:
        at = {}
        for v in order:
            for e in ms["voices"][v]:
                if e["syl"] and e["t"] not in at:
                    at[e["t"]] = (e["syl"], v != order[0])
        nums += [at[t] for t in sorted(at)]
    out = []
    for i, (n, filled) in enumerate(nums):
        if filled and 0 < i < len(nums) - 1:
            a, b = nums[i - 1][0], nums[i + 1][0]
            if b == a + 2 and sylls[a][0] == sylls[n - 1][0]:
                n = a + 1
        out.append(n)
    return out


def main():
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__.split("\n\n")[1])
    if args[0] == "--dump":
        b = blocks(args[1])
        for i, hdr in ((0, 10), (1, 12)):
            by = defaultdict(list)
            for t, c1, c2, d in records(b[i], hdr):
                by[t].append((c1, c2, d))
            for t, rs in sorted(by.items()):
                print(f"block {i} tag {t:#x}: {len(rs)}")
                for c1, c2, d in rs[:3]:
                    print(f"  {c1} {c2}: {d[:40].hex(' ')}")
        print(f"block 2: {len(entries(b[2]))} entries")
        return
    measures, sylls, tblocks = read(args[0])
    print("# text blocks: " + "; ".join(f"{n}: {' '.join(clean(t).split())}" for n, t in tblocks))
    print('MEASURES = """')
    for ms in measures:
        body = " | ".join(f"{v}: " + " ".join(e["tok"] for e in evs) for v, evs in ms["voices"].items())
        print(body + (" |." if ms["final"] else "") + f"   # m{ms['m']}")
    print('"""\n\nLYRICS = """')
    line = ""
    for n in lyrics(measures, sylls):
        s, end = sylls[n - 1]
        line += s + (" " if end else "-")
        if end and s[-1] in ",." and len(line) > 60:
            print(line.rstrip()); line = ""
    print(line.rstrip() + '\n"""')


if __name__ == "__main__":
    main()
