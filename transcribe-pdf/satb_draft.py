#!/usr/bin/env python3
"""A first draft of a satb_scan.py module (its MEASURES and LYRICS) from a four-part vector
PDF, read with satb_pdf.py's reader, for the PDFs that reader can't turn into a score by
itself: Finale (Maestro) and MuseScore 2 (MScore font) engravings with the lyrics in a text
font and spaced hyphens («Хрис - тос»), as the Vologda Christmas irmoi on ikliros.com.

usage: tools/transcribe-pdf/satb_draft.py PDF KEY LYRIC_FONT [PAGES]
KEY: flats, negative for sharps (as in satb_scan modules); LYRIC_FONT: part of the lyric font's
name, or NAME@SIZE where the headings share the font; PAGES: e.g. 1,2 (default all).
GAP=0.3 in the environment: a smaller gap between glyphs starts a new word (default 1.2 pt).

Added to satb_pdf.py's reading: augmentation dots; a thick bar line drawn a little above the
staff; MuseScore 2's glyph codes, its staves drawn as one five-line path, its bar lines drawn
staff by staff and its lyric hyphens drawn as lines; a chord of two heads on one stem split
between the two voices of the staff where the other voice has no note. The output still needs
the comparison with the PDF by eye: headings in the lyric font, slurs on beamed eighths,
fermatas and one-letter prepositions sung with the next syllable («с_Не-бес») are not read.
"""
import os, re, sys
from fractions import Fraction as F
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT + '/tools/transcribe-pdf')
import satb_pdf, pdf_trace

_trace = pdf_trace.trace


def trace(pdf, page):
    shapes, glyphs, h = _trace(pdf, page)
    for s in shapes:   # a thick stroked bar line: its box without the line width added to y
        w = s['x1'] - s['x0']
        if s['kind'] == 'stro' and 1.5 < w < 3 and s['y1'] - s['y0'] > 40:
            s['y0'] += w / 2; s['y1'] -= w / 2
        if s['kind'] == 'stro' and w > 300 and 0.9 <= s['y1'] - s['y0'] < 2:   # a thick staff line
            c = (s['y0'] + s['y1']) / 2; s['y0'], s['y1'] = c - 0.2, c + 0.2
    # a staff drawn as one path of five lines (MuseScore 2), in segments: five long lines
    extra = []
    for s in shapes:
        if s['kind'] == 'stro' and s['nsub'] == 5 and s['npts'] == 10 and s['x1'] - s['x0'] > 100 and 15 < s['y1'] - s['y0'] < 30:
            for i in range(5):
                y = s['y0'] + (s['y1'] - s['y0']) * i / 4
                extra.append(dict(s, nsub=1, npts=2, x0=s['x0'], x1=s['x0'] + 400, y0=y - 0.2, y1=y + 0.2))
            s['kind'] = 'staff'
    # lyric hyphens drawn as short lines (MuseScore 2): as «-» glyphs
    for s in shapes:
        if s['kind'] == 'stro' and 3 < s['x1'] - s['x0'] < 8 and s['y1'] - s['y0'] < 1.2:
            glyphs.append(dict(name=None, u='-', x=s['x0'], y=s['y1'] + 3.5, size=None, font='hyphen',
                               adv=s['x1'] - s['x0'], color='0', hyphen=True))
    # bar lines drawn per staff (MuseScore 2): one line over both staves of a system
    staves = sorted({(round(s['y0'], 2), round(s['y1'], 2)) for s in shapes if s['kind'] == 'staff'})
    parts = {}
    for s in shapes:
        if s['kind'] == 'stro' and s['x1'] - s['x0'] < 1.5:
            for k, (a, b) in enumerate(staves):
                if abs(s['y0'] - a) < 0.5 and abs(s['y1'] - b) < 0.5:
                    parts.setdefault(k, []).append(s)
    for k in range(0, len(staves) - 1, 2):
        for s in parts.get(k, []):
            mate = next((t for t in parts.get(k + 1, []) if abs(t['x0'] - s['x0']) < 0.3), None)
            if mate:
                s['kind'] = mate['kind'] = 'barpart'
                extra.append(dict(s, kind='stro', y0=staves[k][0] - 0.2, y1=staves[k + 1][1] + 0.2))
    return shapes + extra, glyphs, h


satb_pdf.pdf_trace.trace = trace
_rs = satb_pdf.read_system


def read_system(tr, bs, sp, gs, *a, **k):
    r = _rs(tr, bs, sp, gs, *a, **k)
    r.update(tr=tr, bs=bs, gs=gs)
    return r


satb_pdf.read_system = read_system

# MuseScore 2's MScore font (private-use codes), as the Opus codes satb_pdf.py knows
MSCORE = {0xE12D: 0xCF, 0xE12C: 0xFA, 0xE12B: 0x77, 0xE10E: 0x23, 0xE113: 0x6E,
          0xE19E: 0x26, 0xE19C: 0x3F, 0xE127: 0x2E}
_code, _is_music = satb_pdf.code, satb_pdf.is_music


def code(g):
    u = g["u"] or " "
    return MSCORE.get(ord(u[0])) or _code(g)


satb_pdf.code = code
satb_pdf.is_music = lambda g: _is_music(g) or "MScore" in g["font"]

FLAT_ORDER = "BEADGCF"
GAP = float(os.environ.get('GAP', '1.2'))   # a wider gap between glyphs starts a new word


