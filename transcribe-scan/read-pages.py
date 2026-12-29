#!/usr/bin/env python3
"""Read the square notation of scanned PDF pages, for checking and for a score script.

usage: tools/transcribe-scan/read-pages.py PDF FIRST LAST OUT_DIR

Writes OUT_DIR/reading.json (per page: the staves and their events, see sqomr.read_staff)
and OUT_DIR/check_PAGE.png: every staff of the page with the reading above it (pitch,
value; orange: a doubtful head), to compare with the scan by eye. Needs mutool, numpy,
scipy and Pillow.
"""
import json, os, sys
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sqomr


def main():
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    pdf, first, last, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
    os.makedirs(out, exist_ok=True)
    reading = {}
    for page in range(first, last + 1):
        a = sqomr.page_bitmap(pdf, page)
        st = sqomr.staves(a)
        b = sqomr.remove_lines(a, st)
        events = [sqomr.read_staff(a, b, s) for s in st]
        reading[page] = dict(
            staves=[dict(x0=int(s['x0']), x1=int(s['x1']), sp=float(s['sp']), lines=[float(v) for v in s['lines']])
                    for s in st],
            events=[[{k: (float(v) if hasattr(v, 'item') else v) for k, v in e.items()} for e in ev] for ev in events])
        sqomr.label_staves(a, st, events, os.path.join(out, f'check_{page}.png'), 0.55, page)
        print(f'p{page}: {len(st)} staves, {sum(e["kind"] == "note" for ev in events for e in ev)} notes')
    with open(os.path.join(out, 'reading.json'), 'w') as f:
        json.dump(reading, f)


if __name__ == '__main__':
    main()