def main():
    pdf, key, lyric_font = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    lyric_size = None
    if '@' in lyric_font:   # name@size: only that size (the headings may share the font)
        lyric_font, lyric_size = lyric_font.split('@'); lyric_size = float(lyric_size)
    pages = [int(p) for p in sys.argv[4].split(',')] if len(sys.argv) > 4 else \
        range(1, pdf_trace.pages(pdf) + 1)
    keyed = set(FLAT_ORDER[:key] if key >= 0 else FLAT_ORDER[::-1][:-key])
    keyalt = -1 if key >= 0 else 1
    log = lambda m: print('#', m, file=sys.stderr)
    lines, texts = [], []
    for page in pages:
        for sn, sy in enumerate(satb_pdf.read_page(pdf, page, lyric_font, "^(Песнь|Припев|rit)", log), 1):
            tr, bs, sp, gs = sy['tr'], sy['bs'], sy['sp'], sy['gs']
            staff = {0: tr, 1: bs}
            ev = sy['ev']
            # dots
            for g in gs:
                if not satb_pdf.is_music(g) or satb_pdf.code(g) != 0x2E:
                    continue
                st = 0 if abs(g['y'] - (tr[0] + tr[4]) / 2) < abs(g['y'] - (bs[0] + bs[4]) / 2) else 1
                best = []
                for v in (0, 1):
                    for e in ev[(st, v)]:
                        if e['s'] and 0 < g['x'] - e['x'] < 3 * sp:   # a note (satb_pdf.py reads rests too)
                            dy = min(abs(staff[st][4] + 0.24 - s * sp / 2 - g['y']) for s in e['s'])
                            if dy < 0.8 * sp:
                                best.append((round(g['x'] - e['x'], 1), round(dy, 1), e))
                if not best:
                    log(f'p{page} s{sn}: a dot at x={g["x"]:.1f} with no note')
                    continue
                m = min(b[:2] for b in best)
                for b in best:
                    if b[:2] == m and not b[2].get('dot'):
                        b[2]['dot'] = True; b[2]['dur'] *= F(3, 2)
            # curves
            for st, v, i, j, kind in sy['curves']:
                es = ev[(st, v)]
                if kind == 'tie':
                    es[i]['tie'] = True
                else:
                    es[i]['so'] = es[i].get('so', 0) + 1; es[j]['sc'] = es[j].get('sc', 0) + 1
            for st in (0, 1):
                for v in (0, 1):
                    other = ev[(st, 1 - v)]
                    for e in list(ev[(st, v)]):
                        if len(e['s']) == 2 and not any(abs(o['x'] - e['x']) < 1 for o in other):
                            lo = dict(e, s=e['s'][1:], p=e['p'][1:], so=0, sc=0, tie=False)
                            e['s'], e['p'] = e['s'][:1], e['p'][:1]
                            if v == 0:
                                other.append(lo)
                            else:   # a chord on a down stem: the top note to the upper voice
                                hi = dict(e, so=0, sc=0, tie=False); e['s'], e['p'] = lo['s'], lo['p']
                                other.append(hi)
                    other.sort(key=lambda o: o['x'])
            nb = len(sy['bars'])
            nm = max(e['bar'] for es in ev.values() for e in es) + 1
            for m in range(nm):
                parts = []
                for (st, v), name in (((0, 0), 'S'), ((0, 1), 'A'), ((1, 0), 'T'), ((1, 1), 'B')):
                    toks = []
                    for e in ev[(st, v)]:
                        if e['bar'] != m:
                            continue
                        ps = []
                        for letter, alt, octave, shown in e['p']:
                            kalt = keyalt if letter in keyed else 0
                            acc = '' if alt == kalt else {1: '#', 0: 'n', -1: 'b'}[alt]
                            ps.append(letter.lower() + acc + str(octave))
                        d = e['dur'] * (F(2, 3) if e.get('dot') else 1)
                        dur = {F(1, 4): '', F(1, 2): ':2', F(1): ':1', F(1, 8): ':8', F(2): ':b'}[d]
                        if e.get('dot'):
                            dur = (dur or ':4') + '.'
                        t = '(' * e.get('so', 0) + ('+'.join(ps) or 'r') + dur + ('~' if e.get('tie') else '') + ')' * e.get('sc', 0)
                        toks.append(t)
                    parts.append(f'{name}: ' + ' '.join(toks))
                head = ''
                for t in sy['above']:
                    if sum(b[0] < t[0] for b in sy['bars']) == m:
                        head = f'[{t[2]}] '
                bar = sy['bars'][m][1] if m < nb else None
                mark = ' ||' if bar in ('light-heavy', 'light-light') else ''
                pre = '/ ' if m == 0 else ''
                lines.append(pre + head + ' | '.join(parts[:1]) + mark + ' | ' + ' | '.join(parts[1:])
                             + (f'   # p{page} s{sn}' if m == 0 else ''))
            # the lyric line: text-font glyphs between the staves, right of the staff labels
            first = min(e['x'] for es in ev.values() for e in es)
            lg = sorted((g for g in gs if tr[4] < g['y'] < bs[0] and (g.get('hyphen') or lyric_font in g['font']
                         and (lyric_size is None or abs(g['size'] - lyric_size) < 0.3))
                         and g['x'] > first - 3 * sp), key=lambda g: g['x'])
            t, end = '', None
            for g in lg:
                if end is not None and g['x'] - end > GAP:
                    t += ' '
                t += g['u'] or ''
                end = g['x'] + g['adv']
            texts.append(t)
    lyr = ''
    for t in texts:
        t = re.sub(r'\s+', ' ', t).strip()
        t = re.sub(r'\s*-\s*', '-', t)
        lyr += t if lyr.endswith('-') or not lyr else '\n' + t
    print('MEASURES = """')
    print('\n'.join(lines))
    print('"""\n\nLYRICS = """')
    print(lyr)
    print('"""')


main()
